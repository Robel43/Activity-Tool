"""Readable, safe and non-destructive export filenames."""

import unittest
import zipfile
from urllib.parse import unquote

from tests.test_studio import core, exporter, ready_project


class ExportNameTests(unittest.TestCase):
    def test_title_folder_and_numbered_copies(self):
        pid = ready_project()
        root = core.project_dir(pid)
        first = exporter.capture_export(pid, False)
        second = exporter.capture_export(pid, False)
        self.assertEqual(first[3], "Asking for Clarification")
        self.assertEqual(second[3], "Asking for Clarification (2)")
        self.assertTrue((first[4] / "activity.json").is_file())
        self.assertTrue((second[4] / "activity.json").is_file())
        (root / "exports/Asking for Clarification (3).zip").write_bytes(b"existing archive")
        self.assertEqual(
            exporter.export_name(root, "Asking for Clarification"), "Asking for Clarification (4)"
        )

    def test_windows_safe_names_and_unicode_audio_zip(self):
        self.assertEqual(exporter.export_title("../A: title? / test*"), "A title test")
        self.assertEqual(exporter.export_title("NUL"), "Activity NUL")
        self.assertEqual(exporter.export_title(" ... "), "Activity")
        pid = ready_project()
        root = core.project_dir(pid)
        p = core.read_json(root / "activity.json")
        p["Title"] = "Saving #1 & café"
        core.atomic(root / "activity.json", p)
        result = exporter.audio_zip(pid)
        path = root / unquote(result["url"].split("/" + pid + "/")[1])
        self.assertEqual(path.name, "Saving #1 & café - Audio.zip")
        with zipfile.ZipFile(path) as z:
            self.assertIsNone(z.testzip())
        result2 = exporter.audio_zip(pid)
        self.assertIn("Saving #1 & café - Audio (2).zip", unquote(result2["url"]))


if __name__ == "__main__":
    unittest.main()
