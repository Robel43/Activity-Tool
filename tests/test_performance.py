"""Passive timings must preserve behavior and exclude content and credentials."""

import io
import json
import logging
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import performance_metrics as metrics
from tests.test_studio import core, server
from tools.performance_report import summarize


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.handler = logging.StreamHandler(self.output)
        self.old_handlers = metrics.LOGGER.handlers[:]
        self.old_level = metrics.LOGGER.level
        metrics.LOGGER.handlers = [self.handler]
        metrics.LOGGER.setLevel(logging.INFO)

    def tearDown(self):
        metrics.LOGGER.handlers = self.old_handlers
        metrics.LOGGER.setLevel(self.old_level)
        self.handler.close()

    def rows(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_monotonic_threshold_and_private_fields(self):
        for seconds in (1, 1.001):
            with patch.object(metrics.time, "perf_counter", side_effect=[10, 10 + seconds]):
                with metrics.measure("test", prompt="secret", api_key="private"):
                    pass
        rows = self.rows()
        self.assertEqual([r["level"] for r in rows], ["INFO", "WARNING"])
        self.assertEqual(rows[0]["elapsed_ms"], 1000)
        self.assertNotIn("secret", self.output.getvalue())
        self.assertNotIn("private", self.output.getvalue())

    def test_decorator_preserves_result_exception_and_arguments(self):
        @metrics.timed("test", engine="fake")
        def function(value):
            if value:
                raise ValueError("private exception content")
            return 42

        self.assertEqual(function(False), 42)
        with self.assertRaisesRegex(ValueError, "private exception content"):
            function(True)
        self.assertEqual([r["outcome"] for r in self.rows()], ["ok", "error"])
        self.assertNotIn("private exception content", self.output.getvalue())
        with patch.object(metrics.LOGGER, "log", side_effect=OSError("disk failure")):
            self.assertEqual(function(False), 42)

    def test_rotation_permissions_and_partial_report(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertTrue(metrics.configure(temp))
            handler = next(h for h in metrics.LOGGER.handlers if hasattr(h, "maxBytes"))
            handler.maxBytes = 250
            for _ in range(4):
                with metrics.measure("test"):
                    pass
            files = list((Path(temp) / "logs").glob("performance.jsonl*"))
            self.assertGreater(len(files), 1)
            with (Path(temp) / "logs/performance.jsonl").open("a") as target:
                target.write('{"partial":')
            report = summarize(Path(temp) / "logs")
            self.assertEqual(report["groups"][0]["count"], 4)
            self.assertEqual(report["invalid_lines"], 1)
            metrics.LOGGER.removeHandler(handler)
            handler.close()

    def test_http_head_denial_and_route_labels_hide_query(self):
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            for method in ("GET", "HEAD"):
                request = urllib.request.Request(base + "/healthz?token=private", method=method)
                with urllib.request.urlopen(request) as response:
                    response.read()
            request = urllib.request.Request(base + "/healthz", headers={"Host": "invalid.test"})
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request)
            error.exception.read()
        finally:
            http.shutdown()
            http.server_close()
            worker.join(2)
        rows = [r for r in self.rows() if r["event"] == "http.request"]
        self.assertEqual([r["status"] for r in rows], [200, 200, 403])
        self.assertEqual(rows[0]["route"], "health")
        self.assertGreater(rows[0]["response_bytes"], 0)
        self.assertEqual(rows[1]["response_bytes"], 0)
        self.assertNotIn("private", self.output.getvalue())

    def test_pipeline_operation_failure_is_measured_without_content(self):
        import pipeline

        with patch.object(pipeline, "record") as record:

            def fail():
                raise core.UserError("private detail")

            self.assertIsNone(pipeline.call_step(Path("unused"), "images", "v", fail))
            record.assert_called_once()
        row = self.rows()[0]
        self.assertEqual(row["step"], "images")
        self.assertEqual(row["outcome"], "error")
        self.assertNotIn("private detail", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
