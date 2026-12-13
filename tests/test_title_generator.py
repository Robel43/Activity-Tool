"""Offline AI title/CLI workflow tests; no account, API or real runner."""

import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import uuid
from pathlib import Path
from unittest.mock import patch

import title_generator as titles
from tests.test_studio import core, project, server
from tools.codex_runner import Runner
from tools.validate_titles import finish, validate


def fake_titles():
    return {
        "Titles": [
            {
                "Category": c,
                "Title": "Practising " + uuid.uuid4().hex,
                "Goal": "Practise a clear everyday skill.",
            }
            for c in core.CATEGORIES
            for _ in range(3)
        ]
    }


class TitleGeneratorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = patch.object(core, "DATA", Path(self.temp.name))
        self.data.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()

    def tearDown(self):
        self.data.stop()
        self.temp.cleanup()

    def complete(self, plan, data=None):
        root = core.DATA / "requests" / plan["generationRequestId"]
        core.atomic(root / "results/titles.json", data or fake_titles())
        finish(root)
        core.load_request(root.name)
        return titles.detail(plan["id"])

    def draft_requests(self):
        return [
            p
            for p in (core.DATA / "requests").glob("*/request.json")
            if core.read_json(p).get("Mode") == "draft"
        ]

    def test_ai_job_is_queued_no_canned_titles_and_import_is_automatic(self):
        p = project()
        p["Title"] = "Preparing a simple breakfast"
        core.create_project(p)
        plan = titles.generate()
        self.assertEqual(plan["items"], [])
        self.assertEqual(plan["generation"]["state"], "Queued")
        root = core.DATA / "requests" / plan["generationRequestId"]
        self.assertIn(p["Title"], core.read_json(root / "request.json")["ExcludedTitles"])
        self.assertEqual(len(self.complete(plan)["items"]), 21)
        self.assertFalse(core.request_pending(root))
        self.assertEqual(len(core.list_projects()), 1)
        self.assertFalse(hasattr(titles, "TOPICS"))

    def test_fresh_requests_include_all_previous_suggestions_and_goals(self):
        first = self.complete(titles.generate())
        second = titles.generate()
        brief = core.read_json(
            core.DATA / "requests" / second["generationRequestId"] / "request.json"
        )
        self.assertEqual(set(brief["ExcludedTitles"]), {i["title"] for i in first["items"]})
        context = core.read_json(
            core.DATA / "requests" / second["generationRequestId"] / "existing-activities.json"
        )
        self.assertTrue(all(p["Goal"] for p in context))
        self.assertEqual(len(self.complete(second)["items"]), 21)

    def test_invalid_categories_duplicates_and_near_duplicates_are_rejected(self):
        plan = titles.generate()
        root = core.DATA / "requests" / plan["generationRequestId"]
        brief = core.read_json(root / "request.json")
        data = fake_titles()
        data["Titles"][1]["Title"] = data["Titles"][0]["Title"]
        self.assertTrue(validate(data, brief))
        core.atomic(root / "results/titles.json", data)
        with self.assertRaises(ValueError):
            finish(root)
        self.assertFalse((root / "results/ready.json").exists())
        data = fake_titles()
        data["Titles"][0]["Title"] = "Preparing for a work meeting"
        brief["ExcludedTitles"] = ["Preparing for a work meeting!"]
        self.assertTrue(validate(data, brief))
        data["Titles"][0]["Category"] = "Other"
        self.assertTrue(validate(data, brief))

    def test_library_collision_while_ai_runs_and_result_hash_tampering(self):
        plan = titles.generate()
        root = core.DATA / "requests" / plan["generationRequestId"]
        data = fake_titles()
        core.atomic(root / "results/titles.json", data)
        finish(root)
        p = project()
        p["Title"] = data["Titles"][0]["Title"]
        core.create_project(p)
        with self.assertRaises(core.UserError):
            core.load_request(root.name)
        self.assertEqual(titles.read(plan["id"])["items"], [])
        core.atomic(root / "results/titles.json", fake_titles())
        with self.assertRaisesRegex(core.UserError, "still being written"):
            core.load_request(root.name)

    def test_selected_only_and_repeated_clicks_use_same_requests_and_ai_goals(self):
        plan = self.complete(titles.generate())
        ids = [i["id"] for i in plan["items"][:2]]
        with patch.object(
            titles.runner_status, "enqueue", wraps=titles.runner_status.enqueue
        ) as enqueue:
            result = titles.create_selected(plan["id"], ids, "Lower Level", 5)
            again = titles.create_selected(plan["id"], ids)
        self.assertEqual(enqueue.call_count, 2)
        self.assertEqual(result, again)
        self.assertEqual(len(self.draft_requests()), 2)
        for p in self.draft_requests():
            brief = core.read_json(p)
            self.assertEqual(brief["Goal"], "Practise a clear everyday skill.")
            self.assertEqual(brief["Scenes"], 5)
        self.assertEqual(sum(i["state"] == "Queued" for i in result["items"]), 2)
        self.assertFalse(core.list_projects())

    def test_validation_prevents_unknown_selection_and_partial_writes(self):
        plan = self.complete(titles.generate())
        iid = plan["items"][0]["id"]
        for ids in ([], [iid, iid], [iid, "unknown"], [{}]):
            with self.assertRaises(core.UserError):
                titles.create_selected(plan["id"], ids)
        self.assertFalse(self.draft_requests())

    def test_title_runner_uses_cli_and_portable_title_validator(self):
        plan = titles.generate()
        folder = core.DATA / "requests" / plan["generationRequestId"]
        script = core.DATA / "fake_cli.py"
        script.write_text(
            """import json,pathlib,sys
if sys.argv[1:3]==['login','status']:print('Logged in using ChatGPT');sys.exit(0)
p=pathlib.Path(sys.argv[sys.argv.index('-C')+1])
(p/'results/titles.json').write_text((p/'synthetic.json').read_text())
""",
            encoding="utf-8",
        )
        core.atomic(folder / "synthetic.json", fake_titles())
        runner = Runner(core.DATA, command=[sys.executable, str(script)])
        self.assertIn("title suggestions only", runner.prompt(folder))
        self.assertTrue(runner.step())
        self.assertEqual(core.read_json(folder / ".runner-result")["state"], "Finished")
        self.assertEqual(len(titles.detail(plan["id"])["items"]), 21)

    def test_http_ai_generation_and_direct_cli_activity_creation(self):
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def post(path, body):
            req = urllib.request.Request(
                "http://127.0.0.1:" + str(http.server_port) + path,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json", "X-Requested-With": "ActivityStudio"},
            )
            with urllib.request.urlopen(req, timeout=20) as response:
                return json.load(response)

        try:
            plan = post("/api/title-plans", {})
            self.assertEqual(plan["generation"]["state"], "Queued")
            result = post(
                "/api/requests", {"Title": "Preparing for a community class", "run": True}
            )
            self.assertEqual(result["runner"]["state"], "Queued")
            self.assertEqual(
                core.read_json(core.DATA / "requests" / result["id"] / "request.json")["Mode"],
                "draft",
            )
        finally:
            http.shutdown()
            http.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
