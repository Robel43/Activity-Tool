"""Explicit one-time model installer. Never called by the web app or tests."""

import argparse
import hashlib
import json
import os
from pathlib import Path


def main():
    """Fetch local AI assets only on an explicit administrator command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("ACTIVITY_DATA", "data")))
    parser.add_argument("--whisper-model", default="small.en")
    parser.add_argument("--kokoro-only", action="store_true")
    args = parser.parse_args()
    os.environ["HF_HOME"] = str(args.data / "models/huggingface")
    from huggingface_hub import snapshot_download

    kokoro = args.data / "models/kokoro"
    snapshot_download(
        "hexgrad/Kokoro-82M",
        local_dir=kokoro,
        allow_patterns=["config.json", "kokoro-v1_0.pth", "VOICES.md", "voices/af_*.pt"],
    )
    digest = hashlib.sha256((kokoro / "kokoro-v1_0.pth").read_bytes()).hexdigest()
    (kokoro / "model-info.json").write_text(
        json.dumps({"id": "Kokoro-82M-v1.0-" + digest}), encoding="utf-8"
    )
    if args.kokoro_only:
        print("Kokoro assets downloaded. Run tools/voice_audition.py to compare voices.")
        return
    from faster_whisper import WhisperModel

    WhisperModel(
        args.whisper_model,
        device="cpu",
        compute_type="int8",
        download_root=str(args.data / "models/whisper"),
    )
    print("Models downloaded. Run tools/voice_audition.py to listen before selecting a voice.")


if __name__ == "__main__":
    main()
