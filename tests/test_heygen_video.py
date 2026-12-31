"""Offline video integration tests. No HeyGen calls, credentials or paid renders."""

import importlib
import io
import json
import os
import socket
import subprocess
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import Mock, patch

from tests.test_studio import core, exporter, ready_project, server
from tools import heygen_host

heygen_video = importlib.import_module("heygen_video")

PRESET = {
    "name": "Test",
    "templateId": "a" * 32,
    "sceneIds": ["scene" + str(i) for i in range(5)],
    "variables": [f"narration_{i:02}" for i in range(1, 6)]
    + [
        "scene_02_image_01",
        "scene_02_image_02",
        "scene_03_image_03",
        "scene_04_image_04",
        "scene_04_image_05",
    ],
}
MP4 = b"\0\0\0\x18ftypisom" + b"\0" * 52


class Response(io.BytesIO):
    status = 200
    headers = {}


class HeyGenVideoTests(unittest.TestCase):
    def setUp(self):
        self.config = core.DATA / "heygen/templates.json"
        self.before_config = self.config.read_bytes() if self.config.exists() else None
        core.atomic(self.config, {"templates": [PRESET]})
        self.pid = ready_project()
        self.root = core.project_dir(self.pid)

    def tearDown(self):
        if self.before_config is None:
            self.config.unlink(missing_ok=True)
        else:
            self.config.write_bytes(self.before_config)

    def prepare(self):
        return heygen_video.prepare(
            self.pid, {"level": "LowerLevel", "templateId": PRESET["templateId"]}
        )

    def test_prepare_captures_all_variables_and_queues_once_without_editing_activity(self):
        activity = (self.root / "activity.json").read_bytes()
        meta = (self.root / "meta.json").read_bytes()
        first = self.prepare()
        self.assertEqual(self.prepare()["id"], first["id"])
        folder = core.DATA / "requests" / first["id"]
        plan = core.read_json(folder / "plan.json")
        self.assertEqual(set(plan["variables"]), set(PRESET["variables"]))
        self.assertEqual(len(plan["assets"]), 5)
        self.assertTrue((folder / ".runner-queued").exists())
        self.assertIn("HeyGen", core.request_info(first["id"])["prompt"])
        self.assertFalse(core.request_pending(folder))
        self.assertEqual(activity, (self.root / "activity.json").read_bytes())
        self.assertEqual(meta, (self.root / "meta.json").read_bytes())
        for name in PRESET["variables"][:5]:
            index = int(name[-2:]) - 1
            p = core.read_json(self.root / "activity.json")
            self.assertEqual(
                plan["variables"][name]["content"],
                p["VideoScripts"]["LowerLevel"]["Scenes"][index]["Speech"],
            )

    def test_unknown_template_unapproved_images_and_stale_script_cannot_queue(self):
        with self.assertRaises(core.UserError):
            heygen_video.prepare(self.pid, {"level": "LowerLevel", "templateId": "b" * 32})
        p = core.read_json(self.root / "activity.json")
        p["Scenes"][0]["ImageApproved"] = False
        core.atomic(self.root / "activity.json", p)
        with self.assertRaisesRegex(core.UserError, "Approve"):
            self.prepare()
        p["Scenes"][0]["ImageApproved"] = True
        p["VideoScripts"]["LowerLevel"]["SourceFingerprint"] = "stale"
        core.atomic(self.root / "activity.json", p)
        with self.assertRaisesRegex(core.UserError, "script"):
            self.prepare()

    def upload_plan(self, folder, plan):
        core.atomic(
            folder / "upload-plan.json",
            {
                "files": [
                    {
                        "filename": asset["filename"],
                        "upload_url": "https://bucket.s3.amazonaws.com/file?X-Amz-Signature=test",
                        "headers": {
                            "content-type": "image/png",
                            "if-none-match": "*",
                            "x-amz-server-side-encryption": "AES256",
                        },
                    }
                    for asset in plan["assets"]
                ]
            },
        )

    def test_uploads_exact_captured_images_only_and_can_resume(self):
        job = self.prepare()
        folder = core.DATA / "requests" / job["id"]
        plan = core.read_json(folder / "plan.json")
        self.upload_plan(folder, plan)
        uploads = []

        def fake(request, **kwargs):
            uploads.append(request)
            return Response(b"")

        heygen_host.service_uploads(
            core.DATA, folder, opener=fake, validate_url=lambda url, **kw: url
        )
        self.assertEqual(len(uploads), 5)
        self.assertTrue(all(r.method == "PUT" for r in uploads))
        heygen_host.service_uploads(core.DATA, folder, opener=fake)
        self.assertEqual(len(uploads), 5)
        (folder / "upload-result.json").unlink()
        (folder / "assets" / plan["assets"][0]["filename"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            heygen_host.service_uploads(core.DATA, folder, opener=fake)

    def test_signed_conditional_headers_are_preserved_and_validated(self):
        asset = {"content_type": "image/png", "size": 123}
        headers = {
            "content-type": "image/png",
            "if-none-match": "*",
            "x-amz-server-side-encryption": "AES256",
        }
        self.assertEqual(heygen_host.upload_headers(headers, asset), headers)
        for extra in [
            {"if-none-match": "other"},
            {"content-length": "124"},
            {"content-type": "text/plain"},
            {"Authorization": "never-forward"},
            {"x-amz-bad\r\nAuthorization": "bad"},
        ]:
            with self.assertRaises(ValueError):
                heygen_host.upload_headers({**headers, **extra}, asset)

    def test_partial_upload_resumes_without_reuploading_successful_files(self):
        job = self.prepare()
        folder = core.DATA / "requests" / job["id"]
        plan = core.read_json(folder / "plan.json")
        self.upload_plan(folder, plan)
        count = 0

        def interrupted(request, **kwargs):
            nonlocal count
            count += 1
            if count == 3:
                raise OSError("Synthetic dropped connection")
            return Response(b"")

        with self.assertRaises(OSError):
            heygen_host.service_uploads(
                core.DATA, folder, opener=interrupted, validate_url=lambda url, **kw: url
            )
        retried = []

        def recovered(request, **kwargs):
            retried.append(request)
            return Response(b"")

        heygen_host.service_uploads(
            core.DATA, folder, opener=recovered, validate_url=lambda url, **kw: url
        )
        self.assertEqual(len(retried), 3)
        self.assertTrue(core.read_json(folder / "upload-result.json")["ok"])
        self.assertTrue(
            all(
                dict((k.lower(), v) for k, v in req.header_items())["if-none-match"] == "*"
                for req in retried
            )
        )

    def test_transfer_errors_do_not_expose_presigned_urls(self):
        url = "https://bucket.s3.amazonaws.com/a?X-Amz-Signature=private-capability"
        error = urllib.error.HTTPError(url, 403, "denied", {}, None)
        message = heygen_host.transfer_error(error)
        self.assertIn("403", message)
        self.assertNotIn("private-capability", message)
        self.assertNotIn(url, message)

    def test_upload_manifest_cannot_read_keys_or_forward_credentials(self):
        job = self.prepare()
        folder = core.DATA / "requests" / job["id"]
        plan = core.read_json(folder / "plan.json")
        self.upload_plan(folder, plan)
        manifest = core.read_json(folder / "upload-plan.json")
        manifest["files"][0]["filename"] = "../../.secrets/audio-keys.json"
        core.atomic(folder / "upload-plan.json", manifest)
        with self.assertRaises(ValueError):
            heygen_host.service_uploads(core.DATA, folder)
        self.upload_plan(folder, plan)
        manifest = core.read_json(folder / "upload-plan.json")
        manifest["files"][0]["headers"]["Authorization"] = "not-forwarded"
        core.atomic(folder / "upload-plan.json", manifest)
        with self.assertRaises(ValueError):
            heygen_host.service_uploads(core.DATA, folder)

    def test_private_network_non_https_and_wrong_domains_are_rejected(self):
        public = lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        ]
        private = lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ]
        self.assertTrue(
            heygen_host.safe_url("https://resource2.heygen.ai/video.mp4", resolve=public)
        )
        for url in [
            "http://resource2.heygen.ai/a",
            "https://localhost/a",
            "https://heygen.ai.evil.test/a",
            "https://user:pass@resource2.heygen.ai/a",
        ]:
            with self.assertRaises(ValueError):
                heygen_host.safe_url(url, resolve=public)
        with self.assertRaises(ValueError):
            heygen_host.safe_url("https://resource2.heygen.ai/a", resolve=private)

    def test_download_and_export_current_video_then_exclude_stale_video(self):
        job = self.prepare()
        folder = core.DATA / "requests" / job["id"]
        core.atomic(
            folder / "results/remote.json",
            {
                "video_id": "test-video-id",
                "status": "completed",
                "video_url": "https://resource2.heygen.ai/test.mp4",
            },
        )
        result = heygen_host.finish(
            core.DATA, folder, opener=lambda *a, **kw: Response(MP4), validate_url=lambda url: url
        )
        self.assertEqual(result[0], "Finished")
        self.assertEqual(heygen_video.video_file(self.pid, job["id"]).read_bytes(), MP4)
        exported = exporter.make_export(self.pid)
        self.assertEqual(
            (
                self.root / "exports" / exported["token"] / "Lower Level/Presenter video.mp4"
            ).read_bytes(),
            MP4,
        )
        p = core.read_json(self.root / "activity.json")
        p["VideoScripts"]["LowerLevel"]["Scenes"][0]["Speech"] += " New sentence."
        core.atomic(self.root / "activity.json", p)
        self.assertFalse(heygen_video.jobs(self.pid)[0]["current"])

    def test_unfinished_or_invalid_media_never_becomes_ready(self):
        job = self.prepare()
        folder = core.DATA / "requests" / job["id"]
        core.atomic(
            folder / "results/remote.json", {"video_id": "test-video-id", "status": "processing"}
        )
        self.assertEqual(heygen_host.finish(core.DATA, folder)[0], "Failed")
        self.assertEqual(
            core.read_json(heygen_video.job_path(self.pid, job["id"]))["remoteVideoId"],
            "test-video-id",
        )
        core.atomic(
            folder / "results/remote.json",
            {
                "video_id": "test-video-id",
                "status": "completed",
                "video_url": "https://resource2.heygen.ai/a",
            },
        )
        with self.assertRaises(ValueError):
            heygen_host.finish(
                core.DATA,
                folder,
                opener=lambda *a, **kw: Response(b"<html>not a video</html>"),
                validate_url=lambda url: url,
            )
        self.assertFalse((self.root / "videos" / (job["id"] + ".mp4")).exists())

    def test_edited_request_cannot_redirect_download_to_another_activity(self):
        job = self.prepare()
        folder = core.DATA / "requests" / job["id"]
        fake = core.read_json(folder / "plan.json")
        fake["projectId"] = "b" * 32
        core.atomic(folder / "plan.json", fake)
        self.assertEqual(heygen_host.trusted_plan(core.DATA, folder)["projectId"], self.pid)

    def test_six_story_scenes_remain_visible_in_five_template_slots(self):
        from companion.video_format import story_signature
        from tests.test_studio import fixture_image

        p = core.read_json(self.root / "activity.json")
        p["Levels"] = "Lower Level"
        extra = dict(p["Scenes"][-1])
        extra["ImageApproved"] = True
        p["Scenes"].append(extra)
        for scene, refs in zip(
            p["VideoScripts"]["LowerLevel"]["Scenes"][1:4], [[1, 2], [3, 4], [5, 6]]
        ):
            scene["StoryScenes"] = refs
        p["VideoScripts"]["LowerLevel"]["SourceFingerprint"] = story_signature(p, "LowerLevel")
        (self.root / "images/scene_6.png").write_bytes(fixture_image())
        core.atomic(self.root / "activity.json", p)
        job = self.prepare()
        covered = {i for asset in job["assets"] for i in asset["storyScenes"]}
        self.assertEqual(covered, set(range(1, 7)))
        self.assertEqual(len(job["assets"]), 5)

    def test_oauth_preflight_and_api_key_scrubbing(self):
        from tools.codex_runner import child_environment

        payload = [
            {
                "enabled": True,
                "auth_status": "o_auth",
                "transport": {"url": "https://mcp.heygen.com/mcp/v1"},
            }
        ]
        with patch(
            "tools.heygen_host.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, json.dumps(payload)),
        ):
            self.assertTrue(heygen_host.connection_ready(["fake"], {}))
        payload[0]["auth_status"] = "not_logged_in"
        with patch(
            "tools.heygen_host.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, json.dumps(payload)),
        ):
            self.assertFalse(heygen_host.connection_ready(["fake"], {}))
        with patch.dict(os.environ, {"HEYGEN_API_KEY": "fake-only"}):
            self.assertNotIn("HEYGEN_API_KEY", child_environment())

    def test_unknown_video_creation_outcome_does_not_retry(self):
        from tools.codex_runner import Runner

        job = self.prepare()
        runner = Runner(core.DATA, command=["fake-only"])
        runner.authenticated = lambda: True
        runner.execute = Mock(return_value=("Transient", "Unknown launch outcome"))
        folder = core.DATA / "requests" / job["id"]
        with patch("tools.codex_runner.Path.glob", return_value=iter([folder])):
            runner.step()
        self.assertEqual(runner.execute.call_count, 1)
        result = core.read_json(core.DATA / "requests" / job["id"] / ".runner-result")
        self.assertEqual(result["state"], "Failed")

    def test_video_route_supports_byte_ranges(self):
        job = self.prepare()
        core.atomic(heygen_video.job_path(self.pid, job["id"]), {**job, "status": "Ready"})
        (self.root / "videos" / (job["id"] + ".mp4")).write_bytes(MP4)
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{http.server_port}/api/projects/{self.pid}/heygen/{job['id']}/video"
            with urllib.request.urlopen(
                urllib.request.Request(url, headers={"Range": "bytes=0-15"})
            ) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.headers["Content-Type"], "video/mp4")
                self.assertEqual(response.read(), MP4[:16])
        finally:
            http.shutdown()
            http.server_close()
            worker.join()
