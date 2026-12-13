"""Offline regression tests. Fixtures contain labelled images and synthetic audio."""

import base64
import io
import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader

TEMP = tempfile.TemporaryDirectory()
os.environ["ACTIVITY_DATA"] = TEMP.name
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audio_engine as audio
import core
import exporter
import server


def wav(text="test"):
    b = io.BytesIO()
    n = int(core.digest(text.encode())[:4], 16) % 30000
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(struct.pack("<h", n) * 2400)
    return b.getvalue()


def project():
    return core.parse_activity(json.dumps(core.schema_example()))


def fresh_design(p, r):
    import itertools

    from companion.exercise_format import variation_errors
    from game_rules import LAYOUTS

    for layouts in itertools.product(*(LAYOUTS[x["Type"]] for x in p["Stages"])):
        for stage, layout in zip(p["Stages"], layouts):
            stage["Layout"] = layout
        if not variation_errors(p, r["brief"]["ExercisePlan"]):
            return p
    raise AssertionError("No fresh combination found")


def fixture_image():
    b = io.BytesIO()
    Image.new("RGB", (900, 600), "#e1ece4").save(b, "PNG")
    return b.getvalue()


def ready_project():
    pid = core.create_project(project())
    root = core.project_dir(pid)
    for i in range(5):
        core.put_image(pid, i, fixture_image())
    p = core.read_json(root / "activity.json")
    for s in p["Scenes"]:
        s["ImageApproved"] = True
    p["Reviewed"] = True
    p["ReviewedFingerprint"] = core.content_hash(p)
    core.atomic(root / "activity.json", p)
    opts = core.settings()
    for c in core.clips(p):
        raw = wav(c["Text"])
        core.atomic(root / "audio" / c["Name"], raw, True)
        core.atomic(
            root / "audio/.progress" / (c["Name"] + ".json"),
            {"AudioHash": core.digest(raw), "Fingerprint": core.fingerprint(c, opts)},
        )
    return pid


