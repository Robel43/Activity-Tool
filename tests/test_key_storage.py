import copy
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from tests.test_studio import audio, core, project, server, wav

A = "fake-audio-key-alpha-A001"
B = "fake-audio-key-beta-B002"
C = "fake-audio-key-gamma-C003"


class KeyStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = copy.deepcopy(audio.KEYS)
        self.old_error = audio.KEY_STORAGE_ERROR
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        audio.KEYS.clear()
        audio.KEY_STORAGE_ERROR = ""

    def tearDown(self):
        for job in list(audio.JOBS.values()):
            if job.get("running"):
                job["_pause"].set()
                job["_thread"].join(3)
        audio.KEYS[:] = self.old
        audio.KEY_STORAGE_ERROR = self.old_error
        self.patch.stop()
        self.temp.cleanup()

    def test_save_and_load_deduplicated_list_without_exposing_secrets(self):
        public = audio.set_keys(A + "\n" + B + "\n" + A)
        self.assertEqual(len(public), 2)
        self.assertNotIn(A, json.dumps(public))
        self.assertEqual(public[0]["suffix"], "A001")
        file = audio.key_file()
        self.assertEqual(core.read_json(file)["Keys"], [A, B])
        if os.name != "nt":
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(file.parent.stat().st_mode & 0o777, 0o700)
        audio.KEYS.clear()
        audio.load_saved_keys()
        self.assertEqual([x["secret"] for x in audio.KEYS], [A, B])
        self.assertTrue(audio.key_storage_info()["saved"])
        self.assertEqual(list(file.parent.glob("*.tmp")), [])

    def test_order_removal_replacement_and_empty_list_survive_reload(self):
        audio.set_keys("\n".join((A, B, C)))
        audio.change_key(1, "up")
        audio.change_key(0, "remove")
        audio.KEYS.clear()
        audio.load_saved_keys()
        self.assertEqual([x["secret"] for x in audio.KEYS], [A, C])
        audio.set_keys(B)
        audio.KEYS.clear()
        audio.load_saved_keys()
        self.assertEqual([x["secret"] for x in audio.KEYS], [B])
        audio.set_keys("")
        audio.load_saved_keys()
        self.assertEqual(audio.key_info(), [])
        self.assertEqual(core.read_json(audio.key_file())["Keys"], [])

    def test_failed_disk_write_preserves_saved_and_loaded_keys(self):
        audio.set_keys(A)
        before = audio.key_file().read_bytes()
        with patch.object(audio.os, "replace", side_effect=OSError("fake write failure")):
            with self.assertRaises(core.UserError):
                audio.set_keys(B)
            with self.assertRaises(core.UserError):
                audio.change_key(0, "remove")
        self.assertEqual(audio.key_file().read_bytes(), before)
        self.assertEqual([x["secret"] for x in audio.KEYS], [A])
        self.assertEqual(list(audio.key_file().parent.glob("*.tmp")), [])

    def test_corrupt_storage_is_kept_and_can_be_replaced(self):
        audio.set_keys(A)
        raw = b'{"broken": "fake-unreadable-key"'
        audio.key_file().write_bytes(raw)
        self.assertEqual(audio.load_saved_keys(), [])
        self.assertEqual(audio.key_file().read_bytes(), raw)
        self.assertTrue(audio.key_storage_info()["error"])
        self.assertNotIn("fake-unreadable-key", json.dumps(audio.key_storage_info()))
        audio.set_keys(B)
        self.assertEqual(audio.key_storage_info()["error"], "")
        audio.load_saved_keys()
        self.assertEqual(audio.key_info()[0]["suffix"], "B002")

    def test_fresh_server_process_restores_saved_order(self):
        audio.set_keys(A + "\n" + B)
        audio.change_key(1, "up")
        env = {**os.environ, "ACTIVITY_DATA": str(core.DATA)}
        script = 'import server,audio_engine,json; print(json.dumps({"keys":audio_engine.key_info(),"storage":audio_engine.key_storage_info(),"paused":server.QUEUE.public()["paused"]}))'
        run = subprocess.run(
            [sys.executable, "-c", script], cwd=core.BASE, env=env, capture_output=True, text=True
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn(A, run.stdout)
        self.assertNotIn(B, run.stdout)
        result = json.loads(run.stdout)
        self.assertEqual([x["suffix"] for x in result["keys"]], ["B002", "A001"])
        self.assertTrue(result["storage"]["saved"])

    def test_restored_key_is_available_to_audio_without_reentering(self):
        audio.set_keys(A)
        audio.KEYS.clear()
        audio.load_saved_keys()
        core.save_settings({"delay": 0})
        pid = core.create_project(
            {
                "Kind": "audio",
                "Title": "Saved-key test",
                "Clips": [{"Name": "one.wav", "Text": "A test phrase."}],
            }
        )
        calls = []

        def fake(clip, opts, key):
            calls.append(key)
            return wav(clip["Text"])

        audio.start_job(pid, api=fake)
        audio.JOBS[pid]["_thread"].join(5)
        self.assertEqual(audio.public_job(pid)["state"], "Complete")
        self.assertEqual(calls, [A])

    def test_http_is_masked_and_private_key_file_is_not_downloadable(self):
        audio.set_keys(A)
        pid = core.create_project(project())
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            with urllib.request.urlopen(base + "/api/state") as r:
                state = r.read().decode()
            self.assertNotIn(A, state)
            self.assertIn("A001", state)
            for endpoint in (
                f"/files/{pid}/%2e%2e/%2e%2e/.secrets/audio-keys.json",
                "/.secrets/audio-keys.json",
            ):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(base + endpoint)
                self.assertIn(error.exception.code, (400, 404))
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
