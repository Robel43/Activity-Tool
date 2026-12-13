"""Removal keeps ZIP recovery while disabling all publishing entry points."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class NoRisePublishingTests(unittest.TestCase):
    def test_backend_and_navigation_removed(self):
        self.assertFalse((ROOT / "rise_publish.py").exists())
        self.assertFalse((ROOT / "web/rise-publishing.js").exists())
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("/api/rise-publishing", server)
        self.assertIn("ingest_rise", server)
        for filename in ["web/app.js", "web/index.html", "web/workspace.js"]:
            source = (ROOT / filename).read_text(encoding="utf-8")
            self.assertNotIn("rise-publishing", source)
            self.assertNotIn("openRise(", source)
            self.assertNotIn("pollRise(", source)
        self.assertTrue((ROOT / "rise_recovery.py").is_file())

    def test_old_launchers_cannot_start_browser_or_upload(self):
        for filename in ["tools/rise_worker.py", "tools/rise_launcher.py"]:
            source = (ROOT / filename).read_text(encoding="utf-8")
            self.assertIn("has been removed", source)
            self.assertNotIn("playwright", source)
            self.assertNotIn("subprocess", source)
        setup = (ROOT / "tools/setup_second_pc.ps1").read_text(encoding="utf-8")
        self.assertNotIn("rise_launcher", setup)
