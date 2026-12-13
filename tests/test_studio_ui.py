"""Image review concurrency and derived authoring status without provider calls."""

import copy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import runner_status
import studio_status
from tests.test_studio import core, fixture_image, project


class StudioUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def image_project(self):
        pid = core.create_project(project())
        for i in range(5):
            core.put_image(pid, i, fixture_image())
        return pid

    def approve(self, pid, index=0):
        snap = core.snapshot(pid, editor_only=True)
        return core.review_image(
            pid, index, True, snap["revision"], snap["syncToken"], editor_only=True
        )

    def test_reapprove_existing_image_after_visual_prompt_change(self):
        pid = self.image_project()
        self.approve(pid)
        snap = core.snapshot(pid, editor_only=True)
        p = copy.deepcopy(snap["project"])
        p["CharacterDescription"] += " A different jacket is visible."
        changed = core.save_project(pid, p, snap["revision"], snap["syncToken"], editor_only=True)
        self.assertFalse(changed["images"][0]["current"])
        self.assertFalse(changed["images"][0]["approved"])
        before = (core.project_dir(pid) / "images/scene_1.png").read_bytes()
        checked = self.approve(pid)
        self.assertTrue(checked["images"][0]["current"])
        self.assertTrue(checked["images"][0]["approved"])
        self.assertFalse(checked["images"][1]["current"])
        self.assertEqual(before, (core.project_dir(pid) / "images/scene_1.png").read_bytes())
        self.assertFalse(checked["project"]["Reviewed"])

    def test_title_only_edit_keeps_image_review(self):
        pid = self.image_project()
        self.approve(pid)
        snap = core.snapshot(pid, editor_only=True)
        p = copy.deepcopy(snap["project"])
        p["Title"] = "A clearer activity title"
        result = core.save_project(pid, p, snap["revision"], snap["syncToken"], editor_only=True)
        self.assertTrue(result["images"][0]["approved"])

    def test_review_rejects_changed_image_or_newer_revision(self):
        pid = self.image_project()
        old = core.snapshot(pid, editor_only=True)
        core.put_image(pid, 0, fixture_image())
        with self.assertRaisesRegex(core.UserError, "changed"):
            core.review_image(pid, 0, True, old["revision"], old["syncToken"], editor_only=True)
        self.assertFalse(core.snapshot(pid, editor_only=True)["images"][0]["approved"])

    def test_missing_image_cannot_be_approved(self):
        pid = core.create_project(project())
        snap = core.snapshot(pid, editor_only=True)
        with self.assertRaisesRegex(core.UserError, "Upload"):
            core.review_image(pid, 0, True, snap["revision"], snap["syncToken"], editor_only=True)

    def test_manual_upload_resolves_historical_runner_warning(self):
        pid = core.create_project(project())
        folder = core.DATA / "requests" / ("a" * 32)
        core.atomic(folder / "request.json", {"Title": "Conversion"})
        core.atomic(folder / "imported.json", {"id": pid})
        original = {"state": "Images missing", "reason": "Original image missing"}
        core.atomic(folder / ".runner-result", original)
        self.assertEqual(runner_status.info(folder)["state"], "Images missing")
        for i in range(5):
            core.put_image(pid, i, fixture_image())
        self.assertEqual(runner_status.info(folder)["state"], "Finished")
        self.assertEqual(core.read_json(folder / ".runner-result"), original)
        result = studio_status.overview()
        self.assertEqual(result["projects"][pid]["missing"], 0)
        self.assertEqual(result["projects"][pid]["unapproved"], 5)
        self.assertEqual(result["notifications"][0]["kind"], "Image review")

    def test_status_updates_after_upload_and_review_without_wav_or_key_reads(self):
        pid = core.create_project(project())
        first = studio_status.overview()
        self.assertEqual(first["projects"][pid]["missing"], 5)
        for i in range(5):
            core.put_image(pid, i, fixture_image())
            self.approve(pid, i)
        result = studio_status.overview()
        self.assertEqual(result["projects"][pid]["approved"], 5)
        self.assertFalse([n for n in result["notifications"] if n["id"] == "images-" + pid])
        self.assertFalse(result["projects"][pid]["reviewed"])

    def test_runner_uses_active_request_heartbeat_and_reports_offline_queue(self):
        folder = core.DATA / "requests" / ("b" * 32)
        core.atomic(folder / "request.json", {"Title": "Queued activity"})
        core.atomic(folder / ".runner-queued", {"time": time.time()})
        result = studio_status.overview()
        self.assertEqual(result["runner"]["state"], "Offline")
        self.assertEqual(result["runner"]["queued"], 1)
        core.atomic(folder / ".runner-claim", {"time": time.time()})
        core.atomic(folder / ".runner-heartbeat", {"time": time.time()})
        result = studio_status.overview()
        self.assertEqual(result["runner"]["state"], "Connected")
        self.assertEqual(result["runner"]["running"], 1)

    def test_stale_claim_is_not_shown_as_actively_running(self):
        folder = core.DATA / "requests" / ("c" * 32)
        core.atomic(folder / "request.json", {"Title": "Interrupted activity"})
        core.atomic(folder / ".runner-claim", {"time": time.time() - 600})
        core.atomic(folder / ".runner-heartbeat", {"time": time.time() - 600})
        result = studio_status.overview()
        self.assertEqual(result["runner"]["state"], "Offline")
        self.assertEqual(result["runner"]["running"], 0)
        self.assertEqual(result["runner"]["stalled"], 1)


if __name__ == "__main__":
    unittest.main()
