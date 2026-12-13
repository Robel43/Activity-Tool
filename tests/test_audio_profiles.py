"""Profile and replacement transactions use synthetic narration, never providers."""

import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import audio_profiles as profiles
from tests.test_studio import audio, core, project, wav


class AudioProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.saved_keys = copy.deepcopy(audio.KEYS)
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        self.pid = core.create_project(project())
        self.root = core.project_dir(self.pid)
        audio.KEYS.clear()
        self.reserved = audio.QUEUE_RESERVED
        audio.QUEUE_RESERVED = False

    def tearDown(self):
        job = audio.JOBS.get(self.pid)
        if job and job.get("running"):
            job["_pause"].set()
            job["_thread"].join(5)
        audio.QUEUE_RESERVED = self.reserved
        audio.KEYS[:] = self.saved_keys
        self.patch.stop()
        self.temp.cleanup()

    def run_audio(self, **kwargs):
        audio.start_job(self.pid, api=lambda c, o, k: wav(c["Text"]), **kwargs)
        job = audio.JOBS[self.pid]
        job["_thread"].join(15)
        self.assertEqual(job["state"], "Complete", job["message"])

    def test_gemini_hash_is_unchanged_and_local_hash_is_separate(self):
        opts = dict(model="m", voice="v", style="s")
        self.assertEqual(
            core.fingerprint({"Text": "Hello."}, opts),
            "5A83021B05394B2AB653295640C87F70BA1733F5835E534013CAEA5248DEB300",
        )
        local = dict(core.settings(), engine="kokoro")
        self.assertNotEqual(
            profiles.clip_fingerprint({"Text": "Hello."}, local),
            core.fingerprint({"Text": "Hello."}, opts),
        )

    def test_local_generation_needs_no_google_key_and_switch_is_complete(self):
        core.save_settings({"engine": "kokoro", "delay": 300})
        self.run_audio()
        old = profiles.directory(self.root)
        old_bytes = {f.name: f.read_bytes() for f in old.glob("*.wav")}
        core.save_settings({"kokoroSpeed": 1.0})
        with self.assertRaises(core.UserError):
            self.run_audio()
        self.run_audio(replace_profile=True)
        self.assertNotEqual(profiles.directory(self.root), old)
        self.assertTrue(list((self.root / "audio/.history").glob("set-*")))
        self.assertTrue(all(c["Status"] == "Ready" for c in core.snapshot(self.pid)["clips"]))

    def test_queue_runs_local_audio_without_keys(self):
        from audio_queue import AudioQueue

        core.save_settings({"engine": "kokoro"})
        queue = AudioQueue(core.DATA / "queue-local.json", api=lambda c, o, k: wav(c["Text"]))
        try:
            queue.add([self.pid])
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and queue.public()["entries"][0]["state"] not in (
                "Complete",
                "Needs attention",
            ):
                time.sleep(0.05)
            self.assertEqual(queue.public()["entries"][0]["state"], "Complete", queue.public())
        finally:
            queue.close()

    def test_unknown_legacy_recordings_are_not_assumed_gemini(self):
        core.atomic(self.root / "audio/old.wav", wav(), True)
        state = profiles.status(self.root, project(), core.settings())
        self.assertTrue(state["unknown"])
        with self.assertRaises(core.UserError):
            profiles.prepare(self.root, project(), core.settings())

    def test_crash_before_pointer_commit_keeps_old_set_and_can_resume(self):
        core.save_settings({"engine": "kokoro"})
        self.run_audio()
        before = profiles.directory(self.root)
        original = core.atomic
        core.save_settings({"kokoroSpeed": 1.0})

        def fail_commit(path, value, binary=False):
            if (
                Path(path).name == "meta.json"
                and "activeAudio" in value
                and "pendingAudio" not in value
            ):
                raise OSError("simulated power failure")
            return original(path, value, binary)

        with patch.object(core, "atomic", side_effect=fail_commit):
            audio.start_job(self.pid, replace_profile=True, api=lambda c, o, k: wav(c["Text"]))
            audio.JOBS[self.pid]["_thread"].join(15)
        self.assertEqual(profiles.directory(self.root), before)
        self.assertTrue(before.exists())
        self.run_audio()  # Resume the prepared replacement, including post-rename crash.
        self.assertNotEqual(profiles.directory(self.root), before)


if __name__ == "__main__":
    unittest.main()
