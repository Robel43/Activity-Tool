import copy
import unittest

import exercise_design
from companion.exercise_format import simple_errors, variation_errors
from tests.test_studio import core, project


class GameVarietyTests(unittest.TestCase):
    def stage(self, kind):
        examples = core.read_json(core.BASE / "companion/simulation-examples.json")
        return copy.deepcopy(examples[kind])

    def test_device_controls_have_safe_unique_targets(self):
        p = project()
        p["Stages"][0] = self.stage("device")
        self.assertEqual(core.validate(p), [])
        self.assertEqual(simple_errors(p), [])
        p["Stages"][0]["Items"][1]["Target"] = "wifi:off"
        self.assertTrue(core.validate(p))
        p["Stages"][0] = self.stage("device")
        p["Stages"][0]["Items"][0]["Target"] = "browser:open"
        self.assertTrue(core.validate(p))

    def test_packing_counts_and_planner_destinations_are_validated(self):
        for kind in ("pack", "schedule"):
            p = project()
            p["Stages"][0] = self.stage(kind)
            self.assertEqual(core.validate(p), [])
            p["Stages"][0]["Items"][0]["Target"] = "11" if kind == "pack" else "Not a time slot"
            self.assertTrue(core.validate(p))

    def test_old_complete_combinations_are_rejected_even_when_reordered(self):
        p = project()
        plan = {"RecentDesigns": [copy.deepcopy(p["Stages"])]}
        self.assertTrue(variation_errors(p, plan))
        p["Stages"].reverse()
        self.assertTrue(variation_errors(p, plan))
        from game_rules import LAYOUTS

        stage = next(x for x in p["Stages"] if len(LAYOUTS[x["Type"]]) > 1)
        stage["Layout"] = next(x for x in LAYOUTS[stage["Type"]] if x != stage["Layout"])
        self.assertFalse(variation_errors(p, plan))

    def test_draft_plan_and_examples_use_recent_design_context(self):
        p = project()
        core.create_project(p)
        r = core.prepare_request(
            {"Title": p["Title"], "Category": "Technology Skills", "Scenes": 5, "Levels": "Both"}
        )
        plan = r["brief"]["ExercisePlan"]
        self.assertTrue(plan["RecentDesigns"])
        self.assertEqual(len(plan["Suggestions"]), 6)
        example = core.request_example(r["brief"])
        self.assertFalse(variation_errors(example, plan))
        self.assertIn("device", r["chatgpt"])
        self.assertIn("MORE PRACTICAL GAME ENVIRONMENTS", r["chatgpt"])


if __name__ == "__main__":
    unittest.main()
