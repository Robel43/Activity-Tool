import copy
import json
import subprocess
import sys
import unittest

from companion.exercise_format import simple_errors, without_exercise
from tests.test_studio import core, exporter, fresh_design, project, ready_project


class ExerciseTests(unittest.TestCase):
    def test_new_draft_contract_and_legacy_memory_audio(self):
        p = project()
        self.assertEqual(simple_errors(p), [])
        r = core.prepare_request({"Title": p["Title"], "Scenes": 5, "Levels": p["Levels"]})
        self.assertTrue(r["brief"]["SimpleExercise"])
        self.assertIn("Three or four short tasks", r["chatgpt"])
        q = copy.deepcopy(p)
        s = q["Stages"][0]
        s.update(Type="memory", Layout="windows")
        for i, item in enumerate(s["Items"]):
            item["Target"] = f"Action {i+1}"
        self.assertTrue(simple_errors(q))
        core.parse_activity(json.dumps(q))  # Old projects still load.
        text = next(c["Text"] for c in core.clips(q) if c["Name"] == "stage_01_instruction.wav")
        self.assertIn("Drag an action", text)
        self.assertNotIn("Open two windows", text)
        html = exporter.player(q, "exercise")
        self.assertNotIn("function memoryBoard", html)
        self.assertNotIn("data-memory=", html)

    def test_exercise_only_import_preserves_other_content_and_audio_files(self):
        pid = ready_project()
        before = core.snapshot(pid)
        root = core.project_dir(pid)
        hashes = {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        stages = copy.deepcopy(before["project"]["Stages"])
        stages[0]["Title"] = "A clearer first step"
        result = core.import_exercise(pid, json.dumps({"Stages": stages}), before["revision"])
        self.assertEqual(without_exercise(result["project"]), without_exercise(before["project"]))
        self.assertEqual(before["images"], result["images"])
        self.assertFalse(result["project"]["Reviewed"])
        self.assertEqual(
            hashes, {f.name: core.digest(f.read_bytes()) for f in (root / "audio").glob("*.wav")}
        )
        changed = [c["Name"] for c in result["clips"] if c["Status"] == "Needs updating"]
        self.assertEqual(changed, ["stage_01_title.wav"])
        with self.assertRaises(core.UserError):
            core.import_exercise(pid, json.dumps({"Stages": stages}), before["revision"])
        full = copy.deepcopy(result["project"])
        full["Goal"] = "Different goal"
        with self.assertRaises(core.UserError):
            core.import_exercise(pid, json.dumps(full), result["revision"])

    def test_exercise_handoff_helper_and_stale_result(self):
        pid = core.create_project(project())
        r = core.prepare_exercise(pid)
        folder = core.DATA / "requests" / r["id"]
        self.assertEqual(r["brief"]["Mode"], "exercise")
        self.assertFalse(r["brief"]["RequireVideoScripts"])
        self.assertTrue(
            (folder / ".agents/skills/activity-companion/scripts/exercise_format.py").is_file()
        )
        p = fresh_design(core.read_json(folder / "snapshot.json"), r)
        p["Stages"][0]["DesignNote"] = "One object at a time fits this practical skill."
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
        result = core.load_request(r["id"])
        self.assertEqual(result["id"], pid)
        r = core.prepare_exercise(pid)
        folder = core.DATA / "requests" / r["id"]
        raw = (folder / "results/activity.json").read_bytes()
        core.atomic(
            folder / "results/ready.json",
            {"RequestId": r["id"], "ContentHash": core.digest(raw), "ImageHashes": {}},
        )
        snap = core.snapshot(pid)
        snap["project"]["Scenes"][0]["LowerText"] += " He pauses."
        core.save_project(pid, snap["project"], snap["revision"])
        with self.assertRaises(core.UserError):
            core.load_request(r["id"])

    def test_simulation_audio_and_no_mcq_contract(self):
        from game_rules import distraction_text

        p = project()
        s = p["Stages"][0]
        s.update(
            Type="focus",
            Layout="desk",
            Targets=[],
            DistractionSeconds=8,
            DistractionText="A message can wait until the task is finished.",
        )
        for i, item in enumerate(s["Items"], 1):
            item.update(Order=i, Target="")
        self.assertEqual(core.validate(p), [])
        self.assertIn(
            distraction_text(s),
            next(c["Text"] for c in core.clips(p) if c["Name"] == "stage_01_distraction.wav"),
        )
        s["DistractionSeconds"] = 0
        self.assertTrue(core.validate(p))
        for kind in ("practice", "choice"):
            q = project()
            q["Stages"][0]["Type"] = kind
            self.assertTrue(any("avoid MCQs" in e for e in simple_errors(q)))
        q = project()
        q["Stages"][0]["Items"].append(
            {
                "Text": "A fourth short message",
                "Target": "A fourth useful reply",
                "Order": 0,
                "Correct": False,
            }
        )
        self.assertEqual(simple_errors(q), [])

    def test_small_task_limits_and_theme_validation(self):
        p = project()
        s = p["Stages"][0]
        s["Items"] *= 3
        self.assertTrue(simple_errors(p))
        p = project()
        p["Stages"][0]["Theme"] = "unsupported"
        self.assertTrue(core.validate(p))
        p = project()
        p["Stages"][0]["Type"] = "choice"
        p["Stages"][1]["Type"] = "choice"
        self.assertTrue(any("avoid MCQs" in error for error in simple_errors(p)))


if __name__ == "__main__":
    unittest.main()
