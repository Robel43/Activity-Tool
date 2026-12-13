import copy
import json
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests.test_studio import core, fresh_design, project, ready_project


class WorkspaceTests(unittest.TestCase):
    def finish(self, request, p):
        folder = core.DATA / "requests" / request["id"]
        core.atomic(folder / "results/activity.json", p)
        raw = (folder / "results/activity.json").read_bytes()
        marker = {"RequestId": request["id"], "ContentHash": core.digest(raw), "ImageHashes": {}}
        core.atomic(folder / "results/ready.json", marker)
        return folder

    def test_edit_request_repeated_updates_same_project_and_conflict(self):
        pid = core.create_project(project())
        r = core.prepare_edit(pid)
        self.assertEqual(r["brief"]["Mode"], "edit")
        self.assertNotIn("CharacterPlan", r["brief"])
        p = core.read_json(core.DATA / "requests" / r["id"] / "snapshot.json")
        p["Scenes"][0]["LowerText"] = "Noah is learning to make a bowl."
        folder = self.finish(r, p)
        first = core.load_request(r["id"])
        self.assertEqual(first["id"], pid)
        self.assertFalse(core.request_pending(folder))
        self.assertEqual(core.load_request(r["id"])["revision"], first["revision"])
        p = core.read_json(folder / "snapshot.json")
        p["Scenes"][1]["LowerText"] = "The next step is unclear. Noah asks for help."
        self.finish(r, p)
        self.assertTrue(core.request_pending(folder))
        second = core.load_request(r["id"])
        self.assertEqual(second["id"], pid)
        self.assertEqual(second["project"]["Scenes"][1]["LowerText"], p["Scenes"][1]["LowerText"])
        self.assertGreater(second["revision"], first["revision"])
        p = core.read_json(folder / "snapshot.json")
        p["Goal"] = "A revised learning goal."
        self.finish(r, p)
        current = core.snapshot(pid)
        current["project"]["Notes"] = "A newer teacher edit."
        core.save_project(pid, current["project"], current["revision"])
        with self.assertRaises(core.UserError):
            core.load_request(r["id"])
        self.assertEqual(core.snapshot(pid)["project"]["Notes"], "A newer teacher edit.")

    def test_character_rename_keeps_matching_images_current(self):
        pid = ready_project()
        initial = core.snapshot(pid)
        p = initial["project"]
        old_name = p["Character"]
        p["Character"] = "Ben"
        p["CharacterDescription"] = p["CharacterDescription"].replace(old_name, "Ben")
        p["Scenes"][0]["ImagePrompt"] = p["Scenes"][0]["ImagePrompt"].replace(old_name, "Ben")
        p["Scenes"][1]["ImagePrompt"] += " Move the scene outdoors."
        saved = core.save_project(pid, p, initial["revision"], initial["syncToken"])

        self.assertTrue(saved["images"][0]["approved"])
        self.assertTrue(saved["images"][2]["approved"])
        self.assertFalse(saved["images"][1]["current"])
        self.assertFalse(saved["images"][1]["approved"])

        p = saved["project"]
        p["Character"] = "Tom"
        p["CharacterDescription"] = p["CharacterDescription"].replace("Ben", "Tom")
        saved = core.save_project(pid, p, saved["revision"], saved["syncToken"])
        self.assertFalse(saved["images"][1]["current"])

    def test_external_source_write_changes_token_without_revision_and_blocks_stale_save(self):
        pid = core.create_project(project())
        first = core.snapshot(pid)
        p = copy.deepcopy(first["project"])
        p["Scenes"][0]["LowerText"] = "Noah makes a bowl at class."
        core.atomic(core.project_dir(pid) / "activity.json", p)
        self.assertNotEqual(core.project_token(pid), first["syncToken"])
        self.assertEqual(core.snapshot(pid)["revision"], first["revision"])
        with self.assertRaises(core.UserError):
            core.save_project(pid, first["project"], first["revision"], first["syncToken"])
        current = core.snapshot(pid)
        current["project"]["Notes"] = "Keep the new story."
        saved = core.save_project(
            pid, current["project"], current["revision"], current["syncToken"]
        )
        self.assertEqual(saved["project"]["Scenes"][0]["LowerText"], p["Scenes"][0]["LowerText"])

    def test_editor_snapshot_defers_media_checks_without_weakening_export(self):
        from exporter import capture_export

        pid = ready_project()
        root = core.project_dir(pid)
        with (
            patch("wave_bundle.assemble") as assemble,
            patch.object(core, "audio_status") as audio_status,
        ):
            editor = core.snapshot(pid, editor_only=True)
        assemble.assert_not_called()
        audio_status.assert_not_called()
        self.assertTrue(editor["checksPending"])
        self.assertTrue(editor["images"][0]["approved"])
        self.assertNotIn("ready", editor)

        checked = core.snapshot(pid)
        self.assertTrue(checked["ready"])
        saved = core.save_project(
            pid, editor["project"], editor["revision"], editor["syncToken"], editor_only=True
        )
        self.assertTrue(saved["checksPending"])

        clip = next(clip for clip in checked["clips"] if not clip.get("Parts"))
        (root / "audio" / clip["Name"]).write_bytes(b"Broken recording")
        self.assertEqual(saved["syncToken"], core.snapshot(pid, editor_only=True)["syncToken"])
        self.assertFalse(core.snapshot(pid)["ready"])
        with self.assertRaisesRegex(core.UserError, "WAV recordings need generating or updating"):
            capture_export(pid, draft=False)

        project_on_disk = core.read_json(root / "activity.json")
        project_on_disk["Notes"] = "Edited outside Studio."
        core.atomic(root / "activity.json", project_on_disk)
        with self.assertRaisesRegex(core.UserError, "newer saved update"):
            core.save_project(
                pid, saved["project"], saved["revision"], saved["syncToken"], editor_only=True
            )

    def test_external_write_during_snapshot_cannot_hide_the_new_content(self):
        pid = core.create_project(project())
        root = core.project_dir(pid)
        read = core.read_json
        changed = False

        def concurrent_read(path):
            nonlocal changed
            result = read(path)
            if str(path) == str(root / "activity.json") and not changed:
                changed = True
                p = copy.deepcopy(result)
                p["Notes"] = "Written while the editor was loading."
                core.atomic(path, p)
            return result

        with patch.object(core, "read_json", side_effect=concurrent_read):
            result = core.snapshot(pid)
        self.assertEqual(result["project"]["Notes"], "Written while the editor was loading.")
        self.assertEqual(result["syncToken"], core.project_token(pid))

    def test_validated_exercise_followup_and_watcher(self):
        pid = core.create_project(project())
        r = core.prepare_exercise(pid)
        p = core.read_json(core.DATA / "requests" / r["id"] / "snapshot.json")
        fresh_design(p, r)
        fresh_design(p, r)
        p["Stages"][0]["Title"] = "First revision"
        folder = self.finish(r, p)
        core.load_request(r["id"])
        p = core.read_json(folder / "snapshot.json")
        p["Stages"][0]["Title"] = "Second revision"
        self.finish(r, p)
        import server

        stop = threading.Event()
        worker = threading.Thread(target=server.watch_requests, args=(stop,), daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if core.snapshot(pid)["project"]["Stages"][0]["Title"] == "Second revision":
                    break
                time.sleep(0.05)
            self.assertEqual(core.snapshot(pid)["project"]["Stages"][0]["Title"], "Second revision")
        finally:
            stop.set()
            worker.join(2)

    def test_reservations_unique_across_parallel_pending_drafts_and_preserved_for_updates(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            requests = list(
                pool.map(
                    lambda i: core.prepare_request(
                        {"Title": f"Diversity test {i}", "Scenes": 5, "Levels": "Lower Level"}
                    ),
                    range(10),
                )
            )
        plans = [r["brief"]["CharacterPlan"] for r in requests]
        self.assertEqual(len({x["Name"] for x in plans}), 10)
        self.assertNotIn("Maya", [x["Name"] for x in plans])
        self.assertGreaterEqual(len({x["Background"] for x in plans}), 7)
        history = core.read_json(core.DATA / "character-history.json")
        self.assertTrue(
            all(a["Background"] != b["Background"] for a, b in zip(history, history[1:]))
        )
        pid = core.create_project(project())
        before = len(history)
        for make in (core.prepare_edit, core.prepare_video, core.prepare_exercise):
            self.assertNotIn("CharacterPlan", make(pid)["brief"])
        self.assertEqual(len(core.read_json(core.DATA / "character-history.json")), before)
        p = project()
        r = requests[0]
        errors = core.validate(p, r["brief"])
        self.assertTrue(any("reserved new" in x for x in errors))
        p = core.request_example(r["brief"])
        old_title = p["Title"]
        p["Title"] = r["brief"]["Title"]
        p["Levels"] = "Lower Level"
        for script in p["VideoScripts"].values():
            script["Scenes"][0]["Speech"] = script["Scenes"][0]["Speech"].replace(
                old_title, p["Title"]
            )
        self.assertEqual(core.validate(p, r["brief"]), [])
        self.assertIn("CharacterPlan", r["chatgpt"])

    def test_edit_validator_handoff_is_portable(self):
        pid = core.create_project(project())
        r = core.prepare_edit(pid)
        folder = core.DATA / "requests" / r["id"]
        p = core.read_json(folder / "snapshot.json")
        p["Notes"] = "Changed with Codex."
        core.atomic(folder / "results/activity.json", p)
        run = subprocess.run(
            [
                sys.executable,
                str(folder / ".agents/skills/activity-companion/scripts/validate_activity.py"),
                "--request",
                str(folder),
                "--finish",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(core.read_json(folder / "results/ready.json")["MissingImages"], [])
        self.assertEqual(core.load_request(r["id"])["project"]["Notes"], "Changed with Codex.")

    def test_new_draft_followup_and_dynamic_example_update_same_activity(self):
        r = core.prepare_request({"Title": "A fresh Activity", "Scenes": 5, "Levels": "Both"})
        p = core.request_example(r["brief"])
        old_title = p["Title"]
        p["Title"] = r["brief"]["Title"]
        plan = r["brief"]["CharacterPlan"]
        for script in p["VideoScripts"].values():
            script["Scenes"][0]["Speech"] = script["Scenes"][0]["Speech"].replace(
                old_title, p["Title"]
            )
        self.assertEqual(p["Character"], plan["Name"])
        self.assertIn(plan["Background"], p["CharacterDescription"])
        self.assertNotIn('"Character": "Noah"', r["chatgpt"])
        self.assertIn(plan["Name"], r["chatgpt"])
        folder = self.finish(r, p)
        first = core.load_request(r["id"])
        p = core.read_json(folder / "snapshot.json")
        p["Notes"] = "Follow-up on the same draft."
        self.finish(r, p)
        second = core.load_request(r["id"])
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(second["project"]["Notes"], p["Notes"])

    def test_chatgpt_full_update_preserves_assets_and_completes_request(self):
        pid = ready_project()
        first = core.snapshot(pid)
        request = core.prepare_edit(pid)
        p = copy.deepcopy(first["project"])
        p["Notes"] = "ChatGPT correction."
        for scene in p["Scenes"]:
            for k in ("ImageApproved", "ImageFingerprint", "ImageFile"):
                scene.pop(k, None)
        result = core.import_edit(
            pid, json.dumps(p), first["revision"], first["syncToken"], request["id"]
        )
        self.assertEqual(result["project"]["Notes"], p["Notes"])
        self.assertTrue(all(s["ImageApproved"] for s in result["project"]["Scenes"]))
        self.assertFalse(core.request_pending(core.DATA / "requests" / request["id"]))


if __name__ == "__main__":
    unittest.main()
