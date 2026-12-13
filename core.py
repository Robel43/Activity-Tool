"""Local project storage and compatibility with Activity Studio desktop projects."""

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

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("ACTIVITY_DATA", BASE / "data")).resolve()
DATA.mkdir(parents=True, exist_ok=True)
for d in ("projects", "requests", "imports"):
    (DATA / d).mkdir(exist_ok=True)
LOCK = threading.RLock()
MAX_UPLOAD = 300 * 1024 * 1024
DEFAULTS = {
    "model": "gemini-3.8-flash-lite-tts",
    "voice": "Kore",
    "style": "Warm, clear and encouraging. Speak at a gentle, steady pace.",
    "delay": 15,
    "failover": True,
    "hostData": os.environ.get("ACTIVITY_HOST_DATA", ""),
    "engine": "gemini",
    "kokoroVoice": "af_sky",
    "kokoroSpeed": 0.95,
    "whisperModel": "small.en",
    "qaThreshold": 0.15,
    "autoPrepareImages": False,
    "autoQueueAudio": False,
    "autoDraftExport": False,
}


class UserError(Exception):
    pass


def save_project(
    pid, p, revision, source_token=None, bind_changed_scripts=False, *, editor_only=False
):
    root = project_dir(pid)
    with LOCK:
        meta = read_json(root / "meta.json")
        if revision != meta["revision"] or (
            source_token is not None and source_token != project_token(pid, editor_only=editor_only)
        ):
            raise UserError(
                "This Activity has a newer saved update. Review the update in this tab before saving your edits."
            )
        old = read_json(root / "activity.json")
        if old.get("Kind") == "audio":
            raise UserError("Use the audio map import to create another audio batch.")
        clean = parse_activity(json.dumps(p), bind_video=False)
        for key, script in clean.get("VideoScripts", {}).items():
            clean["VideoScripts"][key] = {
                **clean_script(script),
                "SourceFingerprint": (
                    story_signature(clean, key)
                    if bind_changed_scripts
                    and clean_script(script)
                    != {
                        k: v
                        for k, v in old.get("VideoScripts", {}).get(key, {}).items()
                        if k != "SourceFingerprint"
                    }
                    else old.get("VideoScripts", {}).get(key, {}).get("SourceFingerprint")
                ),
            }
        changed = content_hash(clean) != content_hash(old)
        if not changed:
            clean["Reviewed"] = bool(p.get("Reviewed"))
            clean["ReviewedFingerprint"] = content_hash(clean) if clean["Reviewed"] else None
        old_name, new_name = (old.get("Character"), clean.get("Character"))
        rename = (
            re.compile("(?<!\\w)" + re.escape(old_name) + "(?!\\w)")
            if old_name and new_name and (old_name != new_name)
            else None
        )

        def matches_after_rename(before, after):
            return before == after or rename.sub(lambda _: new_name, before) == after

        for i, s in enumerate(clean["Scenes"]):
            previous = old["Scenes"][i] if i < len(old["Scenes"]) else {}
            previous_hash = previous.get("ImageFingerprint")
            current_hash = image_prompt_hash(clean, s)
            image_exists = (root / "images" / s["ImageFile"]).is_file()
            if (
                rename
                and image_exists
                and (previous_hash == image_prompt_hash(old, previous))
                and matches_after_rename(
                    old.get("CharacterDescription", ""), clean.get("CharacterDescription", "")
                )
                and matches_after_rename(previous.get("ImagePrompt", ""), s.get("ImagePrompt", ""))
            ):
                previous_hash = current_hash
            s["ImageFingerprint"] = previous_hash
            s["ImageApproved"] = (
                bool(p["Scenes"][i].get("ImageApproved", previous.get("ImageApproved", False)))
                and image_exists
                and (previous_hash == current_hash)
            )
        atomic(root / "activity.json", clean)
        meta["revision"] += 1
        meta["updated"] = time.time()
        atomic(root / "meta.json", meta)
    return snapshot(pid, editor_only=editor_only)


def fingerprint(c, opts):
    return digest(
        (
            "verbatim-metadata-v2\n"
            + c["Text"]
            + "\n"
            + opts["model"]
            + "\n"
            + opts["voice"]
            + "\n"
            + opts["style"]
        ).encode()
    )


