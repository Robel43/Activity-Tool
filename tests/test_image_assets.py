import copy
import io
import json
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

import image_assets
from tests.test_studio import core, exporter, project, ready_project, server


def photo():
    image = Image.effect_noise((1920, 1280), 65).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class ImageAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = photo()

    def test_photo_smaller_resized_progressive_and_aspect_preserved(self):
        result = image_assets.optimize(self.raw)
        self.assertEqual(result["suffix"], ".jpg")
        self.assertLess(result["optimizedBytes"], len(self.raw) * 0.3)
        with Image.open(io.BytesIO(result["data"])) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.width, 1280)
            self.assertLessEqual(abs(image.width / image.height - 1.5), 0.003)
            self.assertTrue(image.info.get("progressive"))

    def test_small_png_transparency_no_upscale_and_exif_orientation(self):
        raw = io.BytesIO()
        Image.new("RGBA", (300, 200), (240, 20, 30, 80)).save(raw, "PNG")
        result = image_assets.optimize(raw.getvalue())
        self.assertEqual(result["suffix"], ".png")
        self.assertLessEqual(result["optimizedBytes"], len(raw.getvalue()))
        with Image.open(io.BytesIO(result["data"])) as image:
            self.assertEqual(image.size, (300, 200))
            self.assertEqual(image.convert("RGBA").getpixel((0, 0))[3], 80)
        exif = Image.Exif()
        exif[274] = 6
        raw = io.BytesIO()
        Image.new("RGB", (400, 300), "teal").save(raw, "JPEG", exif=exif)
        result = image_assets.optimize(raw.getvalue())
        with Image.open(io.BytesIO(result["data"])) as image:
            self.assertEqual(image.size, (300, 400))
            self.assertNotIn(274, image.getexif())

    def test_preview_cached_original_preserved_and_rebuilt_after_change(self):
        pid = core.create_project(project())
        core.put_image(pid, 0, self.raw)
        root = core.project_dir(pid)
        original = (root / "images/scene_1.png").read_bytes()
        before = core.project_token(pid)
        first = image_assets.cached_image(root, 1)
        stamp = first.stat().st_mtime_ns
        with patch.object(image_assets, "optimize", side_effect=AssertionError("must reuse cache")):
            self.assertEqual(image_assets.cached_image(root, 1), first)
        self.assertEqual(stamp, first.stat().st_mtime_ns)
        self.assertEqual(before, core.project_token(pid))
        self.assertEqual((root / "images/scene_1.png").read_bytes(), original)
        buffer = io.BytesIO()
        Image.new("RGB", (500, 350), "#36a277").save(buffer, "PNG")
        core.put_image(pid, 0, buffer.getvalue())
        second = image_assets.cached_image(root, 1)
        self.assertNotEqual(first, second)
        with Image.open(second) as image:
            self.assertEqual(image.size, (500, 350))

    def test_export_images_manifests_documents_rise_and_reimport(self):
        pid = ready_project()
        root = core.project_dir(pid)
        # Keep the fixture's reviewed prompt and use a real-sized photo source.
        (root / "images/scene_1.png").write_bytes(self.raw)
        original = {f.name: core.digest(f.read_bytes()) for f in (root / "images").glob("*.png")}
        result = exporter.make_export(pid)
        folder = root / "exports" / result["token"]
        report = result["imageCompression"]
        self.assertEqual(report["count"], 5)
        self.assertGreater(report["savedPercent"], 50)
        self.assertTrue((folder / "images/scene_1.jpg").is_file())
        self.assertFalse((folder / "images/scene_1.png").exists())
        self.assertEqual(
            core.read_json(folder / "activity.json")["Scenes"][0]["ImageFile"], "scene_1.jpg"
        )
        for component in ("Lower Level", "Interactive exercise", "Level 1/Interactive exercise"):
            file = folder / component / "index.html"
            text = file.read_text(encoding="utf-8")
            start = text.index("const P=") + len("const P=")
            data = json.JSONDecoder().raw_decode(text[start:])[0]
            self.assertEqual(data["SceneImages"][0], "scene_1.jpg")
            self.assertTrue(
                all(
                    (folder / component / "assets/images" / name).is_file()
                    for name in data["SceneImages"]
                )
            )
        self.assertIn(
            "Image: scene_1.jpg",
            (folder / "Level 1/Rise 360 content/Content and answers.txt").read_text(
                encoding="utf-8"
            ),
        )
        self.assertTrue((folder / "Level 1/Rise 360 content/scene_1.jpg").is_file())
        self.assertEqual(
            len(
                PdfReader(
                    folder
                    / "Lower Level"
                    / exporter.worksheet_filename(core.read_json(root / "activity.json")["Title"])
                ).pages
            ),
            2,
        )
        with zipfile.ZipFile(folder / "Lower Level/Activity.docx") as z:
            media = [n for n in z.namelist() if n.startswith("word/media/")]
            self.assertTrue(any(n.endswith(".jpg") for n in media))
        imported = core.import_zip((root / "exports" / (result["token"] + ".zip")).read_bytes())
        self.assertTrue(imported["images"][0]["exists"])
        self.assertEqual(
            original, {f.name: core.digest(f.read_bytes()) for f in (root / "images").glob("*.png")}
        )

    def test_http_preview_and_editor_deliver_compressed_images(self):
        pid = core.create_project(project())
        core.put_image(pid, 0, self.raw)
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            for endpoint in (
                f"/files/{pid}/preview-images/scene_1",
                f"/project/{pid}/preview/story/assets/images/scene_1.jpg",
                f"/project/{pid}/preview/exercise/assets/images/scene_1.jpg",
            ):
                with urllib.request.urlopen(base + endpoint) as r:
                    blob = r.read()
                    self.assertEqual(r.headers["Content-Type"], "image/jpeg")
                    self.assertLess(len(blob), len(self.raw) * 0.3)
            with urllib.request.urlopen(base + f"/project/{pid}/preview/story/index.html") as r:
                self.assertIn('"SceneImages": ["scene_1.jpg"', r.read().decode())
            with urllib.request.urlopen(base + f"/files/{pid}/images/scene_1.png") as r:
                self.assertEqual(r.read(), self.raw)
        finally:
            http.shutdown()
            http.server_close()
            worker.join(2)


if __name__ == "__main__":
    unittest.main()
