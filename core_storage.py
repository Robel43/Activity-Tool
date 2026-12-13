"""Storage operations; core.py retains the public API."""

import copy
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import wave
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image, ImageOps

import core
from companion.validate_activity import CATEGORIES, content_only, validate
from companion.video_format import (
    bind_scripts,
    clean_script,
    selected_levels,
    story_signature,
    video_issues,
    without_video,
)
from game_rules import distraction_text, instruction_text, story_feedback


def digest(data):
    return hashlib.sha256(data).hexdigest().upper()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def atomic(path, value, binary=False):
    path = Path(path)
    if path.name == "activity.json" and path.parent.parent.name == "projects" and path.is_file():
        from activity_history import capture, is_suspended

        if not is_suspended():
            capture(path.parent)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        if binary:
            temp.write_bytes(value)
        else:
            temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def settings():
    return {
        **core.DEFAULTS,
        **(
            core.read_json(core.DATA / "settings.json")
            if (core.DATA / "settings.json").exists()
            else {}
        ),
    }


def save_settings(value):
    result = core.settings()
    for k in core.DEFAULTS:
        if k in value:
            result[k] = value[k]
    if not isinstance(result["delay"], (int, float)) or not 0 <= result["delay"] <= 300:
        raise core.UserError("Use a request delay from 0 to 300 seconds.")
    if not re.fullmatch("[A-Za-z0-9._-]{1,100}", result["model"]):
        raise core.UserError("Enter a valid Google speech model name.")
    if not re.fullmatch("[A-Za-z0-9_-]{1,40}", result["voice"]):
        raise core.UserError("Enter a valid voice name.")
    if len(result["style"]) > 1500 or len(result["hostData"]) > 1000:
        raise core.UserError("The settings text is too long.")
    if result["engine"] not in ("gemini", "kokoro"):
        raise core.UserError("Choose Gemini or Kokoro.")
    if (
        not isinstance(result["kokoroSpeed"], (int, float))
        or isinstance(result["kokoroSpeed"], bool)
        or (not 0.7 <= result["kokoroSpeed"] <= 1.3)
    ):
        raise core.UserError("Use a local voice speed from 0.7 to 1.3.")
    if not isinstance(result["kokoroVoice"], str) or not re.fullmatch(
        "af_[a-z]+", result["kokoroVoice"]
    ):
        raise core.UserError("Choose a valid installed American female voice.")
    if (
        not isinstance(result["qaThreshold"], (int, float))
        or isinstance(result["qaThreshold"], bool)
        or (not 0 <= result["qaThreshold"] <= 1)
    ):
        raise core.UserError("Use a QA threshold from 0 to 1.")
    if not isinstance(result["whisperModel"], str) or not re.fullmatch(
        "[A-Za-z0-9._-]{1,80}", result["whisperModel"]
    ):
        raise core.UserError("Choose a supported Whisper model id.")
    if any(
        (
            type(result[k]) is not bool
            for k in ("autoPrepareImages", "autoQueueAudio", "autoDraftExport")
        )
    ):
        raise core.UserError("Choose on or off for each automatic step.")
    core.atomic(core.DATA / "settings.json", result)
    return result


def project_dir(pid):
    if not re.fullmatch("[a-f0-9]{32}", pid):
        raise core.UserError("Choose a valid project.")
    root = core.DATA / "projects" / pid
    if not (root / "activity.json").is_file():
        raise core.UserError("This project could not be found.")
    return root


def create_project(p):
    pid = uuid.uuid4().hex
    root = core.DATA / "projects" / pid
    root.mkdir()
    (root / "images").mkdir()
    (root / "audio/.progress").mkdir(parents=True)
    core.atomic(root / "activity.json", p)
    core.atomic(root / "meta.json", {"revision": 1, "updated": time.time(), "created": time.time()})
    return pid


