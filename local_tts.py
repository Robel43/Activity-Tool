"""Optional CPU Kokoro synthesis; loading never initiates model downloads."""

import importlib.util
import os
import re
import threading
from pathlib import Path

import performance_metrics

_LOCK = threading.RLock()
_PIPELINES = {}


def model_dir():
    """Return the persisted model directory."""
    import core

    return core.DATA / "models/kokoro"


def availability():
    """Report optional dependency and model availability without importing torch."""
    from tools.voice_audition import catalog

    root = model_dir()
    voices = catalog(root)
    installed = importlib.util.find_spec("kokoro") is not None
    files = all(((root / f).is_file() for f in ("config.json", "kokoro-v1_0.pth")))
    return {
        "available": installed and files and bool(voices),
        "voices": sorted(voices, key=lambda v: (v["id"] != "af_sky", v["id"])),
        "message": (
            "Local voice ready"
            if installed and files and voices
            else "Local voice not installed. Install optional AI packages and download models first."
        ),
    }


def chunks(text):
    """Split at sentence boundaries and bound unusually long sentences."""
    result = []
    for sentence in re.split("(?<=[.!?])\\s+", text.strip()):
        words = sentence.split()
        result.extend((" ".join(words[i : i + 65]) for i in range(0, len(words), 65)))
    return result


@performance_metrics.timed("audio.synthesis", engine="Kokoro")
def kokoro_request(clip, opts, key=None):
    """Synthesize PCM16 mono 24 kHz WAV with the selected local voice."""
    import audio_profiles
    import core
    from tools.voice_audition import make_pipeline, pcm_wave
    from wave_bundle import concatenate

    root = model_dir()
    if not availability()["available"]:
        raise core.UserError(availability()["message"])
    voice = opts["kokoroVoice"]
    if voice not in {v["id"] for v in availability()["voices"]}:
        raise core.UserError("The selected local voice is not installed.")
    try:
        with _LOCK:
            cache_key = str(root.resolve()) + audio_profiles.model_version()
            if cache_key not in _PIPELINES:
                pipeline = make_pipeline(root)
                _PIPELINES.clear()
                _PIPELINES[cache_key] = pipeline
            pipeline = _PIPELINES[cache_key]
            parts = []
            for text in chunks(clip["Text"]):
                for _, _, audio in pipeline(
                    text, voice=str(root / "voices" / (voice + ".pt")), speed=opts["kokoroSpeed"]
                ):
                    parts.append(pcm_wave(audio.tolist()))
            raw, _ = concatenate(parts, gap=0.15)
        if not core.valid_wave(raw):
            raise core.UserError("Local voice returned an incomplete recording.")
        return raw
    except (ImportError, OSError, RuntimeError) as error:
        raise core.UserError(
            "Local voice could not run. Check installed packages, espeak-ng and downloaded models."
        ) from error
