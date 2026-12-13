"""Optional chaining uses fake queue/companions and never grants approvals."""

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import automation_exports
import pipeline
from tests.test_studio import core, fixture_image, project, ready_project


class FakeQueue:
    def __init__(self):
        self.entries = []
        self.calls = 0

    def public(self):
        return {"entries": copy.deepcopy(self.entries)}

    def add(self, pids, pipeline_version=None):
        self.calls += 1
        self.entries.append(
            {
                "id": str(self.calls),
                "pid": pids[0],
                "state": "Waiting",
                "pipelineVersion": pipeline_version,
            }
        )
        return self.public()


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        self.pid = core.create_project(project())
        self.root = core.project_dir(self.pid)
        self.queue = FakeQueue()
        pipeline._SEEN.clear()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def approve_images(self):
        for i in range(5):
            core.put_image(self.pid, i, fixture_image())
        snap = core.snapshot(self.pid)
        for scene in snap["project"]["Scenes"]:
            scene["ImageApproved"] = True
        core.save_project(self.pid, snap["project"], snap["revision"])

    def test_defaults_are_off_and_image_request_recovers_after_ledger_crash(self):
        before = (self.root / "meta.json").read_bytes()
        pipeline.tick(self.queue)
        self.assertEqual(before, (self.root / "meta.json").read_bytes())
        core.save_settings({"autoPrepareImages": True})
        original = pipeline.record

        def crash(root, step, version, state, *args):
            if state == "Prepared":
                raise RuntimeError("simulated crash after request creation")
            return original(root, step, version, state, *args)

        with patch.object(pipeline, "record", side_effect=crash):
            with self.assertRaises(RuntimeError):
                pipeline.process(self.pid, self.queue)
        self.assertEqual(len(list((core.DATA / "requests").iterdir())), 1)
        pipeline.process(self.pid, self.queue)
        pipeline.process(self.pid, self.queue)
        self.assertEqual(len(list((core.DATA / "requests").iterdir())), 1)
        self.assertFalse(list((core.DATA / "requests").rglob(".runner-queued")))
        self.assertFalse(core.snapshot(self.pid)["project"]["Reviewed"])
        self.assertFalse(any(i["approved"] for i in core.snapshot(self.pid)["images"]))
        snap = core.snapshot(self.pid)
        snap["project"]["Scenes"][0]["ImagePrompt"] += " Bright daylight."
        core.save_project(self.pid, snap["project"], snap["revision"])
        pipeline.process(self.pid, self.queue)
        self.assertEqual(len(list((core.DATA / "requests").iterdir())), 2)

    def test_audio_waits_for_approval_and_requeues_only_for_relevant_version(self):
        core.save_settings({"autoQueueAudio": True})
        pipeline.process(self.pid, self.queue)
        self.assertEqual(self.queue.calls, 0)
        self.approve_images()
        pipeline.process(self.pid, self.queue)
        pipeline.process(self.pid, self.queue)
        pipeline._SEEN.clear()  # A restart cannot duplicate the same queued version.
        pipeline.process(self.pid, self.queue)
        self.assertEqual(self.queue.calls, 1)
        snap = core.snapshot(self.pid)
        snap["project"]["Stages"][0]["Instruction"] = "Match each message with a helpful reply."
        core.save_project(self.pid, snap["project"], snap["revision"])
        pipeline.process(self.pid, self.queue)
        self.assertEqual(self.queue.calls, 1)  # Waiting for the older queue entry.
        self.queue.entries[0]["state"] = "Complete"
        pipeline.process(self.pid, self.queue)
        self.assertEqual(self.queue.calls, 2)

    def test_voice_switch_and_review_gate_are_never_automatic(self):
        import audio_profiles

        self.approve_images()
        audio_profiles.prepare(
            self.root, core.read_json(self.root / "activity.json"), core.settings()
        )
        core.save_settings({"engine": "kokoro", "autoQueueAudio": True, "autoDraftExport": True})
        export = unittest.mock.Mock()
        pipeline.process(self.pid, self.queue, make_export=export)
        self.assertEqual(self.queue.calls, 0)
        export.assert_not_called()
        self.assertFalse(core.snapshot(self.pid)["project"]["Reviewed"])
        self.assertIsNone(core.read_json(self.root / "meta.json").get("pendingAudio"))

    def test_export_requires_ready_checks_and_is_idempotent(self):
        core.save_settings({"autoDraftExport": True})
        export = unittest.mock.Mock(return_value={"draft": True, "url": "/synthetic-draft.zip"})
        pipeline.process(self.pid, self.queue, make_export=export)
        export.assert_not_called()
        self.pid = ready_project()
        self.root = core.project_dir(self.pid)
        pipeline.process(self.pid, self.queue, make_export=export)
        pipeline.process(self.pid, self.queue, make_export=export)
        self.assertEqual(export.call_count, 1)
        self.assertTrue(core.snapshot(self.pid)["project"]["Reviewed"])
        self.assertTrue(all(i["approved"] for i in core.snapshot(self.pid)["images"]))
        self.assertEqual(pipeline.status(self.root)["steps"][2]["state"], "Draft exported")

    def test_real_draft_receipt_recovers_after_archive_before_receipt_commit(self):
        import exporter

        self.pid = ready_project()
        self.root = core.project_dir(self.pid)
        version = "a" * 64
        original = core.atomic

        def crash_receipt(path, value, binary=False):
            if (
                Path(path).parent.name == ".automatic"
                and isinstance(value, dict)
                and value.get("result")
            ):
                raise OSError("simulated crash after archive")
            return original(path, value, binary)

        with patch.object(exporter, "make_export", wraps=exporter.make_export) as render:
            with patch.object(core, "atomic", side_effect=crash_receipt):
                with self.assertRaises(OSError):
                    automation_exports.generate(self.pid, version)
            result = automation_exports.generate(self.pid, version)
            self.assertEqual(render.call_count, 1)
        self.assertTrue(result["draft"])
        self.assertEqual(len(list((self.root / "exports").glob("*.zip"))), 1)


if __name__ == "__main__":
    unittest.main()
