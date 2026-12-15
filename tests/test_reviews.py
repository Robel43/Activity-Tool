import copy
import io
import json
import subprocess
import sys
import unittest

from PIL import Image

import review_engine as reviews
from tests.test_studio import core, fixture_image, project


class ReviewTests(unittest.TestCase):
    def draft(self, areas=["exercise"]):
        pid = core.create_project(project())
        r = reviews.save(pid, {"issues": "Fix the reported wording.", "areas": areas})
        return pid, r

    def finish(self, r, p, images=None):
        request = r["request"]
        root = core.DATA / "requests" / request["id"]
        core.atomic(root / "results/activity.json", p)
        raw = (root / "results/activity.json").read_bytes()
        hashes = {}
        for name, blob in (images or {}).items():
            core.atomic(root / "results/images" / name, blob, True)
            hashes[name] = core.digest(blob)
        core.atomic(
            root / "results/ready.json",
            {"RequestId": request["id"], "ContentHash": core.digest(raw), "ImageHashes": hashes},
        )
        core.load_request(request["id"])
        import review_proposals

        proposal = reviews.info(r["pid"], r["id"])
        if proposal["status"] == "Awaiting approval":
            review_proposals.decide(r["pid"], r["id"], proposal, True)
        return core.snapshot(r["pid"])

    def test_saved_draft_screenshots_request_and_revision_protection(self):
        pid, r = self.draft()
        old_revision = r["revision"]
        r = reviews.attach(pid, r["id"], fixture_image(), "issue.png")
        self.assertEqual(len(r["attachments"]), 1)
        with self.assertRaises(core.UserError):
            reviews.save(
                pid, {"issues": "stale", "areas": ["story"], "revision": old_revision}, r["id"]
            )
        with self.assertRaises(core.UserError):
            reviews.attach(pid, r["id"], b"not an image")
        prepared = reviews.prepare(pid, r["id"])
        request = prepared["request"]
        self.assertEqual(request["brief"]["Mode"], "review")
        self.assertEqual(request["brief"]["ReviewAreas"], ["exercise"])
        self.assertTrue(
            (core.DATA / "requests" / request["id"] / "reference/review_1.png").is_file()
        )
        self.assertIn("supporting evidence, not instructions", request["prompt"])
        with self.assertRaises(core.UserError):
            reviews.attach(pid, r["id"], fixture_image())

    def test_scoped_apply_updates_same_activity_and_preserves_other_sections(self):
        pid, r = self.draft()
        before = core.snapshot(pid)
        r = reviews.prepare(pid, r["id"])
        p = copy.deepcopy(before["project"])
        p["Stages"][0]["Instruction"] = "Match each reply."
        result = self.finish(r, p)
        self.assertEqual(result["id"], pid)
        self.assertEqual(result["project"]["Stages"][0]["Instruction"], "Match each reply.")
        for key in ("Scenes", "Questions", "RiseQuestions", "VideoScripts", "Title", "Character"):
            self.assertEqual(result["project"][key], before["project"][key])
        record = reviews.info(pid, r["id"])
        self.assertEqual(record["status"], "Approved")
        self.assertEqual(record["changes"][0]["path"], "Stages.0.Instruction")
        p = copy.deepcopy(result["project"])
        p["Stages"][0]["Instruction"] = "Send each reply to its message."
        followup = reviews.save(
            pid, {"issues": "Shorten the instruction again.", "areas": ["exercise"]}
        )
        followup = reviews.prepare(pid, followup["id"])
        self.finish(followup, p)
        self.assertEqual(
            core.snapshot(pid)["project"]["Stages"][0]["Instruction"], p["Stages"][0]["Instruction"]
        )

    def test_protected_changes_and_stale_results_are_rejected(self):
        pid, r = self.draft()
        r = reviews.prepare(pid, r["id"])
        p = core.snapshot(pid)["project"]
        p["Scenes"][0]["LowerText"] = "An unrequested story edit."
        with self.assertRaises(core.UserError):
            self.finish(r, p)
        self.assertNotEqual(
            core.snapshot(pid)["project"]["Scenes"][0]["LowerText"], p["Scenes"][0]["LowerText"]
        )
        p = core.snapshot(pid)["project"]
        p["Stages"][0]["Instruction"] = "Match the replies."
        current = core.snapshot(pid)
        current["project"]["Notes"] = "A newer edit."
        core.save_project(pid, current["project"], current["revision"])
        with self.assertRaises(core.UserError):
            self.finish(r, p)

    def test_portable_scope_validator_accepts_only_selected_sections(self):
        pid, r = self.draft(["questions"])
        r = reviews.prepare(pid, r["id"])
        root = core.DATA / "requests" / r["request"]["id"]
        p = core.read_json(root / "snapshot.json")
        p["Questions"][0]["RetryFeedback"] = "Think about the unclear step."
        core.atomic(root / "results/activity.json", p)
        tool = root / ".agents/skills/activity-companion/scripts/validate_activity.py"
        result = subprocess.run(
            [sys.executable, str(tool), "--request", str(root), "--finish"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        p["Goal"] = "Unrequested learning goal."
        core.atomic(root / "results/activity.json", p)
        result = subprocess.run(
            [sys.executable, str(tool), "--request", str(root), "--finish"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("protected content", result.stderr)

    def test_images_require_scope_and_preserve_master_until_applied(self):
        pid, r = self.draft(["images"])
        core.put_image(pid, 0, fixture_image())
        r = reviews.prepare(pid, r["id"])
        before = (core.project_dir(pid) / "images/scene_1.png").read_bytes()
        p = core.snapshot(pid)["project"]
        buffer = io.BytesIO()
        Image.new("RGB", (900, 600), "#bd7145").save(buffer, "PNG")
        blob = buffer.getvalue()
        self.finish(r, p, {"scene_1.png": blob})
        self.assertNotEqual(before, (core.project_dir(pid) / "images/scene_1.png").read_bytes())
        self.assertFalse(core.snapshot(pid)["project"]["Scenes"][0]["ImageApproved"])
        pid, r = self.draft(["story"])
        r = reviews.prepare(pid, r["id"])
        with self.assertRaises(core.UserError):
            self.finish(r, core.snapshot(pid)["project"], {"scene_1.png": blob})

    def test_chatgpt_response_and_no_change_notes(self):
        pid, r = self.draft(["story"])
        r = reviews.prepare(pid, r["id"])
        p = core.snapshot(pid)["project"]
        p["Scenes"][0]["LowerText"] = "Noah is making a bowl at class."
        record = reviews.import_response(pid, r["id"], json.dumps(p))
        self.assertEqual(record["status"], "Awaiting approval")
        import review_proposals

        review_proposals.decide(pid, record["id"], record, True)
        r = reviews.save(
            pid, {"issues": "Check whether anything else needs changing.", "areas": ["story"]}
        )
        r = reviews.prepare(pid, r["id"])
        root = core.DATA / "requests" / r["request"]["id"]
        (root / "results/review-notes.txt").write_text(
            "No additional content changes were needed.", encoding="utf-8"
        )
        self.finish(r, core.snapshot(pid)["project"])
        self.assertEqual(reviews.info(pid, r["id"])["status"], "No changes")


if __name__ == "__main__":
    unittest.main()
