"""Audio profile identity, active-set resolution and crash-safe replacement sets."""

import copy
import json
import re
import shutil
import time
from pathlib import Path


def model_version():
    """Identify provisioned model weights without importing optional libraries."""
    import core

    file = core.DATA / "models/kokoro/model-info.json"
    return core.read_json(file)["id"] if file.exists() else "hexgrad/Kokoro-82M-v1.0"


def local_overrides(value):
    """Validate the small public option set saved with a local-only batch job."""
    import core

    if (
        not isinstance(value, dict)
        or set(value) != {"engine", "kokoroVoice", "kokoroSpeed"}
        or value["engine"] != "kokoro"
    ):
        raise core.UserError("Choose a Kokoro voice for this update batch.")
    if not isinstance(value["kokoroVoice"], str) or not re.fullmatch(
        "af_[a-z]+", value["kokoroVoice"]
    ):
        raise core.UserError("Choose an installed Kokoro voice.")
    speed = value["kokoroSpeed"]
    if isinstance(speed, bool) or not isinstance(speed, (float, int)) or (not 0.7 <= speed <= 1.3):
        raise core.UserError("Use a voice speed from 0.7 to 1.3.")
    return dict(value)


def profile(opts):
    """Describe one stable engine/voice configuration without credentials."""
    import core

    if opts.get("engine", "gemini") == "kokoro":
        return {
            "engine": "kokoro",
            "voice": opts["kokoroVoice"],
            "speed": float(opts["kokoroSpeed"]),
            "modelVersion": model_version(),
        }
    return {
        "engine": "gemini",
        "voice": opts["voice"],
        "speed": 1.0,
        "modelVersion": opts["model"],
        "styleHash": core.digest(opts["style"].encode()),
    }


def identity(value):
    """Return a filesystem-safe stable identifier for a voice profile."""
    import core

    return core.digest(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())[
        :24
    ].lower()


def directory(root, opts=None):
    """Resolve only an explicitly staged set or the Activity's active pointer."""
    import core

    if opts and opts.get("_audioDir"):
        return Path(opts["_audioDir"])
    meta = core.read_json(root / "meta.json") if (root / "meta.json").exists() else {}
    relative = meta.get("activeAudio", {}).get("path", "audio")
    path = (root / relative).resolve()
    if not path.is_relative_to((root / "audio").resolve()):
        raise core.UserError("The active audio location is invalid.")
    return path


def options(root, opts):
    """Use the active voice when inspecting a committed set, irrespective of global defaults."""
    import core

    if opts.get("_audioDir"):
        return opts
    meta = core.read_json(root / "meta.json") if (root / "meta.json").exists() else {}
    active = meta.get("activeAudio", {})
    if active:
        return {
            **opts,
            **active.get("options", {}),
            "_profile": active.get("profile"),
            "_keptTexts": active.get("scriptTexts", {}),
        }
    if (root / "activity.json").exists():
        if opts.get("_inferredRoot") != str(root):
            opts["_legacyProfile"] = infer(root, core.read_json(root / "activity.json"), opts)
            opts["_inferredRoot"] = str(root)
        inferred = opts["_legacyProfile"]
        if inferred and inferred.get("engine") == "unknown":
            return {**opts, "_profile": inferred}
        if inferred and inferred.get("engine") == "gemini":
            return {**opts, "engine": "gemini", "_profile": inferred}
    return opts


def clip_fingerprint(clip, opts):
    """Keep the legacy Gemini hash unchanged and namespace local audio hashes."""
    import core

    if opts.get("engine", "gemini") == "gemini":
        return core.fingerprint(clip, opts)
    return core.digest(
        (
            "kokoro-audio-v2-pronunciation\n"
            + clip["Text"]
            + "\n"
            + identity(opts.get("_profile") or profile(opts))
        ).encode()
    )


