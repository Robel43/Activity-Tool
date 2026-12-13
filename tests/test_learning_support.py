import copy
import json
import unittest

from companion.exercise_format import simple_errors
from game_rules import exercise_data, story_feedback
from tests.test_studio import core, exporter, project, ready_project


class LearningSupportTests(unittest.TestCase):
    def test_practice_balance_and_exact_story_links(self):
        p = project()
        self.assertEqual(simple_errors(p), [])
        for stage in p["Stages"]:
            stage.update(Basis="story", StoryScenes=[1])
        self.assertTrue(any("concept-practice" in e for e in simple_errors(p)))
        p = project()
        p["Stages"][3]["StoryScenes"] = [99]
        self.assertTrue(simple_errors(p))
        self.assertTrue(core.validate(p))
        for bad in (["2"], [True], {}, [[]], [2, 2]):
            p["Stages"][3]["StoryScenes"] = bad
            self.assertTrue(simple_errors(p))
        p = project()
        p["Stages"][3]["StoryScenes"] = [2, 4]
        lower = exercise_data(p, True)
        upper = exercise_data(p, False)
        self.assertEqual(
            [x["Text"] for x in lower[3]["StoryReminder"]],
            [p["Scenes"][1]["LowerText"], p["Scenes"][3]["LowerText"]],
        )
        self.assertEqual(lower[3]["StoryReminder"][0]["Audio"][0], "lower_story_02_01")
        self.assertTrue(all(not x["StoryReminder"] for x in upper))
        self.assertFalse(lower[0]["StoryReminder"])

    def test_three_steps_preserve_all_actions_order_and_recordings(self):
        for kind in ("route", "sequence", "focus"):
            p = project()
            s = p["Stages"][0]
            s.update(
                Type=kind,
                Layout={"route": "route", "sequence": "path", "focus": "desk"}[kind],
                Targets=[],
            )
            s["Items"] = [
                {"Text": f"Complete action {n}.", "Order": n, "Target": "", "Correct": False}
                for n in (4, 1, 5, 2, 3)
            ]
            original = copy.deepcopy(p)
            lower = exercise_data(p, True)[0]
            upper = exercise_data(p, False)[0]
            self.assertEqual(len(lower["Items"]), 3)
            self.assertEqual(len(upper["Items"]), 5)
            self.assertEqual(
                " ".join(x["Text"] for x in lower["Items"]),
                " ".join(f"Complete action {n}." for n in range(1, 6)),
            )
            self.assertEqual(
                [name for x in lower["Items"] for name in x["AudioParts"]],
                [
                    "stage_01_item_02",
                    "stage_01_item_04",
                    "stage_01_item_05",
                    "stage_01_item_01",
                    "stage_01_item_03",
                ],
            )
            self.assertEqual(p, original)
            s["Items"] = s["Items"][:4]
            self.assertTrue(any("at most three cards" in e for e in simple_errors(p)))
            p["Levels"] = "Level 1"
            self.assertFalse(any("at most three cards" in e for e in simple_errors(p)))

    def test_story_feedback_prefixes_match_audio_and_learner_data(self):
        p = project()
        q = p["Questions"][0]
        q["CorrectFeedback"] = "Correct! Correct. Pausing helps."
        q["RetryFeedback"] = "Try again. Think about the unclear step."
        self.assertEqual(story_feedback(q, True), "Correct. Pausing helps.")
        self.assertEqual(story_feedback(q, False), "Try again. Think about the unclear step.")
        clips = {c["Name"]: c["Text"] for c in core.clips(p)}
        self.assertEqual(clips["question_01_correct.wav"], story_feedback(q, True))
        self.assertEqual(clips["question_01_retry.wav"], story_feedback(q, False))
        text = exporter.player(p, "story")
        self.assertIn("storyFeedbackDialog", text)
        self.assertIn("showStoryFeedback();", text)
        self.assertIn("Correct. Pausing helps.", text)
        q["RetryFeedback"] = " ".join(["hint"] * 13)
        self.assertTrue(
            any("very short retry hint" in e for e in core.validate(p, {"Mode": "draft"}))
        )

    def test_both_levels_export_reminder_audio_and_separate_exercises(self):
        pid = ready_project()
        root = core.project_dir(pid)
        out = exporter.make_export(pid)
        folder = root / "exports" / out["token"]
        self.assertIn("Level 1/Interactive exercise/index.html", out["files"])
        self.assertTrue(
            (folder / "Interactive exercise/assets/audio/lower_story_04_01.wav").is_file()
        )
        self.assertTrue(
            (folder / "Interactive exercise/assets/audio/exercise_finished.wav").is_file()
        )
        self.assertFalse(
            (folder / "Level 1/Interactive exercise/assets/audio/lower_story_04_01.wav").exists()
        )
        self.assertIn(
            "A reminder from the story",
            (folder / "Interactive exercise/index.html").read_text(encoding="utf-8"),
        )
        self.assertIn(
            '"StoryReminder": []',
            (folder / "Level 1/Interactive exercise/index.html").read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
