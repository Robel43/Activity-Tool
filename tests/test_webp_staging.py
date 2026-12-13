"""Inline WebP photos must never be interpreted as filesystem filenames."""

import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import batch_updates as batch
from tests.test_studio import core


class WebpStagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        self.record = batch.create("Image staging regression")

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def uri(self, kind="WEBP"):
        out = io.BytesIO()
        Image.new("RGB", (900, 600), "#317ead").save(out, kind)
        return (
            "data:image/"
            + ("jpeg" if kind == "JPEG" else kind.lower())
            + ";base64,"
            + base64.b64encode(out.getvalue()).decode()
        )

    def sources(self, title, uri):
        stories = [
            {"title": "Scene " + str(i), "text": ["Sam asks for help."], "img": uri}
            for i in range(5)
        ]
        html = "<script>const stories=" + json.dumps(stories) + ";</script>"
        for role in ("story", "exercise"):
            batch.upload(
                self.record["id"],
                role,
                title + "/index.html",
                html.encode() if role == "story" else b"<title>Game</title>",
            )
        self.record = batch.discover(self.record["id"])
        return next(i for i in self.record["items"] if i["title"] == title)

    def test_webp_story_preparation_creates_five_real_png_references(self):
        uri = self.uri()
        item = self.sources("WebP source", uri)
        result = batch.prepare(self.record["id"], [item["id"]])
        item = result["items"][0]
        self.assertEqual(item["errors"], [])
        refs = core.DATA / "requests" / item["requestId"] / "reference"
        self.assertEqual(len(list(refs.glob("scene_*.png"))), 5)
        source = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("RGB")
        with Image.open(refs / "scene_1.png") as decoded:
            self.assertEqual(decoded.format, "PNG")
            self.assertEqual(decoded.tobytes(), source.tobytes())

    def test_supported_inline_formats_are_decoded_instead_of_resolved_as_paths(self):
        for kind in ("PNG", "JPEG", "WEBP", "GIF"):
            with self.subTest(kind=kind):
                raw = batch.reference_image(self.uri(kind), Path("index.html"), core.DATA)
                with Image.open(io.BytesIO(raw)) as image:
                    self.assertEqual(image.format, "PNG")

    def test_unsupported_and_broken_data_urls_have_short_safe_errors(self):
        for value in ("data:image/avif;base64," + "A" * 10000, "data:image/webp;base64,@@@@"):
            with self.assertRaises(core.UserError) as error:
                batch.reference_image(value, Path("index.html"), core.DATA)
            self.assertLess(len(str(error.exception)), 300)
            self.assertNotIn("AAAA", str(error.exception))

    def test_old_oversized_errors_are_sanitized_when_loading_batch(self):
        item = self.sources("Legacy error", self.uri())
        record = batch.read(self.record["id"])
        record["items"][0]["errors"] = [
            "[Errno 36] File name too long: '/source/data:image/webp;base64," + "A" * 100000 + "'"
        ]
        batch.save(record)
        result = batch.detail(record["id"])
        self.assertLess(len(result["items"][0]["errors"][0]), 800)
        self.assertNotIn("A" * 100, result["items"][0]["errors"][0])

    def test_failed_preparation_retries_the_same_request_without_ai_execution(self):
        item = self.sources("Retry WebP", self.uri())
        with patch.object(
            batch,
            "reference_image",
            side_effect=OSError("File name too long: data:image/webp;base64," + "A" * 10000),
        ):
            first = batch.prepare(self.record["id"], [item["id"]])
        rid = first["items"][0]["requestId"]
        self.assertTrue(first["items"][0]["errors"])
        result = batch.prepare(self.record["id"], [item["id"]], runner=False)
        self.assertEqual(result["items"][0]["requestId"], rid)
        self.assertFalse(result["items"][0]["errors"])
        self.assertEqual(len(list((core.DATA / "requests").iterdir())), 1)
        self.assertFalse((core.DATA / "requests" / rid / ".runner-queued").exists())

    def test_repairing_failed_item_does_not_modify_healthy_request(self):
        healthy = self.sources("Healthy PNG", self.uri("PNG"))
        broken = self.sources("Old WebP failure", self.uri())
        original = batch.reference_image

        def old_decoder(value, *args):
            if value.startswith("data:image/webp"):
                raise OSError("File name too long")
            return original(value, *args)

        with patch.object(batch, "reference_image", side_effect=old_decoder):
            first = batch.prepare(self.record["id"], [healthy["id"], broken["id"]])
        good = next(i for i in first["items"] if i["id"] == healthy["id"])
        before = (core.DATA / "requests" / good["requestId"] / "request.json").read_bytes()
        batch.prepare(self.record["id"], [broken["id"]])
        self.assertEqual(
            before, (core.DATA / "requests" / good["requestId"] / "request.json").read_bytes()
        )