def infer(root, project, opts):
    """Infer Gemini only when every existing leaf recording has matching provenance."""
    import core

    files = list((root / "audio").glob("*.wav"))
    if not files:
        return None
    known = {c["Name"]: c for c in core.clips(project)}
    gemini = {**opts, "engine": "gemini"}
    expected_profile = identity(profile(gemini))
    historical = None
    for file in files:
        clip = known.get(file.name)
        record = file.parent / ".progress" / (file.name + ".json")
        if not clip or not record.exists():
            return {"engine": "unknown"}
        data = core.read_json(record)
        if not core.valid_wave(file.read_bytes()) or data.get("AudioHash") != core.digest(
            file.read_bytes()
        ):
            return {"engine": "unknown"}
        if clip.get("Parts"):
            if data.get("Fingerprint") == core.fingerprint(clip, gemini):
                continue
            if data.get("PartHashes") != [
                core.digest((file.parent / p["Name"]).read_bytes())
                for p in clip["Parts"]
                if (file.parent / p["Name"]).exists()
            ]:
                return {"engine": "unknown"}
        elif data.get("Profile"):
            if data["Profile"] != expected_profile:
                return {"engine": "unknown"}
        elif data.get("Fingerprint") != core.fingerprint(clip, gemini):
            if historical is None:
                historical = {}
                for source in (root / "history").glob("*.json"):
                    try:
                        for old in core.clips(core.read_json(source)):
                            if not old.get("Parts"):
                                historical.setdefault(old["Name"], set()).add(
                                    core.fingerprint(old, gemini)
                                )
                    except (OSError, ValueError, TypeError, KeyError):
                        continue
            if data.get("Fingerprint") not in historical.get(clip["Name"], set()):
                return {"engine": "unknown"}
    return profile(gemini)


def status(root, project, opts):
    """Expose active and pending profiles without modifying legacy projects."""
    import core

    meta = core.read_json(root / "meta.json")
    active = meta.get("activeAudio", {}).get("profile") or infer(root, project, opts)
    desired = profile(opts)
    return {
        "active": active,
        "desired": desired,
        "differs": bool(active and active != desired),
        "unknown": bool(active and active.get("engine") == "unknown"),
        "pending": meta.get("pendingAudio", {}).get("profile"),
        "desiredId": identity(desired),
    }


def prepare(root, project, opts, replace=False):
    """Bind an ordinary job or resume a confirmed complete replacement."""
    import core

    root = root.resolve()
    with core.LOCK:
        meta = core.read_json(root / "meta.json")
        state = status(root, project, opts)
        wanted = state["desired"]
        saved = {
            k: opts[k]
            for k in ("engine", "model", "voice", "style", "kokoroVoice", "kokoroSpeed")
            if k in opts
        }
        pending = meta.get("pendingAudio")
        if replace or (pending and pending["profile"] == wanted):
            key = identity(wanted)
            path = (
                root / pending["path"]
                if pending and pending["profile"] == wanted
                else root / "audio/.pending" / (key + "-" + str(time.time_ns()))
            )
            committed = root / "audio/.sets" / path.name
            if committed.exists() and (not path.exists()):
                path = committed
            path.mkdir(parents=True, exist_ok=True)
            (path / ".progress").mkdir(exist_ok=True)
            meta["pendingAudio"] = {
                "profile": wanted,
                "options": saved,
                "path": path.relative_to(root).as_posix(),
            }
            core.atomic(root / "meta.json", meta)
            return {**opts, "_audioDir": str(path), "_replacement": True, "_profile": wanted}
        if state["differs"] or state["unknown"]:
            raise core.UserError(
                "This Activity uses another or unknown voice profile. Keep its audio as-is, or confirm Regenerate all audio with this voice."
            )
        if not meta.get("activeAudio"):
            meta["activeAudio"] = {"profile": wanted, "options": saved, "path": "audio"}
            core.atomic(root / "meta.json", meta)
        return opts


