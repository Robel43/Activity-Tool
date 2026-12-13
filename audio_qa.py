"""Advisory local transcription checks keyed by real audio and expected text."""

import hashlib
import importlib.util
import json
import re
import threading
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

JOBS = {}
_LOCK = threading.RLock()
_MODELS = {}
_SMALL = dict(
    zip(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
        range(20),
    )
)
_TENS = dict(
    zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10))
)


def normalize(text):
    """Normalize speech spelling while retaining negation and numeric meaning."""
    text = text.lower().replace("’", "'")
    for source, target in {
        "don't": "do not",
        "doesn't": "does not",
        "didn't": "did not",
        "can't": "can not",
        "cannot": "can not",
        "won't": "will not",
        "isn't": "is not",
        "aren't": "are not",
        "shouldn't": "should not",
        "it's": "it is",
        "let's": "let us",
        "he's": "he is",
        "she's": "she is",
        "i'm": "i am",
    }.items():
        text = text.replace(source, target)
    text = re.sub("\\bus\\s+dollars?\\b|\\busd\\b", "dollars", text)
    text = re.sub("\\$(\\d[\\d,.]*)", "\\1 dollars", text)
    text = re.sub("£(\\d[\\d,.]*)", "\\1 pounds", text)
    text = re.sub("€(\\d[\\d,.]*)", "\\1 euros", text)
    text = re.sub("(?<=\\d),(?=\\d{3}\\b)", "", text)
    tokens = re.findall("\\d+(?:\\.\\d+)?|[a-z]+", text.replace("-", " "))
    result = []
    index = 0
    while index < len(tokens):
        word = tokens[index]
        if word in _SMALL or word in _TENS:
            value = _SMALL.get(word, _TENS.get(word))
            index += 1
            if (
                word in _TENS
                and index < len(tokens)
                and (tokens[index] in _SMALL)
                and (_SMALL[tokens[index]] < 10)
            ):
                value += _SMALL[tokens[index]]
                index += 1
            if index < len(tokens) and tokens[index] == "hundred":
                value *= 100
                index += 1
                if index < len(tokens) and tokens[index] == "and":
                    index += 1
                if index < len(tokens) and tokens[index] in {**_SMALL, **_TENS}:
                    first = tokens[index]
                    value += _SMALL.get(first, _TENS.get(first))
                    index += 1
                    if (
                        first in _TENS
                        and index < len(tokens)
                        and (tokens[index] in _SMALL)
                        and (_SMALL[tokens[index]] < 10)
                    ):
                        value += _SMALL[tokens[index]]
                        index += 1
            result.append(str(value))
            continue
        if re.fullmatch("\\d+(?:\\.\\d+)?", word):
            word = format(Decimal(word).normalize(), "f")
        result.append({"dollar": "dollars", "pound": "pounds", "euro": "euros"}.get(word, word))
        index += 1
    return result


def word_error_rate(expected, heard):
    """Compute token-level Levenshtein distance divided by expected length."""
    previous = list(range(len(heard) + 1))
    for i, source in enumerate(expected, 1):
        current = [i]
        for j, target in enumerate(heard, 1):
            current.append(
                min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (source != target))
            )
        previous = current
    return previous[-1] / max(1, len(expected))


def compare(expected, heard, names=(), threshold=0.15, short_limit=8):
    """Flag listening review, using critical tokens independently of clip length."""
    want, actual = (normalize(expected), normalize(heard))
    important = {"not", "no", "never", "dollars", "pounds", "euros"} | {
        part for name in names for part in normalize(name)
    }
    critical = lambda words: Counter(
        (w for w in words if w in important or re.fullmatch("\\d+(?:\\.\\d+)?", w))
    )
    reasons = []
    if critical(want) != critical(actual):
        reasons.append("Listen for names, negation, numbers or amounts.")
    error = word_error_rate(want, actual)
    if len(want) < short_limit:
        if want != actual:
            reasons.append("Short wording differs; listen to confirm.")
    elif error > threshold:
        reasons.append("The transcription differs from the script; listen to confirm.")
    return {
        "status": "Listen to this clip" if reasons else "Matches",
        "wer": round(error, 4),
        "reasons": reasons,
        "expected": expected,
        "heard": heard,
    }


def result_key(raw, text, model):
    """Invalidate on any actual audio, exact script or ASR model identity change."""
    return hashlib.sha256(
        raw + b"\x00" + hashlib.sha256(text.encode()).digest() + b"\x00" + model.encode()
    ).hexdigest()


def availability():
    """Expose optional-package status without loading a model or downloading."""
    return importlib.util.find_spec("faster_whisper") is not None


def transcribe(raw, model_id):
    """Run a cached CPU/int8 model using existing local weights only."""
    import io

    import core

    if not availability():
        raise core.UserError(
            "Local audio checking is not installed. Install optional AI packages and download models."
        )
    from faster_whisper import WhisperModel

    with _LOCK:
        key = (str(core.DATA), model_id)
        if key not in _MODELS:
            try:
                _MODELS[key] = WhisperModel(
                    model_id,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(core.DATA / "models/whisper"),
                    local_files_only=True,
                )
            except (OSError, RuntimeError, ValueError) as error:
                raise core.UserError(
                    "The selected Whisper model is not downloaded. Run the explicit model downloader first."
                ) from error
        segments, _ = _MODELS[key].transcribe(io.BytesIO(raw), beam_size=5)
        return " ".join((segment.text.strip() for segment in segments))


def names(project):
    """Collect explicit character names without treating every capital as a person."""
    result = [project.get("Character", "")]
    result += re.findall("\\b([A-Z][a-z]{2,}) is\\b", project.get("CharacterDescription", ""))
    return [name for name in result if name and name not in {"This", "There", "The", "He", "She"}]


