import copy
import json
import re
import unittest

from tests.test_studio import core, project


class PronounTests(unittest.TestCase):
    def plan(self, gender):
        return {
            "Name": "Emi" if gender == "female" else "Luca",
            "Gender": gender,
            "Pronouns": "she/her" if gender == "female" else "he/him",
            "Background": "East Asian",
            "Appearance": (
                "A fictional adult woman." if gender == "female" else "A fictional adult man."
            ),
        }

    def test_examples_use_explicit_gender_and_matching_pronouns(self):
        for gender in ("male", "female"):
            plan = self.plan(gender)
            p = core.request_example({"CharacterPlan": plan})
            self.assertIn(
                "adult woman" if gender == "female" else "adult man", p["CharacterDescription"]
            )
            self.assertIn(
                "She is making a bowl." if gender == "female" else "He is making a bowl.",
                p["Scenes"][0]["LowerText"],
            )
            self.assertIn(
                "shows her slowly" if gender == "female" else "shows him slowly",
                p["Scenes"][3]["LowerText"],
            )
            texts = " ".join(
                s["Text"] + " " + s["LowerText"] + " " + s["ImagePrompt"] + " " + s["Alt"]
                for s in p["Scenes"]
            )
            self.assertFalse(
                re.search(
                    r"\b(he|him|his)\b" if gender == "female" else r"\b(she|her|hers)\b",
                    texts,
                    re.I,
                )
            )
            request = {
                "Mode": "draft",
                "Title": p["Title"],
                "Category": p["Category"],
                "Scenes": 5,
                "Levels": "Both",
                "CharacterPlan": plan,
            }
            self.assertEqual(core.validate(p, request), [])
            wrong = copy.deepcopy(p)
            wrong["CharacterDescription"] = (
                wrong["CharacterDescription"].replace("adult woman", "adult man")
                if gender == "female"
                else wrong["CharacterDescription"].replace("adult man", "adult woman")
            )
            self.assertTrue(
                any("planned adult man/woman" in e for e in core.validate(wrong, request))
            )
            wrong = copy.deepcopy(p)
            wrong["CharacterDescription"] += " The character uses they/them pronouns."
            self.assertTrue(any("he/him or she/her" in e for e in core.validate(wrong, request)))

    def test_new_reservations_and_all_edit_modes_carry_policy(self):
        requests = [
            core.prepare_request({"Title": "Pronoun test", "Scenes": 5, "Levels": "Both"})
            for _ in range(4)
        ]
        plans = [r["brief"]["CharacterPlan"] for r in requests]
        self.assertEqual({p["Gender"] for p in plans}, {"male", "female"})
        self.assertTrue(all(a["Gender"] != b["Gender"] for a, b in zip(plans, plans[1:])))
        for r in requests:
            plan = r["brief"]["CharacterPlan"]
            self.assertEqual(plan["Pronouns"], "he/him" if plan["Gender"] == "male" else "she/her")
            self.assertIn("CHARACTER PRONOUNS", r["chatgpt"])
            self.assertIn("singular they", r["brief"]["PronounPolicy"])
        pid = core.create_project(project())
        name = core.snapshot(pid)["project"]["Character"]
        for request in (
            core.prepare_video(pid),
            core.prepare_exercise(pid),
            core.prepare_images(pid, [1]),
            core.prepare_edit(pid),
        ):
            self.assertNotIn("CharacterPlan", request["brief"])
            self.assertIn("he/him/his", request["brief"]["PronounPolicy"])
        self.assertEqual(core.snapshot(pid)["project"]["Character"], name)


if __name__ == "__main__":
    unittest.main()
