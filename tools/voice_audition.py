"""Compare installed Kokoro voices without importing or changing Studio."""

import argparse
import html
import io
import json
import os
import re
import struct
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SAMPLES = {
    "story": "Daniel puts his shopping list in his bag before leaving home.",
    "question": "What should Daniel take? A, his shopping list. B, a broken cup. C, a wet towel.",
    "instruction": "Put each item in the correct place.",
    "details": "Amelia saves 30 dollars. Do not share your password. Her bus leaves at 9:15.",
}


def catalog(model_dir):
    """Read available local voice weights and publisher grades, when supplied."""
    grades = {}
    file = model_dir / "VOICES.md"
    if file.exists():
        for line in file.read_text(encoding="utf-8").splitlines():
            cells = [cell.strip().strip("`") for cell in line.strip("|").split("|")]
            if len(cells) >= 5 and re.fullmatch(r"af_[a-z]+", cells[0]):
                grades[cells[0]] = cells[4]
    return [
        {"id": p.stem, "grade": grades.get(p.stem, "Not supplied")}
        for p in sorted((model_dir / "voices").glob("af_*.pt"))
    ]


def pcm_wave(audio):
    """Encode floating-point mono samples as portable PCM16 WAV."""
    data = b"".join(
        struct.pack("<h", max(-32768, min(32767, round(float(x) * 32767)))) for x in audio
    )
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(24000)
        target.writeframes(data)
    return output.getvalue()


def make_pipeline(model_dir):
    """Load explicit local model files; never download implicitly."""
    from kokoro_pronunciation import configure_pronunciation, prepare_runtime

    prepare_runtime(model_dir)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import importlib.util

    if importlib.util.find_spec("en_core_web_sm") is None:
        raise RuntimeError(
            "English phonemizer model is missing. Install en_core_web_sm before offline use."
        )
    from kokoro import KModel, KPipeline

    model = (
        KModel(
            repo_id="hexgrad/Kokoro-82M",
            config=str(model_dir / "config.json"),
            model=str(model_dir / "kokoro-v1_0.pth"),
        )
        .to("cpu")
        .eval()
    )
    return configure_pronunciation(
        KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", model=model, device="cpu")
    )


def audition(data, model_dir, synth=None):
    """Write comparable clips and an accessible, grouped audio audition page."""
    voices = catalog(model_dir)
    if not voices:
        raise RuntimeError(
            "No installed American female voice weights. Download the models and voices first."
        )
    rank = ["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D", "F"]
    ranked = sorted(voices, key=lambda v: rank.index(v["grade"]) if v["grade"] in rank else 99)
    top = [v["id"] for v in ranked[:2]]
    selected = [v for v in voices if v["id"] in set(["af_sky"] + top)]
    if not any(v["id"] == "af_sky" for v in selected):
        print("Sky (af_sky) is not installed; no substitute is silently selected.")
    if synth is None:
        pipeline = make_pipeline(model_dir)

        def synth(text, voice, speed):
            samples = []
            for _, _, audio in pipeline(
                text, voice=str(model_dir / "voices" / (voice + ".pt")), speed=speed
            ):
                samples.extend(audio.tolist())
            return pcm_wave(samples)

    output = data / "voice-audition"
    output.mkdir(parents=True, exist_ok=True)
    sections = []
    report = []
    for name, text in SAMPLES.items():
        players = []
        for voice in selected:
            for speed in [0.9, 0.95, 1.0] if voice["id"] in top else [0.95]:
                start = time.perf_counter()
                raw = synth(text, voice["id"], speed)
                elapsed = time.perf_counter() - start
                with wave.open(io.BytesIO(raw)) as w:
                    seconds = w.getnframes() / w.getframerate()
                filename = f'{name}-{voice["id"]}-{speed}.wav'
                (output / filename).write_bytes(raw)
                rate = seconds / max(elapsed, 0.000001)
                label = voice["id"][3:].title() + " (American Female)"
                players.append(
                    f'<article><h3>{html.escape(label)}</h3><p>Grade: {html.escape(voice["grade"])} · Speed {speed}</p><audio controls preload="none" src="{filename}"></audio><p>{rate:.2f} seconds of audio per compute second</p></article>'
                )
                report.append(
                    {
                        "clip": name,
                        "voice": voice["id"],
                        "speed": speed,
                        "audioSeconds": seconds,
                        "computeSeconds": elapsed,
                    }
                )
        sections.append(
            "<section><h2>"
            + name.title()
            + "</h2><p>"
            + html.escape(text)
            + '</p><div class="players">'
            + "".join(players)
            + "</div></section>"
        )
    page = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Voice audition</title><style>body{font:18px/1.6 system-ui;max-width:1200px;margin:auto;padding:24px;background:#f6f8f6;color:#173e42}.players{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:20px}article{background:white;padding:18px;border:1px solid #cad8d0;border-radius:14px}audio{width:100%}section{margin:40px 0}</style><h1>Compare narration voices</h1><p>Listen for clear words, numbers and negation. Publisher grades describe training data; your listening review decides suitability.</p>'
        + "".join(sections)
        + "</html>"
    )
    (output / "index.html").write_text(page, encoding="utf-8")
    (output / "timings.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    total_audio = sum(r["audioSeconds"] for r in report)
    total_compute = sum(r["computeSeconds"] for r in report)
    print(f"{total_audio / max(total_compute, .000001):.2f} seconds of audio per compute second")
    print(output / "index.html")
    return report


def main():
    """Run the standalone voice audition with explicitly installed assets."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("ACTIVITY_DATA", "data")))
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args()
    try:
        audition(args.data, args.model_dir or args.data / "models/kokoro")
    except (ImportError, OSError, RuntimeError) as error:
        parser.exit(
            1,
            f"Voice audition could not run: {error}\nInstall Kokoro and download its local model/voices first.\n",
        )


if __name__ == "__main__":
    main()