def list_projects():
    result = []
    for root in (core.DATA / "projects").iterdir():
        if not (root / "activity.json").is_file():
            continue
        try:
            p = core.read_json(root / "activity.json")
            m = core.read_json(root / "meta.json")
            result.append(
                {
                    "id": root.name,
                    "Title": p["Title"],
                    "Category": p.get("Category", "Audio batch"),
                    "Levels": p.get("Levels", "Audio only"),
                    "sceneCount": len(p.get("Scenes", [])),
                    "hasImage": (root / "images/scene_1.png").is_file(),
                    "updated": m["updated"],
                    "kind": p.get("Kind", "activity"),
                }
            )
        except (ValueError, OSError):
            continue
    return sorted(result, key=lambda p: p["updated"], reverse=True)


def unzip(data, dest):
    try:
        z = zipfile.ZipFile(data if isinstance(data, Path) else io.BytesIO(data))
    except zipfile.BadZipFile:
        raise core.UserError("Choose a valid ZIP archive.")
    with z:
        entries = z.infolist()
        if len(entries) > 3000 or sum((e.file_size for e in entries)) > 700 * 1024 * 1024:
            raise core.UserError("This ZIP is too large. Import one Activity at a time.")
        seen = set()
        for e in entries:
            name = e.filename.replace("\\", "/")
            parts = PurePosixPath(name).parts
            if (
                name.startswith("/")
                or ":" in name
                or ".." in parts
                or (e.external_attr >> 16 & 61440 == 40960)
                or ("\x00" in name)
            ):
                raise core.UserError("The ZIP contains an unsafe path or linked file.")
            if name.lower() in seen:
                raise core.UserError("The ZIP contains duplicate filenames.")
            seen.add(name.lower())
        for e in entries:
            target = dest / PurePosixPath(e.filename.replace("\\", "/"))
            if e.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(e) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)


def import_zip(data):
    with tempfile.TemporaryDirectory(dir=core.DATA / "imports") as temp:
        root = Path(temp)
        core.unzip(data, root)
        candidates = sorted(root.rglob("activity.json"), key=lambda x: len(x.parts))
        if not candidates:
            raise core.UserError(
                "The ZIP needs an activity.json file. You can also import a JSON response directly."
            )
        if len([f for f in candidates if len(f.parts) == len(candidates[0].parts)]) > 1:
            raise core.UserError(
                "This ZIP contains several Activities. Import one project folder or export ZIP at a time."
            )
        candidate = candidates[0]
        p = core.parse_activity(candidate.read_text(encoding="utf-8-sig"))
        pid = core.create_project(p)
        try:
            dest = core.project_dir(pid)
            base = candidate.parent
            for i in range(len(p["Scenes"])):
                choices = []
                for directory in (base / "images", base / "assets/images", base):
                    if directory.is_dir():
                        choices += [
                            f
                            for f in directory.iterdir()
                            if f.is_file()
                            and re.fullmatch(
                                "scene[_ -]?0?" + str(i + 1) + "\\.(png|jpe?g)", f.name, re.I
                            )
                        ]
                if len(choices) > 1:
                    raise core.UserError(
                        f"There is more than one image for scene {i + 1}. Keep one image per scene."
                    )
                file = next((f for f in choices if f.is_file()), None)
                if file:
                    core.put_image(pid, i, file.read_bytes())
            mapfile = base / "audio-text-map.txt"
            mapping = (
                {
                    c["Name"]: c["Text"]
                    for c in core.parse_map(mapfile.read_text(encoding="utf-8-sig"))
                }
                if mapfile.is_file()
                else {}
            )
            for c in core.clips(p):
                file = base / "audio" / c["Name"]
                record = file.parent / ".progress" / (c["Name"] + ".json")
                if not file.is_file() or mapping.get(c["Name"]) != c["Text"]:
                    continue
                raw = file.read_bytes()
                if not core.valid_wave(raw):
                    continue
                if record.is_file() and core.read_json(record).get("AudioHash") != core.digest(raw):
                    continue
                core.atomic(dest / "audio" / c["Name"], raw, True)
                core.atomic(
                    dest / "audio/.progress" / (c["Name"] + ".json"),
                    {
                        "AudioHash": core.digest(raw),
                        "ImportedText": c["Text"],
                        "Source": "Imported recording",
                    },
                )
            return core.snapshot(pid)
        except Exception:
            shutil.rmtree(core.project_dir(pid))
            raise