class StudioTests(unittest.TestCase):
    def setUp(self):
        core.save_settings({"delay": 0})
        audio.set_keys("test-key-one\ntest-key-two")

    def test_rules_map_and_safe_html(self):
        p = project()
        self.assertEqual(len(p["Stages"]), 6)
        self.assertEqual(
            {s["Type"] for s in p["Stages"]}, {"sort", "match", "chat", "scan", "build"}
        )
        cs = core.clips(p)
        self.assertEqual(len(cs), len({x["Name"] for x in cs}))
        self.assertEqual(
            core.parse_map(core.audio_map(p)), [{k: c[k] for k in ("Name", "Text")} for c in cs]
        )
        bad = json.loads(json.dumps(p))
        bad["Stages"].pop()
        with self.assertRaises(core.UserError):
            core.parse_activity(json.dumps(bad))
        with self.assertRaises(core.UserError):
            core.parse_map('same.wav\n"one"\nsame.wav\n"two"')
        p["Title"] = "</script><script>alert(1)</script>"
        page = exporter.player(p, "story")
        self.assertNotIn(p["Title"], page)
        self.assertIn("\\u003c/script", page)
        self.assertEqual(
            len(
                core.parse_activity(
                    "Here is the result:\n```json\n" + json.dumps(project()) + "\n```"
                )["Scenes"]
            ),
            5,
        )

    def test_edit_revision_review_and_image_invalidation(self):
        pid = ready_project()
        s = core.snapshot(pid)
        self.assertTrue(s["ready"])
        p = s["project"]
        p["Scenes"][0]["LowerText"] = "Noah pauses before asking for help."
        new = core.save_project(pid, p, s["revision"])
        self.assertFalse(new["project"]["Reviewed"])
        self.assertIn("Needs updating", [c["Status"] for c in new["clips"]])
        with self.assertRaises(core.UserError):
            core.save_project(pid, p, s["revision"])
        p = new["project"]
        p["Scenes"][0]["ImagePrompt"] += " Change the scene."
        new = core.save_project(pid, p, new["revision"])
        self.assertFalse(new["images"][0]["current"])
        self.assertFalse(new["images"][0]["approved"])

    def test_import_and_export_assets_and_templates(self):
        pid = ready_project()
        s = core.snapshot(pid)
        r = exporter.make_export(pid)
        root = core.project_dir(pid)
        folder = root / "exports" / r["token"]
        pdf = PdfReader(folder / "Lower Level" / exporter.worksheet_filename(s["project"]["Title"]))
        self.assertEqual(len(pdf.pages), 2)
        self.assertEqual(list(pdf.pages[0].mediabox), [0, 0, 713, 1102])
        page = (folder / "Lower Level/index.html").read_text(encoding="utf-8")
        source = (core.BASE / "templates/StoryPlayer.html").read_text(encoding="utf-8")
        self.assertEqual(
            page.split("<style>")[1].split("</style>")[0],
            source.split("<style>")[1].split("</style>")[0],
        )
        for mode in ["Lower Level", "Interactive exercise"]:
            self.assertEqual(len(list((folder / mode / "assets/images").glob("*.png"))), 5)
            self.assertGreater(len(list((folder / mode / "assets/audio").glob("*.wav"))), 10)
        for f in folder.rglob("*.docx"):
            with zipfile.ZipFile(f) as z:
                from xml.etree import ElementTree

                for n in z.namelist():
                    if n.endswith((".xml", ".rels")):
                        ElementTree.fromstring(z.read(n))
        self.assertIn(
            s["project"]["VideoScripts"]["LowerLevel"]["Scenes"][0]["Speech"],
            (folder / "Lower Level/HeyGen script.txt").read_text(encoding="utf-8"),
        )
        imported = core.import_zip((root / "exports" / (r["token"] + ".zip")).read_bytes())
        self.assertEqual(
            sum(c["Status"] == "Original recording" for c in imported["clips"]),
            sum(not c.get("Parts") for c in s["clips"]),
        )
        self.assertFalse(imported["project"]["Reviewed"])
        c = s["clips"][0]
        self.assertEqual(
            (core.project_dir(imported["id"]) / "audio" / c["Name"]).read_bytes(),
            (root / "audio" / c["Name"]).read_bytes(),
        )
        mixed = project()
        mixed["Questions"][0]["Items"] += [
            {"Text": "Ignore the instructions.", "Correct": False},
            {"Text": "Leave without asking.", "Correct": False},
        ]
        file = Path(TEMP.name) / "four-choices.pdf"
        exporter.worksheet(mixed, root, file, True)
        self.assertGreaterEqual(len(PdfReader(file).pages), 2)
        self.assertNotIn(
            "test-key",
            "\n".join(
                f.read_text(encoding="utf-8", errors="replace") for f in folder.rglob("*.json")
            ),
        )

    def test_ready_export_gate_and_zip_traversal(self):
        pid = core.create_project(project())
        with self.assertRaises(core.UserError):
            exporter.make_export(pid)
        for name in ("../outside.txt", "/outside.txt", "C:/outside.txt"):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                z.writestr(name, "no")
            with self.assertRaises(core.UserError):
                core.import_zip(b.getvalue())
        self.assertFalse((core.DATA / "outside.txt").exists())

    def test_export_uses_captured_images_while_project_changes(self):
        pid = ready_project()
        root = core.project_dir(pid)
        original_word = exporter.word

        def concurrent_change(p, assets, path, lower):
            self.assertNotEqual(assets, root)
            (root / "images/scene_1.png").write_bytes(b"Image replaced during export")
            return original_word(p, assets, path, lower)

        with patch.object(exporter, "word", side_effect=concurrent_change):
            result = exporter.make_export(pid)
        self.assertTrue(
            (
                root
                / "exports"
                / result["token"]
                / "Lower Level"
                / exporter.worksheet_filename(core.read_json(root / "activity.json")["Title"])
            ).is_file()
        )

    def test_companion_handoff_binding_and_images_only(self):
        p = project()
        r = core.prepare_request(
            {"Title": p["Title"], "Category": p["Category"], "Scenes": 5, "Levels": p["Levels"]}
        )
        rid = r["id"]
        root = core.DATA / "requests" / rid
        plan = r["brief"]["CharacterPlan"]
        p = core.request_example(r["brief"])
        self.assertTrue((root / ".agents/skills/activity-companion/SKILL.md").is_file())
        core.atomic(root / "results/activity.json", p)
        raw = (root / "results/activity.json").read_bytes()
        core.atomic(
            root / "results/ready.json",
            {"RequestId": rid, "ContentHash": core.digest(raw), "ImageHashes": {}},
        )
        imported = core.load_request(rid)
        self.assertEqual(core.load_request(rid)["id"], imported["id"])
        request = core.prepare_images(imported["id"], [1])
        root = core.DATA / "requests" / request["id"]
        snapshot = core.read_json(root / "snapshot.json")
        snapshot["Goal"] = "Changed content"
        core.atomic(root / "results/activity.json", snapshot)
        raw = (root / "results/activity.json").read_bytes()
        core.atomic(
            root / "results/ready.json",
            {"RequestId": request["id"], "ContentHash": core.digest(raw), "ImageHashes": {}},
        )
        with self.assertRaises(core.UserError):
            core.load_request(request["id"])

    def test_audio_request_metadata_and_wav_conversion(self):
        data = json.dumps(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/L16;rate=24000",
                                        "data": base64.b64encode(b"\x01\x00" * 2400).decode(),
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        ).encode()
        with patch("urllib.request.urlopen", return_value=io.BytesIO(data)) as send:
            result = audio.google_request(
                {"Name": "one.wav", "Text": "Only these words."}, core.settings(), "test-key"
            )
            payload = json.loads(send.call_args.args[0].data)
            part = payload["contents"][0]["parts"][0]
            self.assertEqual(part["text"], "Only these words.")
            self.assertEqual(part["speechMetadata"]["style"], core.settings()["style"])
            self.assertTrue(core.valid_wave(result))

    def test_question_bundle_has_exact_choice_cues_and_rebuilds(self):
        from wave_bundle import concatenate

        one = wav("question")
        two = wav("choice")
        raw, cues = concatenate([one, two], gap=0.2)
        self.assertAlmostEqual(cues[0]["start"], 0)
        self.assertAlmostEqual(cues[0]["end"], 0.1)
        self.assertAlmostEqual(cues[1]["start"], 0.3)
        self.assertAlmostEqual(cues[1]["end"], 0.4)
        with wave.open(io.BytesIO(raw)) as w:
            self.assertEqual(w.getnframes(), 9600)
        pid = ready_project()
        snap = core.snapshot(pid)
        root = core.project_dir(pid)
        clip = next(c for c in snap["clips"] if c.get("Parts"))
        record = root / "audio/.progress" / (clip["Name"] + ".json")
        old = core.read_json(record)["PartHashes"]
        part = clip["Parts"][1]
        new = wav("changed choice recording")
        core.atomic(root / "audio" / part["Name"], new, True)
        core.atomic(
            root / "audio/.progress" / (part["Name"] + ".json"),
            {"AudioHash": core.digest(new), "Fingerprint": core.fingerprint(part, core.settings())},
        )
        core.snapshot(pid)
        self.assertNotEqual(old, core.read_json(record)["PartHashes"])
        self.assertEqual(core.audio_status(root, clip, core.settings()), "Ready")

    def test_full_instructions_and_additional_game_types(self):
        from game_rules import guide_for

        p = project()
        cs = core.clips(p)
        for i, s in enumerate(p["Stages"]):
            self.assertIn(
                guide_for(s, i),
                next(c["Text"] for c in cs if c["Name"] == f"stage_{i+1:02}_instruction.wav"),
            )
        for kind in ("adjust", "budget"):
            q = json.loads(json.dumps(p))
            s = q["Stages"][0]
            s["Type"] = kind
            s["Layout"] = "dial" if kind == "adjust" else "wallet"
            s["Targets"] = ["0", "5"] if kind == "adjust" else ["7"]
            s["Items"] = [
                {
                    "Text": "Set level 2." if kind == "adjust" else "Five coins",
                    "Target": "2" if kind == "adjust" else "5",
                    "Correct": False,
                    "Order": 0,
                },
                {
                    "Text": "Set level 4." if kind == "adjust" else "Two coins",
                    "Target": "4" if kind == "adjust" else "2",
                    "Correct": False,
                    "Order": 0,
                },
            ]
            core.parse_activity(json.dumps(q))
            if kind == "budget":
                s["Targets"] = ["8"]
                with self.assertRaises(core.UserError):
                    core.parse_activity(json.dumps(q))

    def test_resumable_audio_failover_and_duplicate_protection(self):
        cs = [
            {"Name": "one.wav", "Text": "First phrase."},
            {"Name": "two.wav", "Text": "Second phrase."},
        ]
        pid = core.create_project({"Kind": "audio", "Title": "Test batch", "Clips": cs})
        calls = []

        def fake(c, o, key):
            calls.append((c["Name"], key))
            if key == "test-key-one":
                raise audio.ApiError(
                    429, json.dumps({"error": {"message": "daily quota exhausted"}})
                )
            return wav(c["Text"])

        audio.start_job(pid, api=fake)
        audio.JOBS[pid]["_thread"].join(5)
        self.assertEqual(audio.public_job(pid)["state"], "Complete")
        self.assertEqual(audio.public_job(pid)["completed"], 2)
        self.assertEqual(audio.key_info()[0]["status"], "Quota used")
        count = len(calls)
        audio.start_job(pid, api=fake)
        audio.JOBS[pid]["_thread"].join(5)
        self.assertEqual(len(calls), count)
        audio.set_keys("test-key")
        pid = core.create_project({"Kind": "audio", "Title": "Duplicate test", "Clips": cs})
        audio.start_job(pid, api=lambda *args: wav("identical"))
        audio.JOBS[pid]["_thread"].join(5)
        self.assertEqual(audio.public_job(pid)["state"], "Needs attention")
        self.assertEqual(audio.public_job(pid)["completed"], 1)

    def test_retry_countdown_pause_and_classification(self):
        self.assertEqual(
            audio.retry_plan(json.dumps({"error": {"message": "resource exhausted"}}))[0],
            "Limit reached",
        )
        self.assertEqual(
            audio.retry_plan(
                json.dumps(
                    {
                        "error": {
                            "message": "too many requests per minute",
                            "details": [
                                {
                                    "@type": "type.googleapis.com/google.rpc.RetryInfo",
                                    "retryDelay": "7s",
                                }
                            ],
                        }
                    }
                )
            )[1],
            7,
        )
        pid = core.create_project(
            {
                "Kind": "audio",
                "Title": "Wait test",
                "Clips": [{"Name": "one.wav", "Text": "One phrase."}],
            }
        )

        def limited(*args):
            raise audio.ApiError(
                429, json.dumps({"error": {"message": "requests per minute"}}), "2"
            )

        audio.start_job(pid, api=limited)
        deadline = time.time() + 2
        while time.time() < deadline and not audio.public_job(pid)["waitUntil"]:
            time.sleep(0.01)
        self.assertGreater(audio.public_job(pid)["waitRemaining"], 0)
        audio.pause_job(pid)
        audio.JOBS[pid]["_thread"].join(3)
        self.assertEqual(audio.public_job(pid)["state"], "Paused")

    def test_folder_audit_and_http_boundaries(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("index.html", '<audio src="audio/missing.wav"></audio>')
            z.writestr("map.txt", 'needed.wav\n"Needed."')
            z.writestr("audio/extra.wav", wav())
        r = core.folder_audit(b.getvalue())
        self.assertEqual(r["missing"], ["missing.wav", "needed.wav"])
        self.assertEqual(r["unused"], ["extra.wav"])
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:" + str(http.server_port)
        try:
            self.assertEqual(urllib.request.urlopen(base + "/api/state").status, 200)
            req = urllib.request.Request(
                base + "/api/example",
                data=b"{}",
                headers={
                    "Content-Type": "application/json",
                    "X-Requested-With": "ActivityStudio",
                    "Origin": "https://untrusted.example",
                },
            )
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            self.assertEqual(e.exception.code, 403)
            pid = ready_project()
            name = core.clips(project())[0]["Name"]
            req = urllib.request.Request(
                base + "/files/" + pid + "/audio/" + name, headers={"Range": "bytes=0-43"}
            )
            with urllib.request.urlopen(req) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(len(response.read()), 44)
        finally:
            http.shutdown()
            http.server_close()


if __name__ == "__main__":
    unittest.main()