def audio_status(root, clip, opts):
    from audio_profiles import clip_fingerprint, directory, options

    opts = options(root, opts)
    audio_dir = directory(root, opts)
    file = audio_dir / clip["Name"]
    record = file.parent / ".progress" / (clip["Name"] + ".json")
    if not file.is_file() or not record.is_file():
        return "Missing"
    try:
        r = read_json(record)
        data = file.read_bytes()
        if not valid_wave(data) or digest(data) != r.get("AudioHash"):
            return "Needs updating"
        if clip.get("Parts"):
            if any(
                (
                    audio_status(root, p, opts) not in ("Ready", "Original recording")
                    for p in clip["Parts"]
                )
            ):
                return "Needs updating"
            return (
                "Ready"
                if r.get("PartHashes")
                == [digest((audio_dir / p["Name"]).read_bytes()) for p in clip["Parts"]]
                else "Needs updating"
            )
        if (
            opts.get("_profile", {}).get("engine") == "unknown"
            and opts.get("_keptTexts", {}).get(clip["Name"]) == clip["Text"]
        ):
            return "Original recording"
        if r.get("Fingerprint") == clip_fingerprint(clip, opts):
            return "Ready"
        if r.get("ImportedText") == clip["Text"]:
            return "Original recording"
        return "Needs updating"
    except (ValueError, OSError):
        return "Needs updating"


def snapshot(pid, *, editor_only=False):
    with LOCK:
        for _ in range(3):
            before = project_token(pid, editor_only=editor_only)
            result = _snapshot(pid, editor_only=editor_only)
            after = project_token(pid, editor_only=editor_only)
            if before == after:
                result["syncToken"] = after
                return result
        raise UserError(
            "This Activity is still being written. Studio will retry the update shortly."
        )


def _snapshot(pid, *, editor_only=False):
    import audio_profiles
    import audio_qa
    import batch_updates
    import pipeline

    with LOCK:
        root = project_dir(pid)
        p = read_json(root / "activity.json")
        meta = read_json(root / "meta.json")
        images = []
        for i, s in enumerate(p.get("Scenes", []), 1):
            exists = (root / "images" / f"scene_{i}.png").is_file()
            current = exists and s.get("ImageFingerprint") == image_prompt_hash(p, s)
            images.append(
                {
                    "exists": exists,
                    "current": current,
                    "approved": current and bool(s.get("ImageApproved")),
                }
            )
        videos = (
            {
                key: {
                    "present": bool(p.get("VideoScripts", {}).get(key)),
                    "current": p.get("VideoScripts", {}).get(key, {}).get("SourceFingerprint")
                    == story_signature(p, key),
                    "words": sum(
                        (
                            len(s["Speech"].split())
                            for s in p.get("VideoScripts", {}).get(key, {}).get("Scenes", [])
                        )
                    ),
                }
                for key in selected_levels(p)
            }
            if p.get("Kind") != "audio"
            else {}
        )
        editor = {
            "id": pid,
            "project": p,
            "revision": meta["revision"],
            "updated": meta["updated"],
            "images": images,
            "videos": videos,
        }
        if editor_only:
            return {**editor, "editorOnly": True, "checksPending": True}
        opts = settings()
        audio_profiles.adopt_legacy(root, p, opts)
        if p.get("Kind") != "audio":
            from wave_bundle import assemble

            assemble(root, p, opts)
        cs = [{**c, "Status": audio_status(root, c, opts)} for c in clips(p)]
        issues = []
        if p.get("Kind") != "audio":
            issues += validate(p)
            if meta.get("legacyBatch"):
                issues += batch_updates.spec_errors(pid, p)
            issues += video_issues(p)
            if not p.get("Reviewed") or p.get("ReviewedFingerprint") != content_hash(p):
                issues.append(
                    "Review and approve the current story, questions and six exercise stages."
                )
            for i, im in enumerate(images, 1):
                if not im["current"]:
                    issues.append(f"Scene {i}: import an image matching the current prompt.")
                elif not im["approved"]:
                    issues.append(f"Scene {i}: review and approve its image.")
        missing = sum((c["Status"] not in ("Ready", "Original recording") for c in cs))
        if missing:
            issues.append(f"{missing} WAV recordings need generating or updating.")
        return {
            **editor,
            "clips": cs,
            "issues": issues,
            "ready": not issues,
            "audioProfile": audio_profiles.status(root, p, opts),
            "audioQA": audio_qa.results(root, p, opts),
            "pipeline": pipeline.status(root),
        }


