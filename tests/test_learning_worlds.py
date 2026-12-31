import base64
import copy
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import review_engine
import review_proposals
from companion.learning_format import examples, simulation_errors, teaching_errors
from companion.validate_activity import validate
from tests.test_studio import core, exporter, fixture_image, project, ready_project, server


class LearningWorldTests(unittest.TestCase):
    def test_feedback_sounds_are_embedded_only_in_exercise_html(self):
        p = project()
        expected = {
            key: "data:audio/mpeg;base64,"
            + (core.BASE / "templates/audio" / (key + ".b64")).read_text().strip()
            for key in ("correct", "wrong")
        }
        for lower in (True, False):
            exercise = exporter.player(p, "exercise", lower=lower)
            for key, uri in expected.items():
                self.assertIn(uri, exercise)
                self.assertGreater(len(base64.b64decode(uri.split(",", 1)[1])), 10000)
            self.assertIn("playFeedbackAudio", exercise)
        story = exporter.player(p, "story")
        self.assertNotIn("data:audio/mpeg;base64,", story)
        self.assertNotIn("function playFeedbackAudio(correct,narrate", story)
        self.assertFalse(any(c["Name"].endswith(".mp3") for c in core.clips(p)))

    def test_lower_only_audio_excludes_upper_teaching(self):
        p = project()
        p["Levels"] = "Lower Level"
        names = [clip["Name"] for clip in core.clips(p)]
        self.assertIn("concept_LowerLevel_Why.wav", names)
        self.assertFalse(any(name.startswith("concept_Level1_") for name in names))

    def test_full_export_copies_teaching_and_intro_recordings(self):
        pid = ready_project()
        result = exporter.make_export(pid, False)
        folder = core.project_dir(pid) / "exports" / result["token"]
        self.assertTrue((folder / "Lower Level/assets/audio/concept_LowerLevel_Why.wav").is_file())
        self.assertTrue((folder / "Interactive exercise/assets/audio/exercise_intro.wav").is_file())

    def test_legacy_activities_do_not_acquire_new_intro_audio_jobs(self):
        legacy = project()
        legacy.pop("ExerciseIntro", None)
        legacy.pop("ConceptTeaching", None)
        names = [clip["Name"] for clip in core.clips(legacy)]
        self.assertNotIn("exercise_intro.wav", names)
        self.assertFalse(any(name.startswith("concept_") for name in names))

    def test_branch_retry_topology_and_lower_limit(self):
        branch = examples()[0]
        self.assertEqual(simulation_errors(branch), [])
        branch["Items"][0]["Choices"][1]["Next"] = 2
        self.assertTrue(any("retry stays" in e for e in simulation_errors(branch)))
        branch = examples()[0]
        branch["Items"].append(copy.deepcopy(branch["Items"][0]))
        self.assertTrue(any("two or three" in e for e in simulation_errors(branch)))

    def test_reachable_pots_and_named_browser_pages(self):
        branch, browser, pots = examples()
        self.assertEqual(simulation_errors(browser), [])
        self.assertEqual(simulation_errors(pots), [])
        pots["Allocations"][0]["Amount"] = "6"
        self.assertTrue(simulation_errors(pots))
        browser["Targets"] = ["Not one of these pages"]
        self.assertTrue(simulation_errors(browser))

    def test_recorded_question_includes_choices_and_individual_choices_exist(self):
        p = project()
        p["Stages"][0] = examples()[0]
        p["Stages"][1] = examples()[1]
        p["Stages"][2] = examples()[2]
        self.assertEqual(validate(p), [])
        clips = {c["Name"]: c["Text"] for c in core.clips(p)}
        self.assertIn("Would you like my seat?", clips["stage_01_node_01_question.wav"])
        self.assertIn("Keep looking at your phone.", clips["stage_01_node_01_question.wav"])
        self.assertEqual(clips["stage_01_node_01_choice_01.wav"], "Would you like my seat?")
        self.assertTrue(clips["stage_01_node_01_feedback_02.wav"].startswith("Try again."))
        self.assertIn("concept_LowerLevel_Why.wav", clips)
        html = exporter.player(p, "exercise")
        self.assertIn("data:image/jpeg;base64,", html)
        self.assertIn("awardSkill", html)
        self.assertNotIn("__GAME_SCRIPT__", html)

    def test_both_story_versions_teach_why_and_how_with_recorded_audio(self):
        p = project()
        self.assertEqual(teaching_errors(p, True), [])
        del p["ConceptTeaching"]["LowerLevel"]["Why"]
        self.assertTrue(teaching_errors(p, True))
        lower = exporter.player(project(), "story", lower=True)
        upper = exporter.player(project(), "story", lower=False)
        self.assertIn('"ExerciseLevel": "Lower Level"', lower)
        self.assertIn('"ExerciseLevel": "Level 1"', upper)
        self.assertIn("conceptSummary", lower)
        self.assertIn("storyPrefix", upper)


