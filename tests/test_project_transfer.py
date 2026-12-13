"""Cross-PC unfinished project transfers with no providers or installed accounts."""

import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

import audio_profiles
import project_transfer as transfer
from tests.test_studio import core, fixture_image, project, server, wav


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def unfinished(self):
        pid = core.create_project(project())
        root = core.project_dir(pid)
        core.put_image(pid, 0, fixture_image())
        snap = core.snapshot(pid, editor_only=True)
        core.review_image(pid, 0, True, snap["revision"], snap["syncToken"], editor_only=True)
        opts = core.settings()
        meta = core.read_json(root / "meta.json")
        meta["activeAudio"] = {
            "path": "audio/.sets/example",
            "profile": audio_profiles.profile(opts),
            "options": {**opts, "_audioDir": "C:/do-not-copy", "hostData": "R:/private"},
        }
        meta["pendingAudio"] = {
            "path": "audio/.pending/unfinished",
            "profile": audio_profiles.profile(opts),
            "options": opts,
        }
        meta["pipeline"] = {"audio": {"state": "Queued", "result": "old-machine-job"}}
        core.atomic(root / "meta.json", meta)
        clip = core.clips(core.read_json(root / "activity.json"))[0]
        raw = wav(clip["Text"])
        core.atomic(root / "audio/.sets/example" / clip["Name"], raw, True)
        core.atomic(
            root / "audio/.sets/example/.progress" / (clip["Name"] + ".json"),
            {"Fingerprint": core.fingerprint(clip, opts), "AudioHash": core.digest(raw)},
        )
        core.atomic(root / "audio/.pending/unfinished/partial.wav", raw, True)
        core.atomic(root / "history/old.json", core.read_json(root / "activity.json"))
        rid = "f" * 32
        core.atomic(
            root / ".reviews" / rid / "review.json",
            {
                "id": rid,
                "pid": pid,
                "status": "With Codex",
                "requestId": "a" * 32,
                "issues": "Shorten this instruction.",
                "areas": ["exercise"],
                "attachments": [{"file": "reference_abcdef123456.png", "name": "Example"}],
                "revision": 2,
            },
        )
        core.atomic(root / ".reviews" / rid / "reference_abcdef123456.png", fixture_image(), True)
        core.atomic(root / ".secrets/audio-keys.json", {"key": "must-not-transfer"})
        core.atomic(root / "audio/job.log", b"not portable", True)
        return pid, clip

    def archive(self, pids):
        result = transfer.export_projects(pids)
        return transfer.download(result["id"])

    def rewrite(self, file, mutate):
        target = core.DATA / "changed.zip"
        with zipfile.ZipFile(file) as z:
            entries = {n: z.read(n) for n in z.namelist()}
        mutate(entries)
        with zipfile.ZipFile(target, "w") as z:
            for name, raw in entries.items():
                z.writestr(name, raw)
        return target

    def test_unfinished_content_voice_sets_audio_history_and_review_roundtrip(self):
        pid, clip = self.unfinished()
        before = core.read_json(core.project_dir(pid) / "activity.json")
        file = self.archive([pid])
        with zipfile.ZipFile(file) as z:
            self.assertFalse(any(".secrets" in n or "job.log" in n for n in z.namelist()))
        result = transfer.import_projects(file)
        new = result["projects"][0]["id"]
        root = core.project_dir(new)
        self.assertNotEqual(pid, new)
        self.assertEqual(core.read_json(root / "activity.json"), before)
        self.assertEqual(
            (root / "audio/.sets/example" / clip["Name"]).read_bytes(),
            (core.project_dir(pid) / "audio/.sets/example" / clip["Name"]).read_bytes(),
        )
        self.assertTrue((root / "audio/.pending/unfinished/partial.wav").is_file())
        self.assertTrue((root / "history/old.json").is_file())
        review = core.read_json(root / ".reviews" / ("f" * 32) / "review.json")
        self.assertEqual(review["status"], "Draft")
        self.assertEqual(review["pid"], new)
        self.assertNotIn("requestId", review)
        meta = core.read_json(root / "meta.json")
        self.assertNotIn("pipeline", meta)
        self.assertNotIn("_audioDir", meta["activeAudio"]["options"])
        self.assertNotIn("hostData", meta["activeAudio"]["options"])
        self.assertTrue(before["Scenes"][0]["ImageApproved"])
        self.assertFalse((root / "images/scene_2.png").exists())

    def test_multiple_projects_and_identical_reimport_do_not_overwrite_or_duplicate(self):
        one, _ = self.unfinished()
        two = core.create_project(project())
        file = self.archive([one, two])
        result = transfer.import_projects(file)
        self.assertEqual(len(result["projects"]), 2)
        self.assertEqual(len(core.list_projects()), 4)
        again = transfer.import_projects(file)
        self.assertTrue(again["alreadyImported"])
        self.assertEqual(len(core.list_projects()), 4)
        self.assertEqual(result["projects"], again["projects"])

    def test_cross_pc_import_has_no_dependency_on_original_settings_or_paths(self):
        pid, clip = self.unfinished()
        file = self.archive([pid])
        raw = file.read_bytes()
        other = Path(self.temp.name) / "other-pc"
        other.mkdir()
        with patch.object(core, "DATA", other):
            for name in ("projects", "requests", "imports"):
                (other / name).mkdir()
            upload = other / "incoming.zip"
            upload.write_bytes(raw)
            result = transfer.import_projects(upload)
            root = core.project_dir(result["projects"][0]["id"])
            self.assertTrue((audio_profiles.directory(root) / clip["Name"]).is_file())
            self.assertFalse((other / "settings.json").exists())
            self.assertFalse((other / ".secrets").exists())

    def test_damaged_file_and_unsafe_extra_file_are_rejected_before_commit(self):
        pid, _ = self.unfinished()
        file = self.archive([pid])
        bad = self.rewrite(
            file, lambda entries: entries.update({f"projects/{pid}/activity.json": b"{}"})
        )
        with self.assertRaises(core.UserError):
            transfer.import_projects(bad)
        self.assertEqual(len(core.list_projects()), 1)
        bad = self.rewrite(file, lambda entries: entries.update({"../outside.txt": b"no"}))
        with self.assertRaises(core.UserError):
            transfer.import_projects(bad)
        self.assertFalse((core.DATA.parent / "outside.txt").exists())

    def test_whitelist_blocks_escaping_profiles_and_restores_no_credentials(self):
        with self.assertRaises(core.UserError):
            transfer.audio_meta({"path": "audio/../../secret"})
        self.assertFalse(transfer.allowed("audio/../activity.json"))
        self.assertFalse(transfer.allowed(".env"))
        for selection in ([], ["bad-id"], [{}]):
            with self.assertRaises((core.UserError, TypeError)):
                transfer.export_projects(selection)

    def test_streamed_http_import_and_same_origin_guard(self):
        pid, _ = self.unfinished()
        file = self.archive([pid])
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:" + str(http.server_port)
        try:
            request = urllib.request.Request(
                base + "/api/transfers/import",
                data=file.read_bytes(),
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-Requested-With": "ActivityStudio",
                },
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                self.assertEqual(len(json.load(response)["projects"]), 1)
            request = urllib.request.Request(
                base + "/api/transfers/export",
                data=b"{}",
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request)
            self.assertEqual(error.exception.code, 403)
        finally:
            http.shutdown()
            http.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