def put_image(pid, index, data):
    root = project_dir(pid)
    if len(data) > 32 * 1024 * 1024:
        raise UserError("Use an image smaller than 32 MB.")
    try:
        with Image.open(io.BytesIO(data)) as original:
            im = ImageOps.exif_transpose(original).convert("RGB")
            if im.width <= im.height or min(im.size) < 300:
                raise UserError("Use a landscape photograph at least 300 pixels tall.")
            if im.width * im.height > 24000000:
                im.thumbnail((6000, 4000))
            output = io.BytesIO()
            if (
                original.format == "PNG"
                and original.size == im.size
                and (not original.getexif().get(274))
            ):
                output.write(data)
            else:
                im.save(output, format="PNG")
    except (OSError, Image.DecompressionBombError):
        raise UserError("Choose a readable PNG or JPEG image.")
    with LOCK:
        p = read_json(root / "activity.json")
        if not 0 <= index < len(p.get("Scenes", [])):
            raise UserError("Choose a story scene.")
        file = root / "images" / f"scene_{index + 1}.png"
        if file.exists():
            backup = root / "history" / f"image-{index + 1}-{time.time_ns()}.png"
            backup.parent.mkdir(exist_ok=True)
            shutil.copy2(file, backup)
        from activity_history import capture

        capture(root)
        atomic(file, output.getvalue(), True)
        s = p["Scenes"][index]
        s["ImageFingerprint"] = image_prompt_hash(p, s)
        s["ImageApproved"] = False
        atomic(root / "activity.json", p)
        meta = read_json(root / "meta.json")
        meta["revision"] += 1
        meta["updated"] = time.time()
        atomic(root / "meta.json", meta)
    return snapshot(pid)


def review_image(pid, index, approved, revision, source_token, *, editor_only=False):
    """Bind an explicit human review to the currently displayed image and prompt."""
    root = project_dir(pid)
    with LOCK:
        meta = read_json(root / "meta.json")
        if (
            revision != meta["revision"]
            or not source_token
            or source_token != project_token(pid, editor_only=editor_only)
        ):
            raise UserError(
                "The Activity or image changed while you were reviewing it. Refresh the image, then review it again."
            )
        p = read_json(root / "activity.json")
        if not isinstance(index, int) or not 0 <= index < len(p.get("Scenes", [])):
            raise UserError("Choose a story scene.")
        image = root / "images" / f"scene_{index + 1}.png"
        if approved and (not image.is_file()):
            raise UserError("Upload this scene image before reviewing it.")
        scene = p["Scenes"][index]
        if approved:
            scene["ImageFingerprint"] = image_prompt_hash(p, scene)
        scene["ImageApproved"] = bool(approved)
        atomic(
            root / "history" / f"image-review-{time.time_ns()}.json",
            read_json(root / "activity.json"),
        )
        atomic(root / "activity.json", p)
        meta["revision"] += 1
        meta["updated"] = time.time()
        atomic(root / "meta.json", meta)
    return snapshot(pid, editor_only=editor_only)


