"""Security, streaming, rollback and backup checks use isolated fixture storage."""

import copy
import io
import json
import logging
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import activity_history
import app_logging
import data_backup
import http_support
import learning_checks
import request_catalog
import scorm_export
from tests.test_studio import audio, core, fixture_image, project, server


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for folder in ("projects", "requests", "imports"):
            (core.DATA / folder).mkdir()
        self.pid = core.create_project(project())
        self.root = core.project_dir(self.pid)

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_hosts_default_and_explicit_lan_ipv6_proxy(self):
        with patch.dict(os.environ, {"ALLOWED_HOSTS": ""}):
            for value in ("localhost:8765", "127.0.0.1", "[::1]:8765"):
                self.assertTrue(http_support.allowed_host(value))
            self.assertFalse(http_support.allowed_host("192.168.1.8:8765"))
        with patch.dict(os.environ, {"ALLOWED_HOSTS": "*"}):
            self.assertFalse(http_support.allowed_host("*"))
            self.assertFalse(http_support.allowed_host("untrusted.example"))
        with patch.dict(os.environ, {"ALLOWED_HOSTS": "studio.example.org,192.168.1.8,[fd00::8]"}):
            for value in ("studio.example.org", "192.168.1.8:8765", "[fd00::8]:8765"):
                self.assertTrue(http_support.allowed_host(value))
            for value in (
                "studio.example.org.evil.test",
                "evil@studio.example.org",
                "*",
                "studio.example.org/path",
                "localhost:999999",
                "",
            ):
                self.assertFalse(http_support.allowed_host(value))

    def test_upload_is_chunked_and_interruption_cleans_temp(self):
        class Stream(io.BytesIO):
            def read(self, size=-1):
                assert 0 < size <= 1024**2
                return super().read(size)

        raw = b"x" * (3 * 1024**2)
        upload = http_support.Upload(
            Stream(raw), len(raw), core.MAX_UPLOAD, core.DATA / "imports", core.UserError
        )
        self.assertEqual(upload.path.stat().st_size, len(raw))
        upload.close()
        with self.assertRaises(core.UserError):
            http_support.Upload(Stream(b"short"), 100, 1000, core.DATA / "imports", core.UserError)
        self.assertEqual(list((core.DATA / "imports").iterdir()), [])

    def test_log_rotation_redacts_saved_keys_and_restricts_modes(self):
        logger = app_logging.configure(core.DATA)
        handler = next(
            h
            for h in logger.handlers
            if getattr(h, "baseFilename", "") == str((core.DATA / "logs/studio.log").resolve())
        )
        handler.maxBytes = 180
        try:
            with patch.object(audio, "KEYS", [{"secret": "synthetic-sensitive-value"}]):
                for _ in range(8):
                    logger.error(
                        "Failure with synthetic-sensitive-value and token=another-sensitive-value"
                    )
            files = list((core.DATA / "logs").glob("studio.log*"))
            self.assertGreater(len(files), 1)
            for file in files:
                text = file.read_text()
                self.assertNotIn("synthetic-sensitive-value", text)
                self.assertNotIn("another-sensitive-value", text)
                if os.name != "nt":
                    self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        finally:
            logger.removeHandler(handler)
            handler.close()

    def test_history_restore_is_checked_and_keeps_current_version(self):
        snap = core.snapshot(self.pid)
        changed = copy.deepcopy(snap["project"])
        changed["Title"] = "A changed title"
        saved = core.save_project(self.pid, changed, snap["revision"], snap["syncToken"])
        rows = activity_history.listing(self.pid)
        self.assertTrue(rows)
        with self.assertRaises(core.UserError):
            activity_history.restore(self.pid, rows[0]["id"], snap["revision"], snap["syncToken"])
        result = activity_history.restore(
            self.pid, rows[0]["id"], saved["revision"], saved["syncToken"]
        )
        self.assertEqual(result["project"]["Title"], snap["project"]["Title"])
        self.assertFalse(result["project"]["Reviewed"])
        self.assertGreaterEqual(len(activity_history.listing(self.pid)), 2)
        with self.assertRaises(core.UserError):
            activity_history.restore(
                self.pid, "../activity", result["revision"], result["syncToken"]
            )

    def test_backup_contains_private_keys_but_no_models_or_sessions(self):
        for name, value in [
            ("models/model.bin", b"model"),
            ("rise/.browser-profile/auth.json", b"account"),
            (".secrets/audio-keys.json", b'{"Keys":["fake-test-key"]}'),
        ]:
            file = core.DATA / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(value)

        class Queue:
            def public(self):
                return {"active": None}

        result = data_backup.create(Queue())
        with zipfile.ZipFile(data_backup.download(result["url"].rsplit("/", 1)[-1])) as archive:
            names = archive.namelist()
            self.assertIn("data/.secrets/audio-keys.json", names)
            self.assertTrue(any(n.endswith("/activity.json") for n in names))
            self.assertFalse(any("model.bin" in n or "auth.json" in n for n in names))
        if os.name != "nt":
            self.assertEqual(
                data_backup.download(result["url"].rsplit("/", 1)[-1]).stat().st_mode & 0o777, 0o600
            )

    def test_readability_warns_and_does_not_claim_approval(self):
        p = project()
        p["Scenes"][0]["LowerText"] = " ".join(["word"] * 18) + "."
        p["Scenes"][0]["Alt"] = ""
        report = learning_checks.analyze(p)
        self.assertTrue(report["advisory"])
        self.assertTrue(any("18 words" in f["message"] for f in report["findings"]))
        self.assertTrue(any("alternative text" in f["message"] for f in report["findings"]))

    def test_health_and_friendly_errors_log_tracebacks(self):
        logger = app_logging.configure(core.DATA)
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            with urllib.request.urlopen(base + "/healthz") as response:
                self.assertEqual(json.load(response)["status"], "ok")
            with (
                patch.object(server, "LOGGER", logger),
                patch.object(
                    server.local_tts,
                    "availability",
                    side_effect=RuntimeError("test traceback detail"),
                ),
            ):
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    urllib.request.urlopen(base + "/api/state")
                text = failure.exception.read().decode()
                self.assertNotIn("test traceback detail", text)
                self.assertEqual(failure.exception.code, 500)
            logs = (core.DATA / "logs/studio.log").read_text()
            self.assertIn("Traceback", logs)
            self.assertIn("test traceback detail", logs)
        finally:
            http.shutdown()
            http.server_close()
            worker.join(2)
            for handler in list(logger.handlers):
                if getattr(handler, "baseFilename", "").startswith(str(core.DATA)):
                    logger.removeHandler(handler)
                    handler.close()

    def test_allowed_remote_host_preserves_same_origin_protection(self):
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{http.server_port}"
        headers = {
            "Host": f"phone.local:{http.server_port}",
            "Content-Type": "application/json",
            "X-Requested-With": "ActivityStudio",
        }
        try:
            with patch.dict(os.environ, {"ALLOWED_HOSTS": "phone.local"}):
                req = urllib.request.Request(
                    base + "/api/settings",
                    data=b'{"delay":8}',
                    headers={**headers, "Origin": "http://" + headers["Host"]},
                )
                with urllib.request.urlopen(req) as response:
                    self.assertEqual(json.load(response)["delay"], 8)
                req = urllib.request.Request(
                    base + "/api/settings",
                    data=b'{"delay":9}',
                    headers={**headers, "Origin": "https://untrusted.example"},
                )
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    urllib.request.urlopen(req)
                self.assertEqual(failure.exception.code, 403)
                self.assertEqual(core.settings()["delay"], 8)
        finally:
            http.shutdown()
            http.server_close()
            worker.join(2)

    def test_scorm_manifests_have_sco_and_all_files(self):
        import xml.etree.ElementTree as ET

        for version in ("1.2", "2004"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as folder:
                path = Path(folder)
                (path / "index.html").write_text("test")
                (path / "exercise").mkdir()
                (path / "exercise/index.html").write_text("game")
                scorm_export.manifest(path, "Title & more", version)
                tree = ET.parse(path / "imsmanifest.xml")
                resource = next(e for e in tree.iter() if e.tag.endswith("}resource"))
                self.assertEqual(resource.get("href"), "index.html")
                self.assertIn("sco", resource.attrib.values())
                files = [e.get("href") for e in resource if e.tag.endswith("}file")]
                self.assertCountEqual(files, ["index.html", "exercise/index.html"])

    def test_actual_scorm_exports_include_learner_assets_and_runtime(self):
        for version in ("1.2", "2004"):
            result = scorm_export.make(self.pid, version, True, "lower")
            archive = (
                core.project_dir(self.pid)
                / "exports"
                / urllib.parse.unquote(result["url"].rsplit("/", 1)[-1])
            )
            with zipfile.ZipFile(archive) as package:
                names = package.namelist()
                for name in (
                    "imsmanifest.xml",
                    "index.html",
                    "scorm.js",
                    "exercise/index.html",
                    "story/index.html",
                ):
                    self.assertIn(name, names)
                self.assertNotIn("activity.json", names)
                self.assertNotIn("__SCORM_VERSION__", package.read("scorm.js").decode())
                self.assertIn(
                    "ActivityStudioProgress", package.read("exercise/index.html").decode()
                )

    def test_request_catalog_reuses_completed_summary(self):
        folder = core.DATA / "requests" / ("a" * 32)
        folder.mkdir()
        core.atomic(folder / "request.json", {"Title": "Fixture"})
        with patch("request_catalog.time.monotonic", return_value=100):
            request_catalog.directories(core.DATA)
            request_catalog.COMPLETED.add(folder)
            reader = lambda name: {"id": name}
            with patch("core.request_info", side_effect=reader) as read:
                request_catalog.listing(core.DATA, read, lambda p: {}, {})
                request_catalog.listing(core.DATA, read, lambda p: {}, {})
                self.assertEqual(read.call_count, 1)

    def test_catalog_discovers_request_completed_after_folder_creation(self):
        folder = core.DATA / "requests" / ("b" * 32)
        folder.mkdir()
        with patch("request_catalog.time.monotonic", return_value=100):
            self.assertNotIn(folder, request_catalog.directories(core.DATA))
        core.atomic(folder / "request.json", {"Title": "Now ready"})
        with patch("request_catalog.time.monotonic", return_value=131):
            self.assertIn(folder, request_catalog.directories(core.DATA))

    def test_backup_rejects_files_created_mid_snapshot(self):
        class Queue:
            def public(self):
                return {"active": None}

        real_write = zipfile.ZipFile.write

        def change(archive, *args, **kwargs):
            result = real_write(archive, *args, **kwargs)
            (core.DATA / "new-file.txt").write_text("Changed while backing up")
            return result

        with patch.object(zipfile.ZipFile, "write", change):
            with self.assertRaises(core.UserError):
                data_backup.create(Queue())
        self.assertFalse(list((core.DATA / "backups").glob("*.zip")))
