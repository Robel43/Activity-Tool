"""Recovery reuses an immutable runtime and never runs the full AI Dockerfile."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools import code_only_update as updater


class CodeUpdateTests(unittest.TestCase):
    def test_overlay_has_no_ai_install_or_model_download(self):
        source = updater.overlay("activity-studio-update-base:test")
        self.assertIn("FROM activity-studio-update-base:test", source)
        self.assertIn("/healthz", source)
        self.assertIn("USER studio", source)
        for forbidden in (
            "pip install",
            "apt-get",
            "download_models",
            "spacy download",
            "COPY data",
        ):
            self.assertNotIn(forbidden, source)
        with self.assertRaises(ValueError):
            updater.overlay("untrusted:tag\nRUN something")

    def test_build_tags_exact_existing_image_and_uses_an_overlay(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            calls = []

            def command(docker, working, *args, **kwargs):
                calls.append(args)
                if args[0] == "build":
                    text = Path(args[args.index("--file") + 1]).read_text()
                    self.assertTrue(text.startswith("FROM activity-studio-update-base:fixture"))
                    self.assertNotIn("requirements-local-ai", text)

            with patch.object(updater, "command", side_effect=command):
                tag = updater.build_image(
                    "docker", root, "sha256:existing-working-image", "fixture"
                )
            self.assertEqual(tag, "activity-studio-code-update:fixture")
            self.assertEqual(
                calls[0],
                (
                    "image",
                    "tag",
                    "sha256:existing-working-image",
                    "activity-studio-update-base:fixture",
                ),
            )
            self.assertIn("--pull=false", calls[1])

    def test_failed_build_never_replaces_or_stops_working_container(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data/projects").mkdir(parents=True)
            (root / "data/requests").mkdir()
            (root / "compose.yaml").write_text("services: {}")
            checks = SimpleNamespace(wait_for_studio=lambda: {"queue": {}}, capture=lambda: None)
            calls = []
            with (
                patch.object(updater, "command", side_effect=lambda *a, **k: calls.append(a)),
                patch.object(updater, "installed_image", return_value="sha256:working"),
                patch.object(updater, "local_runtime_check"),
                patch.object(updater, "verifier", return_value=checks),
                patch.object(updater, "build_image", side_effect=RuntimeError("build failed")),
            ):
                with self.assertRaisesRegex(RuntimeError, "build failed"):
                    updater.update(root, "docker")
            self.assertFalse(any("up" in args or "stop" in args for args in calls))
            self.assertFalse(any("activity-studio-studio:latest" in args for args in calls))