def activate(root, project, opts):
    """Validate a complete set before one atomic metadata pointer commit."""
    import core

    if not opts.get("_replacement"):
        return
    root = root.resolve()
    with core.LOCK:
        pending_dir = directory(root, opts)
        for clip in core.clips(project):
            if core.audio_status(root, clip, opts) != "Ready":
                raise core.UserError(
                    "The replacement set is incomplete. Your previous audio remains active."
                )
        meta = core.read_json(root / "meta.json")
        pending = meta.get("pendingAudio")
        if not pending or pending["profile"] != profile(opts):
            raise core.UserError("The pending voice changed. Previous audio remains active.")
        old = directory(root)
        archive_name = pending.get("archivePath")
        if not archive_name:
            archive_name = "audio/.history/set-" + str(time.time_ns())
            pending["archivePath"] = archive_name
            meta["pendingAudio"] = pending
            core.atomic(root / "meta.json", meta)
        history = (root / archive_name).resolve()
        if not history.is_relative_to((root / "audio/.history").resolve()):
            raise core.UserError("The audio backup location is invalid.")
        history.mkdir(parents=True, exist_ok=True)
        for file in old.glob("*.wav"):
            shutil.copy2(file, history / file.name)
        if (old / ".progress").exists():
            shutil.copytree(old / ".progress", history / ".progress", dirs_exist_ok=True)
        core.atomic(
            history / "audio-profile.json",
            meta.get("activeAudio", {"profile": {"engine": "unknown"}}),
        )
        target = root / "audio/.sets" / pending_dir.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if pending_dir != target:
            if target.exists():
                target = target.with_name(target.name + "-" + str(time.time_ns()))
            pending_dir.rename(target)
        meta["activeAudio"] = {**pending, "path": target.relative_to(root).as_posix()}
        meta.pop("pendingAudio", None)
        core.atomic(root / "meta.json", meta)
        for file in [*old.glob("*.wav"), *(old / ".progress").glob("*.json")]:
            try:
                file.unlink()
            except OSError:
                pass


def keep_existing(pid):
    """Explicitly retain unknown-provenance recordings read-only for listening review."""
    import core

    root = core.project_dir(pid)
    with core.LOCK:
        project = core.read_json(root / "activity.json")
        meta = core.read_json(root / "meta.json")
        if not status(root, project, core.settings())["unknown"]:
            raise core.UserError("This Activity already has a known voice profile.")
        meta["activeAudio"] = {
            "profile": {"engine": "unknown"},
            "options": {},
            "path": directory(root).relative_to(root.resolve()).as_posix(),
            "scriptTexts": {c["Name"]: c["Text"] for c in core.clips(project)},
        }
        core.atomic(root / "meta.json", meta)
    return core.snapshot(pid)


def confirm_legacy_voice(pid, expected_profile):
    """Bind an explicitly declared original Gemini voice without rewriting WAVs."""
    import audio_engine
    import core

    root = core.project_dir(pid)
    with audio_engine.MUTEX, core.LOCK:
        if any((job.get("running") for job in audio_engine.JOBS.values())):
            raise core.UserError("Pause audio generation before confirming an original voice.")
        opts = core.settings()
        wanted = profile(opts)
        if wanted["engine"] != "gemini" or expected_profile != identity(wanted):
            raise core.UserError(
                "Audio preferences changed. Review the original Gemini voice and confirm again."
            )
        project = core.read_json(root / "activity.json")
        meta = core.read_json(root / "meta.json")
        if meta.get("pendingAudio"):
            raise core.UserError(
                "A complete voice replacement is already in progress. Finish that replacement first."
            )
        if not status(root, project, opts)["unknown"]:
            raise core.UserError(
                "This Activity already has an identified voice. Use its saved voice or confirm a complete replacement."
            )
        audio_dir = directory(root)
        for record in (audio_dir / ".progress").glob("*.json"):
            original = core.read_json(record).get("Profile")
            if original and original != expected_profile:
                raise core.UserError(
                    "These recordings include another saved voice profile. Use a complete voice replacement."
                )
        core.atomic(root / "history" / ("voice-profile-" + str(time.time_ns()) + ".json"), meta)
        saved = {
            k: opts[k]
            for k in ("engine", "model", "voice", "style", "kokoroVoice", "kokoroSpeed")
            if k in opts
        }
        meta["activeAudio"] = {
            "profile": wanted,
            "options": saved,
            "path": audio_dir.relative_to(root.resolve()).as_posix(),
            "legacyVoiceConfirmed": True,
        }
        core.atomic(root / "meta.json", meta)
    return core.snapshot(pid)


def adopt_legacy(root, project, opts):
    """Persist a verified legacy Gemini identity before later clip updates."""
    import core

    with core.LOCK:
        meta = core.read_json(root / "meta.json")
        if meta.get("activeAudio"):
            return
        inferred = infer(root, project, opts)
        if inferred and inferred.get("engine") == "gemini":
            saved = {
                k: opts[k]
                for k in ("model", "voice", "style", "kokoroVoice", "kokoroSpeed")
                if k in opts
            }
            saved["engine"] = "gemini"
            meta["activeAudio"] = {"profile": inferred, "options": saved, "path": "audio"}
            core.atomic(root / "meta.json", meta)
