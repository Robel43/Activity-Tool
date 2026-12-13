"""Explicit real-model regression trial; writes only separate diagnostic samples."""

import inspect
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import core
    import local_tts
    from audio_qa import compare, transcribe
    from tools.voice_audition import make_pipeline

    output = core.DATA / "local-ai-setup/name-fix"
    output.mkdir(parents=True, exist_ok=True)
    pipeline = make_pipeline(local_tts.model_dir())
    converter = pipeline.g2p.converter
    report = {
        "converterInit": inspect.getsource(type(converter).__init__),
        "fallbackType": type(converter.fallback).__name__,
        "tests": [],
    }
    # Use the same cached pipeline and request function as Activity generation.
    key = str(local_tts.model_dir().resolve()) + __import__("audio_profiles").model_version()
    local_tts._PIPELINES[key] = pipeline
    opts = core.settings()
    opts["engine"] = "kokoro"
    samples = [
        ("Elena", "Elena asks for help."),
        ("Sandy", "Sandy checks her shopping list."),
        ("Leah", "Leah puts her phone in her bag."),
        ("Claire", "Claire leaves the library."),
        ("Amelia", "Amelia saves thirty dollars."),
    ]
    for name, text in samples:
        sounds, tokens = pipeline.g2p(text)
        token = next(t for t in tokens if t.text == name)
        assert token.phonemes and token.phonemes.strip(), name + " has no pronunciation"
        raw = local_tts.kokoro_request({"Text": text}, opts)
        assert core.valid_wave(raw), name + " WAV is incomplete"
        (output / (name.lower() + ".wav")).write_bytes(raw)
        heard = transcribe(raw, "small.en")
        report["tests"].append(
            {
                "name": name,
                "text": text,
                "phonemes": token.phonemes,
                "validWave": True,
                "comparison": compare(text, heard, names=[name]),
            }
        )
        (output / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(name + ": pronunciation and WAV verified.", flush=True)
    print("Name regression trial completed. Existing Activity recordings were not changed.")


if __name__ == "__main__":
    main()
