import json
import threading
import time
import unittest
import uuid
from pathlib import Path

from audio_queue import AudioQueue
from tests.test_studio import TEMP, audio, core, wav


def batch(title, count=1):
    return core.create_project(
        {
            "Kind": "audio",
            "Title": title,
            "Clips": [
                {"Name": f"clip_{i}.wav", "Text": f"{title} phrase {i}."} for i in range(count)
            ],
        }
    )


class QueueTests(unittest.TestCase):
    def setUp(self):
        core.save_settings({"delay": 0})
        audio.set_keys("queue-test-key")
        self.queues = []
        self.gates = []

    def queue(self, api=None, path=None):
        q = AudioQueue(
            path or Path(TEMP.name) / ("queue-" + uuid.uuid4().hex + ".json"),
            api or (lambda c, o, k: wav(c["Text"])),
        )
        self.queues.append(q)
        return q

    def wait(self, test, q):
        deadline = time.time() + 6
        while time.time() < deadline:
            if test():
                return
            time.sleep(0.02)
        self.fail("Queue did not reach expected state: " + json.dumps(q.public()))

    def tearDown(self):
        for gate in self.gates:
            gate.set()
        for q in self.queues:
            q.close()
        for j in list(audio.JOBS.values()):
            if j.get("running"):
                j["_pause"].set()
                j["_thread"].join(3)
        audio.QUEUE_RESERVED = False

    def test_sequential_deduplicated_and_latest_waiting_script(self):
        a, b = batch("First", 2), batch("Second")
        gate = threading.Event()
        entered = threading.Event()
        self.gates.append(gate)
        calls = []
        inflight = 0
        maximum = 0
        guard = threading.Lock()

        def fake(c, o, k):
            nonlocal inflight, maximum
            with guard:
                inflight += 1
                maximum = max(maximum, inflight)
                calls.append(c["Text"])
            if len(calls) == 1:
                entered.set()
                gate.wait(3)
            with guard:
                inflight -= 1
            return wav(c["Text"])

        q = self.queue(fake)
        q.add([a, b])
        self.assertTrue(entered.wait(2))
        self.assertEqual(q.add([a, b])["added"], 0)
        p = core.read_json(core.project_dir(b) / "activity.json")
        p["Clips"][0]["Text"] = "Updated second Activity."
        core.atomic(core.project_dir(b) / "activity.json", p)
        gate.set()
        self.wait(lambda: all(e["state"] == "Complete" for e in q.public()["entries"]), q)
        self.assertEqual(calls, ["First phrase 0.", "First phrase 1.", "Updated second Activity."])
        self.assertEqual(maximum, 1)
        q.add([a])
        self.wait(
            lambda: len(q.public()["entries"]) == 3
            and q.public()["entries"][-1]["state"] == "Complete",
            q,
        )
        self.assertEqual(len(calls), 3)  # Ready clips are skipped on a later queued run.

    def test_pause_reorder_remove_and_resume_without_regenerating(self):
        a, b, c = batch("Alpha", 2), batch("Beta"), batch("Gamma")
        gate = threading.Event()
        entered = threading.Event()
        self.gates.append(gate)
        calls = []

        def fake(clip, o, k):
            calls.append(clip["Text"])
            if len(calls) == 1:
                entered.set()
                gate.wait(3)
            return wav(clip["Text"])

        q = self.queue(fake)
        q.pause()
        q.add([a, b, c])
        rows = q.public()["entries"]
        q.move(rows[2]["id"], "up")
        q.remove(rows[1]["id"])
        self.assertEqual([e["pid"] for e in q.public()["entries"]], [a, c])
        q.resume()
        self.assertTrue(entered.wait(2))
        q.pause()
        with self.assertRaises(core.UserError):
            q.resume()
        gate.set()
        self.wait(lambda: q.public()["active"] is None, q)
        self.assertEqual(calls, ["Alpha phrase 0."])
        self.assertTrue(q.public()["paused"])
        q.resume()
        self.wait(lambda: all(e["state"] == "Complete" for e in q.public()["entries"]), q)
        self.assertEqual(calls, ["Alpha phrase 0.", "Alpha phrase 1.", "Gamma phrase 0."])

    def test_restart_keeps_queue_paused_without_keys_or_spoken_text(self):
        a = batch("Restart")
        q = self.queue()
        q.pause()
        q.add([a])
        q.close()
        saved = json.loads(q.path.read_text())
        saved["entries"][0]["state"] = "Running"
        core.atomic(q.path, saved)
        text = q.path.read_text()
        self.assertNotIn("queue-test-key", text)
        self.assertNotIn("phrase 0", text)
        audio.set_keys("")
        restored = self.queue(path=q.path)
        self.assertTrue(restored.public()["paused"])
        self.assertEqual(restored.public()["entries"][0]["state"], "Paused")
        with self.assertRaises(core.UserError):
            restored.resume()
        audio.set_keys("queue-test-key")
        restored.resume()
        self.wait(lambda: restored.public()["entries"][0]["state"] == "Complete", restored)

    def test_error_pauses_remaining_batches_and_can_retry(self):
        a, b = batch("Limited"), batch("Next")
        calls = []

        def limited(c, o, k):
            calls.append(c["Text"])
            raise audio.ApiError(429, json.dumps({"error": {"message": "daily quota exhausted"}}))

        q = self.queue(limited)
        q.add([a, b])
        self.wait(lambda: q.public()["paused"], q)
        self.assertEqual(
            [e["state"] for e in q.public()["entries"]], ["Needs attention", "Waiting"]
        )
        self.assertEqual(calls, ["Limited phrase 0."])
        audio.set_keys("replacement-test-key")
        q.api = lambda c, o, k: wav(c["Text"])
        q.resume()
        self.wait(lambda: all(e["state"] == "Complete" for e in q.public()["entries"]), q)

    def test_active_script_edit_does_not_save_stale_audio(self):
        a, b = batch("Editable"), batch("Untouched")
        entered = threading.Event()
        gate = threading.Event()
        self.gates.append(gate)

        def fake(c, o, k):
            entered.set()
            gate.wait(3)
            return wav(c["Text"])

        q = self.queue(fake)
        q.add([a, b])
        self.assertTrue(entered.wait(2))
        p = core.read_json(core.project_dir(a) / "activity.json")
        p["Clips"][0]["Text"] = "Corrected wording."
        core.atomic(core.project_dir(a) / "activity.json", p)
        gate.set()
        self.wait(lambda: q.public()["paused"], q)
        self.assertFalse((core.project_dir(a) / "audio/clip_0.wav").exists())
        self.assertEqual(q.public()["entries"][1]["state"], "Waiting")
        q.api = lambda c, o, k: wav(c["Text"])
        q.resume()
        self.wait(lambda: all(e["state"] == "Complete" for e in q.public()["entries"]), q)

    def test_shared_request_spacing_and_manual_job_reservation(self):
        core.save_settings({"delay": 0.4})
        a, b, c = batch("Paced first"), batch("Paced next"), batch("Separate test")
        times = []
        entered = threading.Event()
        gate = threading.Event()
        self.gates.append(gate)

        def fake(clip, o, k):
            times.append(time.time())
            if len(times) == 1:
                entered.set()
                gate.wait(3)
            return wav(clip["Text"])

        q = self.queue(fake)
        q.add([a, b])
        self.assertTrue(entered.wait(2))
        with self.assertRaises(core.UserError):
            audio.start_job(c, api=fake)
        gate.set()
        self.wait(lambda: all(e["state"] == "Complete" for e in q.public()["entries"]), q)
        self.assertGreaterEqual(times[1] - times[0], 0.35)

    def test_invalid_bulk_add_is_atomic_and_damaged_queue_is_recovered(self):
        a = batch("Kept Activity")
        q = self.queue()
        q.pause()
        with self.assertRaises(core.UserError):
            q.add([a, "not-a-project"])
        self.assertEqual(q.public()["entries"], [])
        q.close()
        q.path.write_bytes(b"{damaged queue")
        repaired = self.queue(path=q.path)
        self.assertTrue(repaired.public()["paused"])
        self.assertEqual(repaired.public()["entries"], [])
        copies = list(q.path.parent.glob(q.path.stem + ".recovery-*.json"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_bytes(), b"{damaged queue")
        self.assertTrue((core.project_dir(a) / "activity.json").exists())

    def test_preferences_changed_during_request_pause_without_stale_write(self):
        pid = batch("Voice changed")
        entered = threading.Event()
        gate = threading.Event()
        self.gates.append(gate)

        def fake(c, o, k):
            entered.set()
            gate.wait(3)
            return wav(c["Text"])

        q = self.queue(fake)
        q.add([pid])
        self.assertTrue(entered.wait(2))
        original = core.settings()["voice"]
        try:
            core.save_settings({"voice": "Puck" if original != "Puck" else "Kore"})
            gate.set()
            self.wait(lambda: q.public()["paused"], q)
            self.assertFalse((core.project_dir(pid) / "audio/clip_0.wav").exists())
            self.assertIn("preferences changed", q.public()["entries"][0]["message"])
        finally:
            core.save_settings({"voice": original})

    def test_existing_test_job_finishes_before_queue_starts(self):
        a, b = batch("Manual clip"), batch("Queued clip")
        entered = threading.Event()
        gate = threading.Event()
        self.gates.append(gate)
        calls = []

        def fake(c, o, k):
            calls.append(c["Text"])
            if c["Text"].startswith("Manual"):
                entered.set()
                gate.wait(3)
            return wav(c["Text"])

        audio.start_job(a, api=fake)
        self.assertTrue(entered.wait(2))
        q = self.queue(fake)
        q.add([b])
        time.sleep(0.2)
        self.assertEqual(calls, ["Manual clip phrase 0."])
        self.assertIsNone(q.public()["active"])
        gate.set()
        self.wait(lambda: q.public()["entries"][0]["state"] == "Complete", q)
        self.assertEqual(calls, ["Manual clip phrase 0.", "Queued clip phrase 0."])


if __name__ == "__main__":
    unittest.main()
