"""Exercise host runner behaviour using a fake CLI, never an account or network."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tools.codex_runner import Runner, claim, queue_request, read, release, write

FAKE = """
import json, os, pathlib, sys
folder = pathlib.Path(__file__).parent
mode = (folder/'mode.txt').read_text()
if sys.argv[1:3] == ['login','status']:
    print('Logged in using ' + ('API key' if mode=='api' else 'ChatGPT'))
    sys.exit(0)
request = pathlib.Path(sys.argv[sys.argv.index('-C')+1])
counter = folder/'calls.txt'
counter.write_text(str(int(counter.read_text())+1) if counter.exists() else '1')
(request/'safe-env.json').write_text(json.dumps({k:k in os.environ for k in ['OPENAI_API_KEY','CODEX_API_KEY']}))
if mode=='limit': print('usage limit reached'); sys.exit(1)
if mode=='validation': print('validation failed'); sys.exit(1)
if mode=='input': print('need user input'); sys.exit(1)
if mode=='transient': print('connection reset'); sys.exit(1)
(request/'results').mkdir(exist_ok=True)
(request/'results/ready.json').write_text(json.dumps({'RequestId':request.name,'MissingImages':['scene_1.png'] if mode=='images' else []}))
"""


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name)
        self.script = self.data / "fake_codex.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.folder = self.data / "requests" / ("a" * 32)
        self.folder.mkdir(parents=True)
        write(self.folder / "request.json", {"Mode": "draft"})
        self.runner = Runner(self.data, command=[sys.executable, str(self.script)], cooldown=60)
        self.runner.prompt = lambda folder: "Synthetic test prompt"
        self.mode("ok")

    def tearDown(self):
        self.temp.cleanup()

    def mode(self, value):
        (self.data / "mode.txt").write_text(value)

    def test_no_execution_without_opt_in_and_scrubbed_environment(self):
        self.assertFalse(self.runner.step())
        queue_request(self.folder)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fake-only", "CODEX_API_KEY": "fake-only"}):
            self.assertTrue(self.runner.step())
        self.assertEqual(
            read(self.folder / "safe-env.json"), {"OPENAI_API_KEY": False, "CODEX_API_KEY": False}
        )
        self.assertEqual(read(self.folder / ".runner-result")["state"], "Finished")
        self.assertFalse(self.runner.step())

    def test_claim_races_and_stale_claims_require_dead_processes(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(lambda _: claim(self.folder), range(16)))
        tokens = [x for x in claims if x]
        self.assertEqual(len(tokens), 1)
        write(self.folder / ".runner-heartbeat", {"time": 0})
        self.assertIsNone(claim(self.folder, now=1000, process_alive=lambda pid: True))
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(
                pool.map(
                    lambda _: claim(self.folder, now=1000, process_alive=lambda pid: False),
                    range(16),
                )
            )
        self.assertEqual(len([x for x in claims if x]), 1)
        release(self.folder, tokens[0])  # An old owner cannot release the replacement.
        self.assertTrue((self.folder / ".runner-claim").exists())

    def test_marker_retries_windows_reader_lock_without_losing_previous_value(self):
        marker = self.data / "heartbeat"
        write(marker, {"time": 1})
        replace = os.replace
        attempts = []

        def locked(source, target):
            attempts.append(target)
            if len(attempts) <= 3:
                self.assertEqual(read(marker), {"time": 1})
                raise PermissionError("Windows reader lock")
            replace(source, target)

        with (
            patch("tools.codex_runner.os.replace", side_effect=locked),
            patch("tools.codex_runner.time.sleep") as sleep,
        ):
            write(marker, {"time": 2})
        self.assertEqual(read(marker), {"time": 2})
        self.assertEqual(sleep.call_count, 3)
        self.assertEqual(list(self.data.glob("heartbeat.*.tmp")), [])

    def test_marker_permanent_access_denial_is_bounded_and_preserves_old_value(self):
        marker = self.data / "heartbeat"
        write(marker, {"time": 1})
        with (
            patch("tools.codex_runner.os.replace", side_effect=PermissionError("denied")),
            patch("tools.codex_runner.time.sleep") as sleep,
        ):
            with self.assertRaises(PermissionError):
                write(marker, {"time": 2})
        self.assertEqual(sleep.call_count, 20)
        self.assertEqual(read(marker), {"time": 1})
        self.assertEqual(list(self.data.glob("heartbeat.*.tmp")), [])

    def test_direct_script_can_import_video_helpers_from_another_directory(self):
        script = Path(__file__).resolve().parents[1] / "tools/codex_runner.py"
        code = (
            "import runpy; "
            f"runpy.run_path({str(script)!r}, run_name='runner_startup_test'); "
            "from tools.heygen_host import connection_ready; print('host helpers ready')"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", code],
            cwd=self.data,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("host helpers ready", result.stdout)

    def test_api_login_is_refused(self):
        self.mode("api")
        queue_request(self.folder)
        self.runner.step()
        self.assertFalse((self.data / "calls.txt").exists())
        self.assertIn("ChatGPT", read(self.folder / ".runner-failed")["reason"])

    def test_limit_pauses_all_other_queued_requests(self):
        self.mode("limit")
        queue_request(self.folder)
        self.runner.step()
        other = self.folder.with_name("b" * 32)
        other.mkdir()
        write(other / "request.json", {})
        queue_request(other)
        self.assertFalse(self.runner.step())
        self.assertEqual((self.data / "calls.txt").read_text(), "1")
        self.assertGreater(self.runner.pause_until, 0)

    def test_validation_and_input_never_retry(self):
        for mode in ("validation", "input"):
            with self.subTest(mode=mode):
                (self.data / "calls.txt").unlink(missing_ok=True)
                self.mode(mode)
                queue_request(self.folder)
                self.runner.step()
                self.assertEqual((self.data / "calls.txt").read_text(), "1")
                self.assertEqual(read(self.folder / ".runner-result")["state"], "Failed")

    def test_images_missing_is_partial_success_and_transient_retry_is_bounded(self):
        self.mode("transient")
        queue_request(self.folder)
        self.runner.step()
        self.assertEqual((self.data / "calls.txt").read_text(), "2")
        self.mode("images")
        queue_request(self.folder)
        self.runner.step()
        self.assertEqual(read(self.folder / ".runner-result")["state"], "Images missing")
        self.assertFalse((self.folder / ".runner-failed").exists())


if __name__ == "__main__":
    unittest.main()
