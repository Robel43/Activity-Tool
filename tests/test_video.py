"""Presenter-script format, migration, export and companion regression checks."""

import copy
import json
import subprocess
import sys
import unittest
import zipfile
from xml.etree import ElementTree as ET

from companion.video_format import video_errors, video_opening, without_video
from tests.test_studio import core, exporter, project, ready_project


class VideoTests(unittest.TestCase):
    def test_title_first_opening_for_both_levels_and_legacy_compatibility(self):
        p = project()
        for script in p["VideoScripts"].values():
            self.assertTrue(script["Scenes"][0]["Speech"].startswith(video_opening(p)))
        self.assertEqual(video_errors(p, True, require_opening=True), [])
        old = copy.deepcopy(p)
        old["VideoScripts"]["LowerLevel"]["Scenes"][0][
            "Speech"
        ] = "Welcome. Let us see what Noah does at pottery class."
        self.assertTrue(
            any(
                "start the introduction" in e for e in video_errors(old, True, require_opening=True)
            )
        )
        self.assertEqual(video_errors(old, True), [])  # Existing projects remain editable.
        pid = core.create_project(old)
        request = core.prepare_video(pid)
        self.assertIn("Hi, today we are going to learn about", request["prompt"])
        self.assertIn("before introducing the story example", request["prompt"])
        self.assertIn("Immediately explain what the concept means", request["chatgpt"])
        self.assertTrue(
            any("start the introduction" in e for e in core.validate(old, request["brief"]))
        )
        with self.assertRaises(core.UserError):
            core.apply_video(pid, old["VideoScripts"])
        wrong = copy.deepcopy(p)
        wrong["VideoScripts"]["Level1"]["Scenes"][0][
            "Speech"
        ] = "Hi, today we are going to learn about another Activity. Clarification helps us understand."
        self.assertTrue(video_errors(wrong, True, require_opening=True))

    def test_new_briefs_teach_the_concept_and_require_grammar_review(self):
        pid = core.create_project(project())
        request = core.prepare_video(pid)
        self.assertIn("why it matters", request["prompt"])
        self.assertIn("practical tips", request["chatgpt"])
        self.assertIn("black headphones alone is also grammatical", request["chatgpt"])
        self.assertIn("Lower Level: familiar words", request["chatgpt"])
        self.assertIn("Level 1: explain cause and effect", request["chatgpt"])
        self.assertIn("subject-verb agreement", request["chatgpt"])

    def test_story_wording_edit_invalidates_affected_audio_without_deleting_files(self):
        pid = ready_project()
        before = core.snapshot(pid)
        root = core.project_dir(pid)
        hashes = {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        p = before["project"]
        p["Scenes"][0]["LowerText"] = p["Scenes"][0]["LowerText"].replace("Noah", "Today, Noah", 1)
        after = core.save_project(pid, p, before["revision"])
        changed = [c["Name"] for c in after["clips"] if c["Status"] == "Needs updating"]
        self.assertTrue(changed)
        self.assertTrue(all(n.startswith("lower_story_01_") for n in changed), changed)
        self.assertFalse(after["videos"]["LowerLevel"]["current"])
        self.assertEqual(
            hashes, {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        )

    def test_export_speech_matches_word_and_is_separate_from_story(self):
        pid = ready_project()
        p = core.snapshot(pid)["project"]
        root = core.project_dir(pid)
        for key, lower in [("LowerLevel", True), ("Level1", False)]:
            v = p["VideoScripts"][key]
            text = exporter.video(p, lower)
            self.assertEqual(video_errors(p, True), [])
            self.assertEqual(v["Scenes"][0]["Title"], "Introduction")
            self.assertEqual(v["Scenes"][-1]["Title"], "Activity Summary")
            file = root / (key + ".docx")
            exporter.word(p, root, file, lower)
            with zipfile.ZipFile(file) as z:
                doc = ET.fromstring(z.read("word/document.xml"))
                paragraphs = [
                    "".join(el.itertext())
                    for el in doc.iter(
                        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                    )
                ]
            for scene in v["Scenes"]:
                self.assertIn(scene["Speech"], text)
                self.assertIn(scene["Speech"], paragraphs)
                self.assertIn(scene["VisualDirection"], text)
            self.assertNotEqual(
                v["Scenes"][0]["Speech"], p["Scenes"][0]["LowerText" if lower else "Text"]
            )

    def test_video_edit_preserves_audio_images_and_resets_review(self):
        pid = ready_project()
        before = core.snapshot(pid)
        root = core.project_dir(pid)
        hashes = {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        p = copy.deepcopy(before["project"])
        p["VideoScripts"]["LowerLevel"]["Scenes"][0]["Speech"] += " Let us begin."
        after = core.save_project(pid, p, before["revision"])
        self.assertFalse(after["project"]["Reviewed"])
        self.assertEqual(before["images"], after["images"])
        self.assertEqual(core.audio_map(before["project"]), core.audio_map(after["project"]))
        self.assertEqual(
            hashes, {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        )
        self.assertTrue(after["videos"]["LowerLevel"]["current"])
        p = after["project"]
        p["Scenes"][0]["LowerText"] += " He is ready."
        changed = core.save_project(pid, p, after["revision"])
        self.assertFalse(changed["videos"]["LowerLevel"]["current"])
        self.assertTrue(changed["videos"]["Level1"]["current"])
        with self.assertRaises(core.UserError):
            core.confirm_video(pid, "LowerLevel", after["revision"])
        confirmed = core.confirm_video(pid, "LowerLevel", changed["revision"])
        self.assertTrue(confirmed["videos"]["LowerLevel"]["current"])
        self.assertFalse(confirmed["project"]["Reviewed"])

    def test_legacy_project_and_chatgpt_video_import(self):
        p = project()
        scripts = p.pop("VideoScripts")
        pid = core.create_project(p)
        self.assertFalse(core.snapshot(pid)["videos"]["LowerLevel"]["present"])
        self.assertIn("NEEDS PREPARING", exporter.video(p, True))
        with self.assertRaises(core.UserError):
            exporter.make_export(pid)
        result = core.import_video(
            pid, "```json\n" + json.dumps({"VideoScripts": scripts}) + "\n```"
        )
        self.assertTrue(result["videos"]["LowerLevel"]["current"])
        self.assertEqual(without_video(result["project"]), without_video(p))
        changed = copy.deepcopy(result["project"])
        changed["Goal"] = "A different goal"
        with self.assertRaises(core.UserError):
            core.import_video(pid, json.dumps(changed))
        with self.assertRaises(core.UserError):
            core.import_video(pid, "[]")

    def test_video_companion_helper_and_in_place_import(self):
        p = project()
        scripts = p.pop("VideoScripts")
        pid = core.create_project(p)
        r = core.prepare_video(pid)
        folder = core.DATA / "requests" / r["id"]
        self.assertEqual(r["brief"]["Mode"], "video")
        self.assertIn("VideoScripts structure example", r["chatgpt"])
        self.assertTrue(
            (folder / ".agents/skills/activity-companion/scripts/video_format.py").is_file()
        )
        result = core.read_json(folder / "snapshot.json")
        result["VideoScripts"] = scripts
        core.atomic(folder / "results/activity.json", result)
        check = subprocess.run(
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
        self.assertEqual(check.returncode, 0, check.stderr)
        marker = core.read_json(folder / "results/ready.json")
        self.assertEqual(marker["MissingImages"], [])
        loaded = core.load_request(r["id"])
        self.assertEqual(loaded["id"], pid)
        self.assertEqual(without_video(loaded["project"]), without_video(p))
        self.assertEqual(core.load_request(r["id"])["revision"], loaded["revision"])

    def test_pending_companion_cannot_replace_new_story_or_video_edits(self):
        for target in ["story", "video"]:
            pid = core.create_project(project())
            r = core.prepare_video(pid)
            folder = core.DATA / "requests" / r["id"]
            original = core.read_json(folder / "snapshot.json")
            core.atomic(folder / "results/activity.json", original)
            raw = (folder / "results/activity.json").read_bytes()
            core.atomic(
                folder / "results/ready.json",
                {"RequestId": r["id"], "ContentHash": core.digest(raw), "ImageHashes": {}},
            )
            snap = core.snapshot(pid)
            p = snap["project"]
            if target == "story":
                p["Scenes"][0]["LowerText"] += " He is ready."
            else:
                p["VideoScripts"]["LowerLevel"]["Scenes"][0]["Speech"] += " Let us begin."
            core.save_project(pid, p, snap["revision"])
            with self.assertRaises(core.UserError):
                core.load_request(r["id"])

    def test_video_format_rejects_missing_coverage_and_story_copy(self):
        p = project()
        v = p["VideoScripts"]["LowerLevel"]
        v["Scenes"][0]["Speech"] = p["Scenes"][0]["LowerText"]
        self.assertTrue(any("copying" in e for e in video_errors(p, True)))
        v["Scenes"][1]["StoryScenes"] = [2, 1]
        self.assertTrue(any("event order" in e for e in video_errors(p, True)))
        v["Scenes"].pop()
        self.assertTrue(any("five video scenes" in e for e in video_errors(p, True)))


if __name__ == "__main__":
    unittest.main()
