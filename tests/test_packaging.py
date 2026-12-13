"""Check Docker coverage and import safety using isolated application data."""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_top_level_modules_are_copied_and_importable(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(dockerfile, r"COPY\s+--chown=studio:studio\s+\*\.py\s+\./")
        modules = sorted(path.stem for path in ROOT.glob("*.py"))
        with tempfile.TemporaryDirectory() as data:
            env = dict(os.environ, ACTIVITY_DATA=data, PYTHONUTF8="1")
            script = "import importlib; " + "; ".join(
                f"importlib.import_module({name!r})" for name in modules
            )
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
