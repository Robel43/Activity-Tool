"""Published Rise recovery uses inert synthetic exports, never external services."""

import base64
import copy
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import batch_updates as batch
import rise_recovery as rise
from tests.test_studio import audio, core, fixture_image, wav


def zipped(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in entries.items():
            z.writestr(name, value)
    return out.getvalue()


def export(
    title="Alpha",
    scorm=False,
    story_text="Alice waits.",
    missing_story=False,
    native=False,
    inline_audio=False,
):
    prefix = "scormcontent" if scorm else "content"
    uri = "data:image/png;base64," + base64.b64encode(fixture_image()).decode()
    stories = [
        {"title": "Scene " + str(i), "text": [story_text], "img": uri, "alt": "Synthetic fixture"}
        for i in range(1, 6)
    ]
    story = (
        "<html><title>"
        + title
        + "</title><script>const stories="
        + json.dumps(stories)
        + "; const questions=[]; speechSynthesis;</script></html>"
    )
    if inline_audio:
        story += (
            '<audio src="data:audio/wav;base64,' + base64.b64encode(wav()).decode() + '"></audio>'
        )
    lesson = {"title": "Story", "items": [{"type": "html", "items": [{"srcdoc": story}]}]}
    if missing_story:
        lesson = {
            "title": "Story",
            "items": [
                {
                    "type": "multimedia",
                    "variant": "embed",
                    "items": [{"media": {"embed": {"src": "https://example.invalid/story"}}}],
                }
            ],
        }
    if native:
        lesson = {
            "title": "Story",
            "items": [
                {
                    "type": "interactive",
                    "family": "process",
                    "items": [
                        {
                            "title": "Scene 1",
                            "body": "<p>Alice waits.</p>",
                            "media": {"image": {"key": "picture.png"}},
                        }
                    ],
                }
            ],
        }
    course = {
        "course": {
            "title": title,
            "lessons": [
                lesson,
                {
                    "title": "Exercise",
                    "items": [
                        {
                            "type": "html",
                            "items": [
                                {"media": {"sandbox": {"src": "game", "srcName": "index.zip"}}}
                            ],
                        }
                    ],
                },
            ],
            "aiLearnerCourseApiKey": "synthetic-unused-publisher-field",
        }
    }
    entries = {
        prefix
        + "/runtime-data.js": '__jsonp("runtime-data.js",'
        + json.dumps(base64.b64encode(json.dumps(course).encode()).decode())
        + ");",
        prefix + "/index.html": "<title>" + title + "</title>",
        prefix
        + "/assets/game/index.html": '<h1>Practice</h1><audio src="assets/audio/instruction.wav"></audio>',
        prefix + "/assets/game/assets/audio/instruction.wav": wav(),
        prefix + "/assets/picture.png": fixture_image(),
    }
    if scorm:
        entries["imsmanifest.xml"] = "<manifest><organizations/></manifest>"
        entries["index.html"] = "<title>LMS wrapper</title>"
    return zipped(entries)


class RiseRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        self.r = batch.create("Rise import tests")
        self.source = core.DATA / "incoming"
        self.source.mkdir()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def ingest(self, raw, name="export.zip"):
        file = self.source / name
        file.write_bytes(raw)
        return batch.ingest_rise(self.r["id"], name, file)

    def test_web_and_scorm_find_story_exercise_images_and_audio(self):
        for scorm, title in ((False, "Alpha"), (True, "Beta")):
            r = self.ingest(export(title, scorm), title + ".zip")
            item = next(i for i in r["items"] if i["title"] == title)
            self.assertEqual(item["riseType"], "SCORM" if scorm else "Web")
            self.assertIn("story", item["sources"])
            self.assertIn("exercise", item["sources"])
            self.assertEqual(item["recoveryStats"]["exercise"]["audio"], 1)
            self.assertGreater(item["recoveryStats"]["story"]["images"], 0)
            self.assertFalse(r["riseRecovering"])

    def test_one_main_zip_recovers_independent_courses_and_reports_bad_member(self):
        r = self.ingest(
            zipped(
                {
                    "one/course.zip": export("Alpha"),
                    "two/course.zip": export("Beta", True),
                    "broken.zip": b"not a ZIP",
                }
            ),
            "main.zip",
        )
        self.assertEqual({i["title"] for i in r["items"]}, {"Alpha", "Beta"})
        self.assertEqual(len(r["riseReports"][0]["failures"]), 1)
        self.assertIn("broken.zip", r["riseReports"][0]["failures"][0]["source"])

    def test_identical_reexports_and_repeat_upload_do_not_duplicate_items(self):
        raw = zipped({"one.zip": export(), "two.zip": export()})
        r = self.ingest(raw, "main.zip")
        self.assertEqual(len(r["items"]), 1)
        self.assertEqual(r["riseReports"][0]["duplicates"], 1)
        again = self.ingest(raw, "main.zip")
        self.assertEqual(len(again["items"]), 1)
        self.assertEqual(len(again["riseReports"]), 1)

    def test_same_title_different_content_stays_separate(self):
        r = self.ingest(
            zipped(
                {
                    "v1.zip": export(story_text="Alice waits."),
                    "v2.zip": export(story_text="Alice asks for help."),
                }
            )
        )
        self.assertEqual(len(r["items"]), 2)
        self.assertNotEqual(r["items"][0]["sources"], r["items"][1]["sources"])

    def test_unsafe_child_does_not_escape_or_stop_valid_course(self):
        r = self.ingest(
            zipped({"bad.zip": zipped({"../../outside.txt": "no"}), "good.zip": export()})
        )
        self.assertEqual(len(r["items"]), 1)
        self.assertTrue(r["riseReports"][0]["failures"])
        self.assertFalse((core.DATA / "outside.txt").exists())

    def test_external_only_story_is_flagged_instead_of_invented(self):
        r = self.ingest(export(missing_story=True))
        item = r["items"][0]
        self.assertNotIn("story", item["sources"])
        self.assertIn("exercise", item["sources"])
        self.assertTrue(any("external" in w for w in item["recoveryWarnings"]))
        result = batch.prepare(r["id"], [item["id"]])
        self.assertTrue(result["items"][0]["errors"])
        self.assertFalse(result["items"][0].get("requestId"))

    def test_native_rise_process_content_and_media_are_recovered(self):
        r = self.ingest(export(native=True))
        item = r["items"][0]
        root = batch.folder(r["id"]) / item["sources"]["story"][0]
        self.assertIn("Alice waits.", (root / "rise-content.json").read_text())
        self.assertTrue((root / "rise-media/picture.png").exists())
        self.assertNotIn(
            "synthetic-unused-publisher-field",
            "".join(p.read_text(errors="replace") for p in root.rglob("*.json")),
        )

    def test_embedded_audio_is_extracted_and_browser_only_story_is_reported(self):
        r = self.ingest(export(inline_audio=True), "audio.zip")
        self.assertEqual(r["items"][0]["recoveryStats"]["story"]["audio"], 1)
        r = self.ingest(export("Browser voice"), "browser.zip")
        item = next(i for i in r["items"] if i["title"] == "Browser voice")
        self.assertEqual(item["recoveryStats"]["story"]["audio"], 0)
        self.assertTrue(any("Kokoro" in w for w in item["recoveryWarnings"]))

    def test_original_zip_is_unchanged_and_survives_recovery_failure(self):
        raw = b"not a ZIP"
        r = self.ingest(raw)
        originals = list((batch.folder(r["id"]) / "rise-originals").glob("*/*.zip"))
        self.assertEqual(originals[0].read_bytes(), raw)
        self.assertTrue(r["riseReports"][0]["failures"])

    def test_prepare_uses_recovered_story_photos_without_reserving_new_character(self):
        r = self.ingest(export())
        item = r["items"][0]
        result = batch.prepare(r["id"], [item["id"]])
        rid = result["items"][0]["requestId"]
        request = core.read_json(core.DATA / "requests" / rid / "request.json")
        self.assertNotIn("CharacterPlan", request)
        refs = list((core.DATA / "requests" / rid / "reference").glob("scene_*.png"))
        self.assertEqual(len(refs), 5)
        summary = (core.DATA / "requests" / rid / "source-summary.json").read_text(encoding="utf-8")
        self.assertIn("Alice waits.", summary)
        self.assertNotIn("data:image/png;base64", summary)
        with self.assertRaises(core.UserError):
            self.ingest(export("Late course"), "later.zip")

    def test_manual_discovery_keeps_rise_courses(self):
        r = self.ingest(export())
        bid = r["id"]
        for role in ("story", "exercise"):
            batch.upload(bid, role, "Manual/index.html", b"<title>Manual</title>")
        r = batch.discover(bid)
        self.assertEqual({i["title"] for i in r["items"]}, {"Alpha", "Manual"})

    def test_missing_story_can_be_paired_with_manual_source_without_reappearing(self):
        r = self.ingest(export(missing_story=True))
        exercise = r["items"][0]
        batch.upload(
            r["id"], "story", "Original Story/index.html", b"<title>Original Story</title>"
        )
        r = batch.discover(r["id"])
        story = next(i for i in r["items"] if i["sources"].get("story"))
        batch.pair(r["id"], story["id"], exercise["id"])
        r = batch.discover(r["id"])
        self.assertEqual(len(r["items"]), 1)
        self.assertIn("exercise", r["items"][0]["sources"])

    def test_shared_expansion_and_nesting_limits_are_enforced(self):
        with patch.object(rise, "MAX_FILES", 1):
            r = self.ingest(export())
            self.assertFalse(r["items"])
            self.assertTrue(r["riseReports"][0]["failures"])
        r = self.ingest(zipped({"wrapper.zip": zipped({"course.zip": export("Deep")})}), "deep.zip")
        self.assertEqual(len(r["items"]), 1)
        with patch.object(rise, "MAX_DEPTH", 0):
            r = self.ingest(zipped({"course.zip": export("Too deep")}), "limited.zip")
            self.assertTrue(r["riseReports"][-1]["failures"])

    def test_main_zip_can_contain_unpacked_scorm_course_directories(self):
        contents = {}
        for title in ("Alpha", "Beta"):
            with zipfile.ZipFile(io.BytesIO(export(title, True))) as z:
                for name in z.namelist():
                    contents[title + "/" + name] = z.read(name)
        r = self.ingest(zipped(contents))
        self.assertEqual(len(r["items"]), 2)

    def test_unpacked_mixed_exports_keep_their_own_package_types(self):
        contents = {}
        for title, is_scorm in [("Web course", False), ("LMS course", True)]:
            with zipfile.ZipFile(io.BytesIO(export(title, is_scorm))) as z:
                for name in z.namelist():
                    contents[title + "/" + name] = z.read(name)
        r = self.ingest(zipped(contents))
        types = {i["title"]: i["riseType"] for i in r["items"]}
        self.assertEqual(types, {"Web course": "Web", "LMS course": "SCORM"})

    def test_packaged_exercise_can_itself_be_a_zip(self):
        with zipfile.ZipFile(io.BytesIO(export())) as z:
            entries = {n: z.read(n) for n in z.namelist() if "/assets/game/" not in n}
        entries["content/assets/game.zip"] = zipped(
            {
                "index.html": '<audio src="assets/audio/intro.wav"></audio>',
                "assets/audio/intro.wav": wav(),
            }
        )
        r = self.ingest(zipped(entries))
        self.assertEqual(r["items"][0]["recoveryStats"]["exercise"]["audio"], 1)

    def test_bad_embedded_exercise_preserves_recoverable_story(self):
        with zipfile.ZipFile(io.BytesIO(export())) as z:
            entries = {n: z.read(n) for n in z.namelist() if "/assets/game/" not in n}
        entries["content/assets/game.zip"] = b"invalid ZIP"
        r = self.ingest(zipped(entries))
        self.assertIn("story", r["items"][0]["sources"])
        self.assertNotIn("exercise", r["items"][0]["sources"])
        self.assertTrue(
            any("could not fully recover" in w for w in r["items"][0]["recoveryWarnings"])
        )

    def test_relative_picture_and_missing_audio_are_reported(self):
        raw = export()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries = {n: z.read(n) for n in z.namelist()}
        code = entries["content/runtime-data.js"].decode()
        encoded = code.split('"runtime-data.js",')[1].rsplit(");", 1)[0]
        data = json.loads(base64.b64decode(json.loads(encoded)))
        data["course"]["lessons"][0]["items"][0]["items"][0][
            "srcdoc"
        ] = '<html><img src="assets/picture.png"><audio src="missing.wav"></audio></html>'
        entries["content/runtime-data.js"] = (
            '__jsonp("runtime-data.js",'
            + json.dumps(base64.b64encode(json.dumps(data).encode()).decode())
            + ");"
        )
        r = self.ingest(zipped(entries))
        item = r["items"][0]
        self.assertEqual(item["recoveryStats"]["story"]["images"], 1)
        self.assertTrue(any("missing.wav" in w for w in item["recoveryWarnings"]))

    def test_streamed_http_upload_and_size_rejection(self):
        import server

        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            url = f'http://127.0.0.1:{http.server_port}/api/batch-updates/{self.r["id"]}/rise'
            headers = {
                "X-Requested-With": "ActivityStudio",
                "X-File-Name": "main.zip",
                "Content-Type": "application/octet-stream",
            }
            req = urllib.request.Request(url, data=zipped({"one.zip": export()}), headers=headers)
            with urllib.request.urlopen(req, timeout=30) as response:
                r = json.load(response)
            self.assertEqual(len(r["items"]), 1)
            self.assertFalse(list((core.DATA / "imports").iterdir()))
            req = urllib.request.Request(
                url, data=b"x", headers={**headers, "Content-Length": str(rise.MAX_UPLOAD + 1)}
            )
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(req, timeout=10)
            self.assertEqual(error.exception.code, 400)
        finally:
            http.shutdown()
            http.server_close()
            worker.join()