def plain_speech(clip):
    """Exclude explicit non-speech cues rather than trying to transcribe tones."""
    return (
        clip.get("Kind") not in ("tone", "cue")
        and bool(clip.get("Text", "").strip())
        and (not re.fullmatch("\\s*[\\[<].*[\\]>]\\s*", clip["Text"]))
    )


def load_results(root):
    """Treat missing or damaged advisory metadata as unchecked audio."""
    import core

    try:
        data = core.read_json(root / "qa.json")
        if isinstance(data, dict) and isinstance(data.get("results"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "results": {}}


def results(root, project, opts):
    """Return only current advisory results; stale entries become Not checked."""
    import core
    from audio_profiles import directory

    if not (root / "qa.json").exists():
        return {c["Name"]: {"status": "Not checked"} for c in core.clips(project)}
    saved = load_results(root)["results"]
    current = {}
    model = opts.get("whisperModel", "small.en")
    for clip in core.clips(project):
        file = directory(root) / clip["Name"]
        prior = saved.get(clip["Name"], {})
        if not isinstance(prior, dict):
            prior = {}
        valid = file.exists() and core.audio_status(root, clip, opts) in (
            "Ready",
            "Original recording",
        )
        key = (
            result_key(
                file.read_bytes(),
                clip["Text"],
                model + "|qa-v1|" + str(opts.get("qaThreshold", 0.15)),
            )
            if valid
            else None
        )
        current[clip["Name"]] = (
            prior if key and key == prior.get("key") else {"status": "Not checked"}
        )
    return current


def check(root, project, opts, transcriber=transcribe, pause=None, progress=None):
    """Check ready leaf clips, deriving combined-clip results from their parts."""
    import core
    from audio_profiles import directory

    model = opts.get("whisperModel", "small.en")
    saved = load_results(root)
    current = results(root, project, opts)
    clips = core.clips(project)
    checked = 0
    for clip in clips:
        if pause and pause.is_set():
            break
        if core.audio_status(root, clip, opts) not in (
            "Ready",
            "Original recording",
        ) or not plain_speech(clip):
            checked += 1
            continue
        raw = (directory(root) / clip["Name"]).read_bytes()
        key = result_key(raw, clip["Text"], model + "|qa-v1|" + str(opts.get("qaThreshold", 0.15)))
        if current[clip["Name"]].get("key") == key:
            checked += 1
            continue
        if clip.get("Parts"):
            parts = [current[p["Name"]] for p in clip["Parts"]]
            if any((p["status"] == "Not checked" for p in parts)):
                checked += 1
                continue
            flagged = any((p["status"] == "Listen to this clip" for p in parts))
            row = {
                "status": "Listen to this clip" if flagged else "Matches",
                "expected": clip["Text"],
                "heard": " ".join((p.get("heard", "") for p in parts)),
                "reasons": ["Listen to the flagged question/choice parts."] if flagged else [],
            }
        else:
            heard = transcriber(raw, model)
            row = compare(clip["Text"], heard, names(project), opts.get("qaThreshold", 0.15))
        row.update(key=key, model=model, time=time.time())
        current[clip["Name"]] = row
        saved["results"][clip["Name"]] = row
        with core.LOCK:
            core.atomic(root / "qa.json", saved)
        checked += 1
        if progress:
            progress(checked, len(clips), clip["Name"])
    return results(root, project, opts)


def public_job(pid):
    """Expose background progress without worker internals."""
    with _LOCK:
        return {k: v for k, v in JOBS.get(pid, {}).items() if not k.startswith("_")}


def start(pid, transcriber=transcribe):
    """Start or resume one advisory check, using injectable offline transcription."""
    import core

    root = core.project_dir(pid)
    if transcriber is transcribe and (not availability()):
        raise core.UserError(
            "Local audio checking is not installed. Install optional AI packages and download models."
        )
    with _LOCK:
        if any((j.get("running") for j in JOBS.values())):
            raise core.UserError("Pause the current audio check before starting another.")
        pause = threading.Event()
        job = {
            "running": True,
            "state": "Checking",
            "completed": 0,
            "total": 0,
            "clip": "",
            "_pause": pause,
        }
        JOBS[pid] = job

    def work():
        try:
            project = core.read_json(root / "activity.json")

            def progress(done, total, name):
                with _LOCK:
                    job.update(completed=done, total=total, clip=name)

            check(root, project, core.settings(), transcriber, pause, progress)
            if not pause.is_set():
                progress(len(core.clips(project)), len(core.clips(project)), "Done")
            with _LOCK:
                job.update(state="Paused" if pause.is_set() else "Complete", running=False)
        except Exception as error:
            with _LOCK:
                job.update(
                    state="Needs attention",
                    running=False,
                    message=(
                        str(error)
                        if isinstance(error, core.UserError)
                        else "Audio checking could not finish. Recordings were kept."
                    ),
                )

    thread = threading.Thread(target=work, daemon=True)
    job["_thread"] = thread
    thread.start()
    return public_job(pid)


def pause(pid):
    """Pause after the current transcription and retain completed results."""
    with _LOCK:
        if pid in JOBS:
            JOBS[pid]["_pause"].set()
    return public_job(pid)


def flagged(pid):
    """Select current flagged leaf recordings only, never unrelated ready clips."""
    import core

    root = core.project_dir(pid)
    project = core.read_json(root / "activity.json")
    rows = results(root, project, core.settings())
    return [
        c["Name"]
        for c in core.clips(project)
        if not c.get("Parts") and rows[c["Name"]]["status"] == "Listen to this clip"
    ]