def project_token(pid, *, editor_only=False):
    root = project_dir(pid)
    h = hashlib.sha256()
    h.update((root / "activity.json").read_bytes())
    if editor_only:
        meta = read_json(root / "meta.json")
        h.update(json.dumps([meta["revision"], meta["updated"]]).encode())
    else:
        h.update((root / "meta.json").read_bytes())
    folders = ["images"]
    if not editor_only:
        if (root / "qa.json").exists():
            h.update((root / "qa.json").read_bytes())
        from audio_profiles import directory

        active = directory(root).relative_to(root.resolve()).as_posix()
        folders.extend((active, active + "/.progress"))
    for folder in folders:
        path = root / folder
        if path.exists():
            for file in sorted(path.iterdir()):
                if not file.is_file() or file.suffix not in (".png", ".wav", ".json"):
                    continue
                stat = file.stat()
                h.update(f"{folder}/{file.name}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return h.hexdigest()


def schema_example():
    p = read_json(BASE / "templates/Sample.activity.json")
    p = {k: v for k, v in p.items() if k not in ("Reviewed", "ReviewedFingerprint")}
    for s in p["Scenes"]:
        for k in ("ImageFile", "ImageFingerprint", "ImageApproved"):
            s.pop(k, None)
    return p


def prepare_video(pid):
    p = read_json(project_dir(pid) / "activity.json")
    info = prepare_request({**p, "Scenes": len(p["Scenes"])}, preserve_character=True)
    root = DATA / "requests" / info["id"]
    r = read_json(root / "request.json")
    r.update(Mode="video", OriginProject=pid, RequireVideoScripts=True, SimpleExercise=False)
    atomic(root / "request.json", r)
    atomic(root / "snapshot.json", p)
    atomic(root / "results/activity.json", p)
    return request_info(info["id"])


def apply_video(pid, scripts):
    root = project_dir(pid)
    with LOCK:
        p = read_json(root / "activity.json")
        old = copy.deepcopy(p)
        p["VideoScripts"] = scripts
        errors = validate(p)
        from companion.video_format import video_errors

        errors += video_errors(p, required=True, require_opening=True)
        if errors:
            raise UserError("\n".join(dict.fromkeys(errors)))
        bind_scripts(p)
        p["Reviewed"] = False
        p["ReviewedFingerprint"] = None
        atomic(root / "history" / ("video-" + str(time.time_ns()) + ".json"), old)
        atomic(root / "activity.json", p)
        meta = read_json(root / "meta.json")
        meta["revision"] += 1
        meta["updated"] = time.time()
        atomic(root / "meta.json", meta)
    return snapshot(pid)


def import_video(pid, text):
    if not isinstance(text, str) or len(text) > 4000000:
        raise UserError("Paste a video JSON response under 4 MB.")
    try:
        text = text.strip().lstrip("\ufeff")
        data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except (ValueError, TypeError):
        raise UserError("Paste the complete video JSON response.")
    if not isinstance(data, dict):
        raise UserError("Paste a video JSON object.")
    current = read_json(project_dir(pid) / "activity.json")
    if "Scenes" in data and without_video(parse_activity(json.dumps(data))) != without_video(
        current
    ):
        raise UserError(
            "This response changed the story or other Activity content. Ask for a video-only correction."
        )
    return apply_video(pid, data.get("VideoScripts", data))


def confirm_video(pid, key, revision):
    root = project_dir(pid)
    with LOCK:
        p = read_json(root / "activity.json")
        meta = read_json(root / "meta.json")
        if revision != meta["revision"]:
            raise UserError("Reload this project before confirming the script.")
        if key not in selected_levels(p) or key not in p.get("VideoScripts", {}):
            raise UserError("Prepare this video script first.")
        p["VideoScripts"][key]["SourceFingerprint"] = story_signature(p, key)
        p["Reviewed"] = False
        p["ReviewedFingerprint"] = None
        atomic(root / "activity.json", p)
        meta["revision"] += 1
        meta["updated"] = time.time()
        atomic(root / "meta.json", meta)
    return snapshot(pid)


def folder_audit(data):
    with tempfile.TemporaryDirectory(dir=DATA / "imports") as temp:
        root = Path(temp)
        unzip(data, root)
        waves = {}
        refs = set()
        maps = {}
        conflicts = []
        html_count = 0
        dynamic = False
        for f in root.rglob("*"):
            if not f.is_file():
                continue
            if f.suffix.lower() == ".wav":
                waves.setdefault(f.name.lower(), []).append(f.relative_to(root).as_posix())
            if f.suffix.lower() in (".html", ".js"):
                html_count += f.suffix.lower() == ".html"
                text = f.read_text(encoding="utf-8-sig", errors="replace")
                refs.update(
                    (
                        x.lower()
                        for x in re.findall("([A-Za-z0-9][A-Za-z0-9_. -]*\\.wav)", text, re.I)
                    )
                )
                dynamic |= bool(re.search("\\.wav[\\'\"`].*?\\+|\\+.*?[\\'\"`]\\.wav", text))
            if f.suffix.lower() == ".txt":
                try:
                    for c in parse_map(f.read_text(encoding="utf-8-sig")):
                        key = c["Name"].lower()
                        if key in maps and maps[key] != c["Text"]:
                            conflicts.append(key + " has different spoken text in the maps.")
                        maps[key] = c["Text"]
                except (UserError, UnicodeError):
                    continue
        for name, paths in waves.items():
            if len(paths) > 1 and len({digest((root / p).read_bytes()) for p in paths}) > 1:
                conflicts.append(name + " has different audio files with the same name.")
        expected = refs | set(maps)
        return {
            "htmlFiles": html_count,
            "wavFiles": sum(map(len, waves.values())),
            "mappedClips": len(maps),
            "missing": sorted(expected - set(waves)),
            "unused": sorted(set(waves) - expected),
            "conflicts": sorted(set(conflicts)),
            "note": (
                "HTML may build filenames dynamically; compare these results with its audio map."
                if dynamic
                else "Static WAV references and readable TXT maps were compared. Review names assembled dynamically in JavaScript separately."
            ),
        }


def prepare_exercise(pid):
    p = read_json(project_dir(pid) / "activity.json")
    info = prepare_request({**p, "Scenes": len(p["Scenes"])}, preserve_character=True)
    root = DATA / "requests" / info["id"]
    r = read_json(root / "request.json")
    r.update(Mode="exercise", OriginProject=pid, RequireVideoScripts=False, SimpleExercise=True)
    import core
    from exercise_design import plan

    r["ExercisePlan"] = plan(core, p)
    atomic(root / "request.json", r)
    atomic(root / "snapshot.json", p)
    atomic(root / "results/activity.json", p)
    return request_info(info["id"])


def apply_exercise(pid, stages, revision=None):
    from companion.exercise_format import simple_errors

    root = project_dir(pid)
    with LOCK:
        old = read_json(root / "activity.json")
        meta = read_json(root / "meta.json")
        if revision is not None and revision != meta["revision"]:
            raise UserError("The Activity changed. Reload it before importing the exercise.")
        p = copy.deepcopy(old)
        p["Stages"] = stages
        errors = validate(p) + simple_errors(p)
        if errors:
            raise UserError("\n".join(dict.fromkeys(errors)))
        p["Reviewed"] = False
        p["ReviewedFingerprint"] = None
        atomic(root / "history" / ("exercise-" + str(time.time_ns()) + ".json"), old)
        atomic(root / "activity.json", p)
        meta["revision"] += 1
        meta["updated"] = time.time()
        atomic(root / "meta.json", meta)
    return snapshot(pid)


def import_exercise(pid, text, revision, request_id=None):
    from companion.exercise_format import without_exercise

    if not isinstance(text, str) or len(text) > 4000000:
        raise UserError("Paste exercise JSON under 4 MB.")
    try:
        data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except (TypeError, ValueError):
        raise UserError("Paste the complete exercise JSON response.")
    if not isinstance(data, dict):
        raise UserError("Paste an exercise JSON object.")
    current = read_json(project_dir(pid) / "activity.json")
    if "Scenes" in data and without_exercise(data) != without_exercise(current):
        raise UserError(
            "This response changed other Activity content. Ask for an exercise-only correction."
        )
    request_root = None
    if request_id:
        info = request_info(request_id)
        if info["brief"].get("Mode") != "exercise" or info["brief"].get("OriginProject") != pid:
            raise UserError("Choose the exercise request for this Activity.")
        request_root = DATA / "requests" / request_id
        from companion.exercise_format import variation_errors

        errors = variation_errors(
            {"Stages": data.get("Stages", [])}, info["brief"].get("ExercisePlan", {})
        )
        if errors:
            raise UserError("\n".join(errors))
    result = apply_exercise(pid, data.get("Stages"), revision)
    if request_root:
        atomic(request_root / "imported.json", {"id": pid, "via": "paste"})
    return result


from core_requests import (
    complete_request,
    import_edit,
    load_request,
    prepare_edit,
    prepare_images,
    prepare_request,
    request_example,
    request_info,
    request_pending,
)
from core_storage import (
    atomic,
    create_project,
    digest,
    import_zip,
    list_projects,
    project_dir,
    read_json,
    save_settings,
    settings,
    unzip,
)
from core_validation import (
    audio_map,
    clips,
    content_hash,
    image_prompt_hash,
    parse_activity,
    parse_map,
    valid_wave,
)
