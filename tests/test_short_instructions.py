import copy
import json
import unittest

from companion.exercise_format import simple_errors
from game_rules import GUIDES, LAYOUTS, guide_for, instruction_text
from tests.test_studio import core, exporter, project, ready_project


class ShortInstructionTests(unittest.TestCase):
    def test_short_guides_are_identical_in_player_and_wav_script(self):
        p = project()
        clips = {c["Name"]: c["Text"] for c in core.clips(p)}
        for i, s in enumerate(p["Stages"]):
            self.assertLessEqual(len(s["Instruction"].split()), 12)
            self.assertEqual(
                clips[f"stage_{i+1:02}_instruction.wav"], s["Instruction"] + "\n" + guide_for(s, i)
            )
        text = exporter.player(p, "exercise")
        data = json.JSONDecoder().raw_decode(text[text.index("const P=") + 8 :])[0]
        self.assertEqual(data["StageGuides"], [guide_for(s, i) for i, s in enumerate(p["Stages"])])
        self.assertEqual(data["StageInstructions"], [s["Instruction"] for s in p["Stages"]])
        for kind, layouts in LAYOUTS.items():
            for layout in layouts:
                s = {"Type": kind, "Layout": layout, "Instruction": "Complete the task."}
                self.assertLessEqual(len(guide_for(s, 0).split()), 35)
                self.assertIn(guide_for(s, 0), instruction_text(s, 0))
                self.assertIn("skip", guide_for(s, 0))
                self.assertNotIn("skip", guide_for(s, 5))
                self.assertNotIn("This is the last stage", guide_for(s, 5))

    def test_fresh_redesign_rejects_long_task_but_existing_content_still_opens(self):
        p = project()
        self.assertEqual(simple_errors(p), [])
        p["Stages"][0]["Instruction"] = " ".join(["word"] * 13) + "."
        self.assertTrue(any("12 words" in e for e in simple_errors(p)))
        core.parse_activity(json.dumps(p))
        pid = core.create_project(project())
        request = core.prepare_exercise(pid)
        self.assertIn("up to 12 words", request["prompt"])
        self.assertIn("SHORT EXERCISE INSTRUCTIONS", request["chatgpt"])

    def test_only_changed_instruction_wavs_need_updating(self):
        pid = ready_project()
        root = core.project_dir(pid)
        p = core.snapshot(pid)["project"]
        opts = core.settings()
        hashes = {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        expected = []
        for clip in core.clips(p):
            if clip["Name"].startswith("stage_") and clip["Name"].endswith("_instruction.wav"):
                record = root / "audio/.progress" / (clip["Name"] + ".json")
                metadata = core.read_json(record)
                old = {**clip, "Text": clip["Text"] + " Longer old directions."}
                metadata["Fingerprint"] = core.fingerprint(old, opts)
                core.atomic(record, metadata)
                expected.append(clip["Name"])
        fresh = core.snapshot(pid)
        self.assertEqual(
            [c["Name"] for c in fresh["clips"] if c["Status"] == "Needs updating"], expected
        )
        self.assertEqual(
            hashes, {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        )


if __name__ == "__main__":
    unittest.main()