class ReviewApprovalTests(unittest.TestCase):
    def test_cli_cannot_widen_scope_or_rewrite_the_educator_baseline(self):
        pid, record, root = self.proposal()
        request = core.read_json(root / "request.json")
        request["ReviewAreas"] = ["brief", "story", "questions", "exercise", "images"]
        core.atomic(root / "request.json", request)
        proposed = core.read_json(root / "results/activity.json")
        proposed["Title"] = "An unrequested title change"
        core.atomic(root / "snapshot.json", proposed)
        core.atomic(root / "results/activity.json", proposed)
        marker = core.read_json(root / "results/ready.json")
        marker["ContentHash"] = core.digest((root / "results/activity.json").read_bytes())
        core.atomic(root / "results/ready.json", marker)
        with self.assertRaises(core.UserError):
            core.load_request(record["requestId"])
        self.assertNotEqual(core.snapshot(pid)["project"]["Title"], proposed["Title"])

    def test_http_previews_are_read_only_and_approval_requires_current_proposal(self):
        pid, record, root = self.proposal()
        core.load_request(record["requestId"])
        proposal = review_engine.info(pid, record["id"])
        main = core.project_dir(pid) / "activity.json"
        before = main.read_bytes()
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            with urllib.request.urlopen(
                base + f"/project/{pid}/review/{record['id']}/preview/story/index.html?level=upper"
            ) as response:
                preview = response.read().decode()
            self.assertIn('"ExerciseLevel": "Level 1"', preview)
            self.assertEqual(before, main.read_bytes())
            endpoint = base + f"/api/projects/{pid}/reviews/{record['id']}/approve"
            headers = {"Content-Type": "application/json", "X-Requested-With": "ActivityStudio"}
            stale = urllib.request.Request(
                endpoint,
                data=json.dumps(
                    {"revision": record["revision"], "proposalHash": proposal["proposalHash"]}
                ).encode(),
                headers=headers,
            )
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(stale)
            self.assertEqual(error.exception.code, 400)
            error.exception.read()
            self.assertEqual(before, main.read_bytes())
            valid = urllib.request.Request(
                endpoint,
                data=json.dumps(
                    {"revision": proposal["revision"], "proposalHash": proposal["proposalHash"]}
                ).encode(),
                headers=headers,
            )
            with urllib.request.urlopen(valid) as response:
                self.assertEqual(json.load(response)["status"], "Approved")
        finally:
            http.shutdown()
            http.server_close()
            worker.join(2)

    def proposal(self, areas=None, image=False):
        pid = core.create_project(project())
        core.put_image(pid, 0, fixture_image())
        record = review_engine.save(
            pid, {"issues": "Shorten the first instruction.", "areas": areas or ["exercise"]}
        )
        record = review_engine.prepare(pid, record["id"])
        root = core.DATA / "requests" / record["requestId"]
        proposed = core.snapshot(pid)["project"]
        proposed["Stages"][0]["Instruction"] = "Put each card in its group."
        core.atomic(root / "results/activity.json", proposed)
        marker = {
            "RequestId": record["requestId"],
            "ContentHash": core.digest((root / "results/activity.json").read_bytes()),
            "ImageHashes": {},
        }
        core.atomic(root / "results/ready.json", marker)
        return pid, record, root

    def test_cli_is_queued_and_result_waits_for_approval(self):
        pid, record, root = self.proposal()
        self.assertTrue((root / ".runner-queued").exists())
        before = (core.project_dir(pid) / "activity.json").read_bytes()
        core.load_request(record["requestId"])
        record = review_engine.info(pid, record["id"])
        self.assertEqual(record["status"], "Awaiting approval")
        self.assertEqual(before, (core.project_dir(pid) / "activity.json").read_bytes())
        self.assertFalse(core.request_pending(root))
        core.load_request(record["requestId"])
        self.assertEqual(before, (core.project_dir(pid) / "activity.json").read_bytes())
        review_proposals.decide(pid, record["id"], record, True)
        self.assertEqual(
            core.snapshot(pid)["project"]["Stages"][0]["Instruction"], "Put each card in its group."
        )

    def test_rejection_and_tampered_proposals_keep_main(self):
        pid, record, root = self.proposal()
        core.load_request(record["requestId"])
        record = review_engine.info(pid, record["id"])
        before = (core.project_dir(pid) / "activity.json").read_bytes()
        review_proposals.decide(pid, record["id"], record, False)
        self.assertEqual(before, (core.project_dir(pid) / "activity.json").read_bytes())
        with self.assertRaises(core.UserError):
            review_proposals.decide(pid, record["id"], record, True)
        pid, record, root = self.proposal()
        core.load_request(record["requestId"])
        record = review_engine.info(pid, record["id"])
        file = review_engine.folder(pid, record["id"]) / "proposal/activity.json"
        file.write_text("{}")
        with self.assertRaises(core.UserError):
            review_proposals.decide(pid, record["id"], record, True)

    def test_approval_refuses_newer_activity_or_image(self):
        for change_image in (False, True):
            pid, record, root = self.proposal()
            core.load_request(record["requestId"])
            record = review_engine.info(pid, record["id"])
            if change_image:
                core.put_image(pid, 0, fixture_image())
            else:
                current = core.snapshot(pid)
                current["project"]["Goal"] = "A newer learning goal."
                core.save_project(pid, current["project"], current["revision"])
            with self.assertRaises(core.UserError):
                review_proposals.decide(pid, record["id"], record, True)


if __name__ == "__main__":
    unittest.main()
