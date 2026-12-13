"""Package contents and checksum checks with a synthetic Docker runtime."""

import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import build_second_pc_package as builder
from tools.restore_packaged_models import restore
from tools.verify_second_pc_package import verify


class SecondPCPackageTests(unittest.TestCase):
    def test_complete_models_runtime_and_preferences_without_keys_or_projects(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "source"
            root.mkdir()
            out = base / "installer"
            for name, raw in {
                "server.py": b"version='Web 1.19'",
                "project_transfer.py": b"# transfer",
                "web/app.js": b"// UI",
                "data/models/kokoro/kokoro-v1_0.pth": b"weights",
                "data/models/kokoro/voices/af_sky.pt": b"voice",
                "data/models/whisper/model.bin": b"transcription",
                "data/models/huggingface/token": b"private",
                "data/.secrets/audio-keys.json": b"private",
                "data/projects/saved/activity.json": b"private project",
                ".env": b"private",
                "tools/codex-cli-location.txt": b"C:/old-machine/codex.exe",
                "data/settings.json": b'{"engine":"kokoro","kokoroVoice":"af_sky","hostData":"R:/old","audioKey":"private"}',
            }.items():
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(raw)

            def docker(args, **kwargs):
                if args[1:3] == ["image", "inspect"]:
                    return subprocess.CompletedProcess(args, 0, stdout="32")
                if args[1:3] == ["compose", "exec"]:
                    if "stdout" not in kwargs:
                        return subprocess.CompletedProcess(
                            args, 0, stdout=json.dumps({"count": 3, "bytes": 32})
                        )
                    with tarfile.open(fileobj=kwargs["stdout"], mode="w") as tar:
                        for name in [
                            "kokoro/kokoro-v1_0.pth",
                            "kokoro/voices/af_sky.pt",
                            "whisper/model.bin",
                        ]:
                            file = root / "data/models" / name
                            raw = file.read_bytes()
                            info = tarfile.TarInfo(name)
                            info.size = len(raw)
                            tar.addfile(info, io.BytesIO(raw))
                if args[1] == "save":
                    Path(args[args.index("--output") + 1]).write_bytes(b"synthetic runtime")
                return subprocess.CompletedProcess(args, 0)

            with (
                patch.object(builder, "ROOT", root),
                patch.object(builder.subprocess, "run", side_effect=docker),
            ):
                result = builder.build(out, "fake-docker")
            self.assertEqual(result["modelFiles"], 3)
            self.assertTrue((out / "runtime/activity-studio-image.tar").is_file())
            self.assertTrue((out / "SETUP.cmd").is_file())
            self.assertTrue((out / "START.cmd").is_file())
            self.assertFalse((out / "app/data/projects").exists())
            self.assertFalse((out / "app/data/.secrets").exists())
            self.assertFalse((out / "app/data/models/huggingface/token").exists())
            restore(out / "runtime/models.tar", out / "app/data/models")
            self.assertTrue((out / "app/data/models/whisper/model.bin").is_file())
            self.assertFalse((out / "app/tools/codex-cli-location.txt").exists())
            self.assertEqual(
                json.loads((out / "app/installation-defaults.json").read_text()),
                {"engine": "kokoro", "kokoroVoice": "af_sky"},
            )
            verify(out)
            (out / "runtime/activity-studio-image.tar").write_bytes(b"corrupted")
            with self.assertRaisesRegex(RuntimeError, "damaged"):
                verify(out)

    def test_model_restore_rejects_links_and_traversal_and_keeps_existing_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "models.tar"
            dest = root / "models"
            for name, linked in [("../outside", False), ("link", True)]:
                with tarfile.open(archive, "w") as tar:
                    info = tarfile.TarInfo(name)
                    if linked:
                        info.type = tarfile.SYMTYPE
                        info.linkname = "/outside"
                    tar.addfile(info)
                with self.assertRaises(RuntimeError):
                    restore(archive, dest)
            dest.mkdir(exist_ok=True)
            (dest / "existing.bin").write_bytes(b"keep")
            with tarfile.open(archive, "w") as tar:
                info = tarfile.TarInfo("existing.bin")
                info.size = 3
                tar.addfile(info, io.BytesIO(b"new"))
            restore(archive, dest)
            self.assertEqual((dest / "existing.bin").read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
