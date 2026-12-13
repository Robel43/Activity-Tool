"""Legacy batch isolation, strict export gates and persisted local voice jobs."""

import copy
import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import batch_updates as batch
import exporter
from audio_queue import AudioQueue
from tests.test_studio import audio, core, fixture_image, project, wav


def zipped(entries):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    return output.getvalue()


class BatchUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        self.keys = copy.deepcopy(audio.KEYS)
        audio.KEYS.clear()
        self.reserved = audio.QUEUE_RESERVED
        audio.QUEUE_RESERVED = False

    def tearDown(self):
        for worker in list(batch.WORKERS.values()):
            worker.join(15)
        audio.KEYS[:] = self.keys
        audio.QUEUE_RESERVED = self.reserved
        self.patch.stop()
        self.temp.cleanup()

    def source(self, title="Old Activity", exercise_title=None):
        r = batch.create()
        bid = r["id"]
        batch.upload(
            bid,
            "story",
            f"Lower Level/{title}/index.html",
            b'<title>Old Story</title><script>const stories=[{"title":"Begin","text":["Samuel asks for help."],"image":0}]; const assets=[];</script>',
        )
        batch.upload(
            bid,
            "exercise",
            f"Exercises/{exercise_title or title}/index.zip",
            zipped({"index.html": "<title>Legacy game</title><p>Sort the items.</p>"}),
        )
        return batch.discover(bid)

    def test_pair_folders_and_preserve_original_zip(self):
        r = self.source()
        self.assertEqual(len(r["items"]), 1)
        item = r["items"][0]
        self.assertEqual(set(item["sources"]), {"story", "exercise"})
        self.assertTrue(
            (batch.folder(r["id"]) / "source/exercise/Exercises/Old Activity/index.zip").is_file()
        )
        batch.prepare(r["id"], [item["id"]])
        after = batch.detail(r["id"])
        rid = after["items"][0]["requestId"]
        request = core.read_json(core.DATA / "requests" / rid / "request.json")
        self.assertTrue(request["RequireVideoScripts"])
        self.assertTrue(request["SimpleExercise"])
        self.assertNotIn("CharacterPlan", request)
        self.assertIn("sourceHashes", request["LegacyBatch"])
        self.assertIn(
            "Samuel",
            json.dumps(core.read_json(core.DATA / "requests" / rid / "source-summary.json")),
        )
        self.assertIn("Do not execute", core.request_info(rid)["prompt"])
        batch.prepare(r["id"], [item["id"]])
        self.assertEqual(batch.detail(r["id"])["items"][0]["requestId"], rid)
        with self.assertRaises(core.UserError):
            batch.upload(r["id"], "story", "more.html", b"<p>late</p>")

    def test_direct_zip_packages_do_not_include_other_activities(self):
        r = batch.create()
        for title in ("Alpha", "Beta"):
            for role in ("story", "exercise"):
                batch.upload(
                    r["id"],
                    role,
                    title + ".zip",
                    zipped({"index.html": "<title>" + title + "</title>"}),
                )
        r = batch.discover(r["id"])
        self.assertEqual(len(r["items"]), 2)
        for item in r["items"]:
            self.assertIn("_unpacked_" + item["title"], item["sources"]["story"][0])
        batch.prepare(r["id"], [r["items"][0]["id"]])
        request = next((core.DATA / "requests").iterdir())
        self.assertFalse(any("Beta" in str(p) for p in (request / "source").rglob("*")))

    def test_unmatched_sources_can_be_paired_explicitly(self):
        r = self.source(exercise_title="Different Game")
        self.assertEqual(len(r["items"]), 2)
        story = next(i for i in r["items"] if i["sources"].get("story"))
        exercise = next(i for i in r["items"] if i["sources"].get("exercise"))
        r = batch.pair(r["id"], story["id"], exercise["id"])
        self.assertEqual(len(r["items"]), 1)
        self.assertEqual(r["items"][0]["title"], "Old Activity")

    def test_unsafe_zip_and_relative_paths_are_rejected(self):
        r = batch.create()
        for name in ("../outside.html", "C:/outside.html", ".agents/SKILL.md"):
            with self.assertRaises(core.UserError):
                batch.upload(r["id"], "story", name, b"bad")
        with self.assertRaises(core.UserError):
            batch.upload(r["id"], "exercise", "unsafe.zip", zipped({"../outside.html": "bad"}))
        self.assertFalse((batch.folder(r["id"]) / "source/exercise/unsafe.zip").exists())

    def test_archive_instructions_do_not_become_workspace_instructions(self):
        r = self.source()
        bid = r["id"]
        batch.upload(
            bid,
            "exercise",
            "Exercises/Old Activity/extra.zip",
            zipped(
                {
                    "AGENTS.md": "untrusted",
                    "tools/run.py": "untrusted",
                    "index.html": "<title>Old Activity</title>",
                }
            ),
        )
        r = batch.discover(bid)
        r = batch.prepare(bid, [r["items"][0]["id"]])
        source = core.DATA / "requests" / r["items"][0]["requestId"] / "source"
        self.assertFalse(list(source.rglob("AGENTS.md")))
        self.assertFalse(list(source.rglob("run.py")))
        self.assertTrue(list((batch.folder(bid) / "source").rglob("AGENTS.md")))

    def test_partial_batch_does_not_prepare_missing_pairs(self):
        r = self.source()
        batch.upload(r["id"], "story", "Other/index.html", b"<title>Other</title>")
        r = batch.discover(r["id"])
        r = batch.prepare(r["id"], [i["id"] for i in r["items"]])
        self.assertTrue(next(i for i in r["items"] if i["title"] == "Other")["errors"])
        self.assertTrue(next(i for i in r["items"] if i["title"] == "Old Activity")["requestId"])

    def linked(self):
        r = self.source()
        r = batch.prepare(r["id"], [r["items"][0]["id"]])
        item = r["items"][0]
        request = core.read_json(core.DATA / "requests" / item["requestId"] / "request.json")
        pid = core.create_project(project())
        batch.bind_import(request, pid)
        return r, item, pid

    def test_import_link_enforces_new_specs_even_for_draft_export(self):
        r, item, pid = self.linked()
        root = core.project_dir(pid)
        p = core.read_json(root / "activity.json")
        p["Stages"] = p["Stages"][:5]
        core.atomic(root / "activity.json", p)
        before = (root / "activity.json").read_bytes()
        self.assertTrue(batch.spec_errors(pid))
        with self.assertRaisesRegex(core.UserError, "Legacy update checks failed"):
            exporter.capture_export(pid, True)
        self.assertEqual(before, (root / "activity.json").read_bytes())
        self.assertFalse(list((root / "exports").glob("*.zip")))

    def test_validation_is_recomputed_after_an_edit(self):
        r, item, pid = self.linked()
        with patch.object(core, "validate", return_value=[]) as validate:
            batch.spec_errors(pid)
            batch.spec_errors(pid)
            self.assertEqual(validate.call_count, 2)
        self.assertEqual(
            core.read_json(core.project_dir(pid) / "meta.json")["legacyBatch"]["batchId"], r["id"]
        )

    def test_local_queue_profile_survives_restart_without_google_keys(self):
        core.save_settings({"engine": "gemini"})
        pid = core.create_project(project())
        opts = {"engine": "kokoro", "kokoroVoice": "af_sky", "kokoroSpeed": 0.95}
        queue = AudioQueue(core.DATA / "local-queue.json", api=lambda c, o, k: wav(c["Text"]))
        queue.paused = True
        queue.add([pid], audio_options=opts)
        queue.close()
        restored = AudioQueue(core.DATA / "local-queue.json", api=lambda c, o, k: wav(c["Text"]))
        try:
            self.assertEqual(restored.public()["entries"][0]["audioOptions"], opts)
            restored.resume()
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and restored.public()["entries"][0]["state"] not in (
                "Complete",
                "Needs attention",
            ):
                time.sleep(0.05)
            self.assertEqual(
                restored.public()["entries"][0]["state"], "Complete", restored.public()
            )
            self.assertEqual(core.settings()["engine"], "gemini")
            self.assertEqual(
                core.read_json(core.project_dir(pid) / "meta.json")["activeAudio"]["profile"][
                    "engine"
                ],
                "kokoro",
            )
        finally:
            restored.close()

    def test_unknown_options_cannot_be_stored_with_queue(self):
        pid = core.create_project(project())
        q = AudioQueue(core.DATA / "q.json")
        try:
            with self.assertRaises(core.UserError):
                q.add([pid], audio_options={"engine": "gemini", "secret": "not-allowed"})
        finally:
            q.close()

    def test_completed_import_and_interrupted_batch_are_recoverable(self):
        r, item, pid = self.linked()
        dest = core.DATA / "requests" / item["requestId"]
        core.atomic(dest / "imported.json", {"id": pid})
        r["operation"] = "export"
        batch.save(r)
        updated = batch.detail(r["id"])
        self.assertTrue(updated["interrupted"])
        self.assertEqual(updated["items"][0]["pid"], pid)

    def test_bad_item_does_not_stop_other_batch_checks(self):
        r, item, pid = self.linked()
        r["items"][0]["pid"] = pid
        r["items"].append(
            {"id": "missing", "title": "Missing conversion", "sources": {}, "errors": []}
        )
        batch.save(r)
        batch.start_work(r["id"], [item["id"], "missing"], "check")
        batch.WORKERS[r["id"]].join(15)
        updated = batch.detail(r["id"])
        self.assertIsNone(updated["operation"])
        self.assertIn("checks", updated["items"][0])
        self.assertTrue(updated["items"][1]["errors"])

    def test_embedded_story_images_are_preserved_as_references(self):
        import base64

        r = batch.create()
        image = fixture_image()
        uri = "data:image/png;base64," + base64.b64encode(image).decode()
        html = (
            '<script>const stories=[{"title":"Start","text":["Samuel waits."],"image":0}]; const assets='
            + json.dumps([uri])
            + ";</script>"
        )
        batch.upload(r["id"], "story", "Title/index.html", html.encode())
        batch.upload(r["id"], "exercise", "Title/index.html", b"<title>Game</title>")
        r = batch.discover(r["id"])
        r = batch.prepare(r["id"], [r["items"][0]["id"]])
        dest = core.DATA / "requests" / r["items"][0]["requestId"]
        self.assertEqual((dest / "reference/scene_1.png").read_bytes(), image)
        self.assertNotIn(uri, (dest / "source-summary.json").read_text())

    def test_valid_draft_batch_export_and_invalid_neighbour(self):
        import audio_profiles as profiles

        p = project()
        r = self.source(title=p["Title"])
        r = batch.prepare(r["id"], [r["items"][0]["id"]])
        item = r["items"][0]
        p["Levels"] = "Lower Level"
        pid = core.create_project(p)
        root = core.project_dir(pid)
        request = core.read_json(core.DATA / "requests" / item["requestId"] / "request.json")
        batch.bind_import(request, pid)
        self.assertEqual(batch.spec_errors(pid), [])
        for i in range(len(p["Scenes"])):
            core.put_image(pid, i, fixture_image())
        opts = {**core.settings(), "engine": "kokoro"}
        meta = core.read_json(root / "meta.json")
        meta["activeAudio"] = {"profile": profiles.profile(opts), "options": opts, "path": "audio"}
        core.atomic(root / "meta.json", meta)
        for clip in core.clips(core.read_json(root / "activity.json")):
            raw = wav(clip["Text"])
            core.atomic(root / "audio" / clip["Name"], raw, True)
            core.atomic(
                root / "audio/.progress" / (clip["Name"] + ".json"),
                {
                    "Fingerprint": profiles.clip_fingerprint(clip, opts),
                    "AudioHash": core.digest(raw),
                },
            )
        r["items"][0]["pid"] = pid
        r["items"].append({"id": "invalid", "title": "No conversion", "sources": {}, "errors": []})
        batch.save(r)
        batch.start_work(r["id"], [item["id"], "invalid"], "export", draft=True)
        batch.WORKERS[r["id"]].join(45)
        result = batch.detail(r["id"])
        self.assertIsNone(result["operation"])
        self.assertEqual(result["exportedCount"], 1, result)
        archive = batch.folder(r["id"]) / "exports" / result["download"].rsplit("/", 1)[1]
        with zipfile.ZipFile(archive) as z:
            self.assertIn("BATCH CHECKS.json", z.namelist())
            self.assertTrue(any(name.endswith(".zip") for name in z.namelist()))
        self.assertTrue(result["items"][1]["errors"])

    def test_repeated_binding_finds_previous_import_after_receipt_loss(self):
        r, item, pid = self.linked()
        request = core.read_json(core.DATA / "requests" / item["requestId"] / "request.json")
        self.assertEqual(batch.existing_import(request), pid)

    def test_export_policy_does_not_weaken_if_companion_request_is_edited(self):
        r, item, pid = self.linked()
        file = core.DATA / "requests" / item["requestId"] / "request.json"
        request = core.read_json(file)
        request["RequireVideoScripts"] = False
        core.atomic(file, request)
        with patch.object(core, "validate", return_value=[]) as validate:
            batch.spec_errors(pid)
            self.assertTrue(validate.call_args.args[1]["RequireVideoScripts"])
