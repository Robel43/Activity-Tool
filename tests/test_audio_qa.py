"""Advisory ASR checks use fake transcripts and labelled synthetic WAVs."""

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import audio_qa as qa
from tests.test_studio import core, project, wav


class AudioQATests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(core, "DATA", Path(self.temp.name))
        self.patch.start()
        for name in ("projects", "requests", "imports"):
            (core.DATA / name).mkdir()
        self.pid = core.create_project(project())
        self.root = core.project_dir(self.pid)
        self.p = core.read_json(self.root / "activity.json")
        self.opts = core.settings()
        self.expected = {}
        for c in core.clips(self.p):
            if c.get("Parts"):
                continue
            raw = wav(c["Text"])
            core.atomic(self.root / "audio" / c["Name"], raw, True)
            core.atomic(
                self.root / "audio/.progress" / (c["Name"] + ".json"),
                {"AudioHash": core.digest(raw), "Fingerprint": core.fingerprint(c, self.opts)},
            )
            self.expected[raw] = c["Text"]
        from wave_bundle import assemble

        assemble(self.root, self.p, self.opts)

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_normalization_short_wording_and_critical_tokens(self):
        self.assertEqual(
            qa.compare("Do not spend 30 dollars.", "Don't spend thirty dollars.")["status"],
            "Matches",
        )
        for wanted, heard in [
            ("Do not share your password.", "Do share your password."),
            ("Take 30 dollars.", "Take 13 dollars."),
            (
                "Noah keeps the list in his bag before leaving home.",
                "Owen keeps the list in his bag before leaving home.",
            ),
        ]:
            row = qa.compare(wanted, heard, names=["Noah"])
            self.assertEqual(row["status"], "Listen to this clip")
            self.assertIn("negation", row["reasons"][0])
        self.assertEqual(
            qa.compare("Put it here.", "Put it there.", threshold=1)["status"],
            "Listen to this clip",
        )
        self.assertFalse(qa.plain_speech({"Text": "[tone]", "Kind": "tone"}))

    def test_actual_wav_script_and_model_changes_invalidate_results(self):
        qa.check(self.root, self.p, self.opts, lambda raw, model: self.expected[raw])
        clip = next(c for c in core.clips(self.p) if not c.get("Parts"))
        self.assertEqual(
            qa.results(self.root, self.p, self.opts)[clip["Name"]]["status"], "Matches"
        )
        file = self.root / "audio" / clip["Name"]
        original = file.read_bytes()
        changed = original[:-2] + b"\x04\x01"
        core.atomic(file, changed, True)
        record = file.parent / ".progress" / (file.name + ".json")
        info = core.read_json(record)
        info["AudioHash"] = core.digest(changed)
        core.atomic(record, info)
        self.assertEqual(
            qa.results(self.root, self.p, self.opts)[clip["Name"]]["status"], "Not checked"
        )
        self.assertEqual(
            qa.results(self.root, self.p, {**self.opts, "whisperModel": "tiny.en"})[clip["Name"]][
                "status"
            ],
            "Not checked",
        )
        self.assertNotEqual(
            qa.result_key(original, clip["Text"], "small.en"),
            qa.result_key(original, clip["Text"] + " changed", "small.en"),
        )

    def test_combined_clips_use_parts_and_never_modify_audio(self):
        before = {f.name: f.read_bytes() for f in (self.root / "audio").glob("*.wav")}
        calls = []

        def fake(raw, model):
            calls.append(raw)
            return self.expected[raw]

        rows = qa.check(self.root, self.p, self.opts, fake)
        full = next(c for c in core.clips(self.p) if c.get("Parts"))
        self.assertEqual(rows[full["Name"]]["status"], "Matches")
        self.assertEqual(len(calls), len([c for c in core.clips(self.p) if not c.get("Parts")]))
        self.assertEqual(
            before, {f.name: f.read_bytes() for f in (self.root / "audio").glob("*.wav")}
        )
        qa.check(
            self.root, self.p, self.opts, lambda *_: self.fail("Cached result transcribed again")
        )

    def test_pause_and_flagged_leaf_selection(self):
        stop = threading.Event()

        def fake(raw, model):
            stop.set()
            return "A different sentence."

        qa.check(self.root, self.p, self.opts, fake, stop)
        flags = qa.flagged(self.pid)
        self.assertEqual(len(flags), 1)
        self.assertNotIn("_full.wav", flags[0])


if __name__ == "__main__":
    unittest.main()
