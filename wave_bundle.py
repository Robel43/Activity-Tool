"""Combine question/choice WAVs with sample-accurate timing; no speech service."""

import array
import io
import sys
import wave


def resample(data, source, target):
    if source == target:
        return data
    values = array.array("h")
    values.frombytes(data)
    if sys.byteorder != "little":
        values.byteswap()
    output = array.array("h")
    for i in range(round(len(values) * target / source)):
        pos = i * source / target
        left = min(int(pos), len(values) - 1)
        right = min(left + 1, len(values) - 1)
        output.append(round(values[left] + (values[right] - values[left]) * (pos - left)))
    if sys.byteorder != "little":
        output.byteswap()
    return output.tobytes()


def concatenate(parts, gap=0.2):
    output = io.BytesIO()
    cues = []
    rate = None
    position = 0
    with wave.open(output, "wb") as target:
        for index, data in enumerate(parts):
            with wave.open(io.BytesIO(data)) as source:
                if source.getnchannels() != 1 or source.getsampwidth() != 2:
                    raise ValueError("Use mono 16-bit WAV recordings.")
                if rate is None:
                    rate = source.getframerate()
                    target.setnchannels(1)
                    target.setsampwidth(2)
                    target.setframerate(rate)
                raw = resample(source.readframes(source.getnframes()), source.getframerate(), rate)
            if index:
                silence = round(rate * gap)
                target.writeframesraw(b"\x00\x00" * silence)
                position += silence
            start = position / rate
            target.writeframesraw(raw)
            position += len(raw) // 2
            cues.append({"part": index, "start": start, "end": position / rate})
    return (output.getvalue(), cues)


def assemble(root, project, opts):
    from audio_profiles import directory, options
    from core import atomic, audio_status, clips, digest, read_json

    opts = options(root, opts)
    audio_dir = directory(root, opts)
    if opts.get("_profile", {}).get("engine") == "unknown":
        return
    for clip in clips(project):
        if not clip.get("Parts"):
            continue
        if any(
            (
                audio_status(root, p, opts) not in ("Ready", "Original recording")
                for p in clip["Parts"]
            )
        ):
            continue
        parts = [(audio_dir / p["Name"]).read_bytes() for p in clip["Parts"]]
        hashes = [digest(p) for p in parts]
        record = audio_dir / ".progress" / (clip["Name"] + ".json")
        file = audio_dir / clip["Name"]
        if record.exists() and file.exists():
            old = read_json(record)
            if old.get("PartHashes") == hashes and old.get("AudioHash") == digest(
                file.read_bytes()
            ):
                continue
        raw, cues = concatenate(parts)
        atomic(file, raw, True)
        atomic(
            record,
            {
                "AudioHash": digest(raw),
                "PartHashes": hashes,
                "Cues": cues,
                "Source": "Combined question and choices",
            },
        )
