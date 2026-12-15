"""Generate offline practical-world fixtures with synthetic silence, never provider audio."""

import argparse
import io
import json
import os
import sys
import tempfile
import wave
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as data:
        os.environ["ACTIVITY_DATA"] = data
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import core
        import exporter
        from companion.learning_format import examples

        p = core.schema_example()
        p["Stages"][:3] = examples()
        p = core.parse_activity(json.dumps(p))
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "assets/audio").mkdir(parents=True, exist_ok=True)
        audio = io.BytesIO()
        with wave.open(audio, "wb") as sound:
            sound.setnchannels(1)
            sound.setsampwidth(2)
            sound.setframerate(24000)
            sound.writeframes(b"\0\0" * 100)
        for clip in core.clips(p):
            (args.output / "assets/audio" / clip["Name"]).write_bytes(audio.getvalue())
        (args.output / "index.html").write_text(exporter.player(p, "exercise"), encoding="utf-8")
        (args.output / "story.html").write_text(
            exporter.player(p, "story", lower=True), encoding="utf-8"
        )
        (args.output / "upper.html").write_text(
            exporter.player(p, "story", lower=False), encoding="utf-8"
        )
        (args.output / "project.json").write_text(json.dumps(p), encoding="utf-8")


if __name__ == "__main__":
    main()
