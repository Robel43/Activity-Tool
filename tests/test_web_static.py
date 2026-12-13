"""Smoke-check browser sources and static HTTP delivery without external services."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WebStaticTests(unittest.TestCase):
    def test_javascript_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is not installed")
        for file in sorted([*ROOT.glob("web/*.js"), *ROOT.glob("templates/*.js")]):
            with self.subTest(file=file.name):
                result = subprocess.run(
                    [node, "--check", str(file)],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_http_assets_and_state(self):
        # A separate process sets ACTIVITY_DATA before any app import. Tests
        # never load a user's key file or share the existing suite's globals.
        script = """
import json, pathlib, threading, urllib.request
import server
from http.server import ThreadingHTTPServer
http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
worker = threading.Thread(target=http.serve_forever, daemon=True)
worker.start()
try:
    base = 'http://127.0.0.1:' + str(http.server_port)
    paths = ['/'] + ['/' + p.relative_to(server.core.BASE / 'web').as_posix()
        for p in (server.core.BASE / 'web').rglob('*') if p.is_file()]
    for path in paths:
        with urllib.request.urlopen(base + path, timeout=5) as response:
            assert response.status == 200, path
            assert response.read(), path
    with urllib.request.urlopen(base + '/api/state', timeout=5) as response:
        state = json.load(response)
        assert isinstance(state['projects'], list)
        assert isinstance(state['settings'], dict)
finally:
    http.shutdown()
    http.server_close()
    worker.join(3)
    server.QUEUE.close()
"""
        with tempfile.TemporaryDirectory() as data:
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=ROOT,
                env=dict(os.environ, ACTIVITY_DATA=data, PYTHONUTF8="1"),
                capture_output=True,
                text=True,
                timeout=40,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
