"""Portable unfinished projects. No credentials, models or executable requests."""

import hashlib
import json
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

import core

MAX_UPLOAD = 2 * 1024**3
MAX_EXPANDED = 4 * 1024**3
OPTIONS = {"engine", "model", "voice", "style", "kokoroVoice", "kokoroSpeed"}
IMPORT_LOCK = threading.Lock()


def allowed(name):
    parts = PurePosixPath(name).parts
    if name in ("activity.json", "meta.json", "qa.json"):
        return True
    if len(parts) == 2 and parts[0] == "videos":
        return bool(re.fullmatch("[a-f0-9]{32}\\.(mp4|json)", parts[1]))
    if len(parts) == 2 and parts[0] == "images":
        return bool(re.fullmatch("scene_[1-6]\\.(png|jpg|jpeg|webp)", parts[1]))
    if len(parts) == 2 and parts[0] == "history":
        return bool(re.fullmatch("[A-Za-z0-9_.-]+\\.json", parts[1]))
    if parts and parts[0] == "audio":
        return all(
            (re.fullmatch("[A-Za-z0-9_. -]+", p) and p not in (".", "..") for p in parts[1:])
        ) and Path(name).suffix.lower() in (".wav", ".json")
    if len(parts) == 3 and parts[0] == ".reviews" and re.fullmatch("[a-f0-9]{32}", parts[1]):
        return parts[2] == "review.json" or bool(
            re.fullmatch("reference_[a-f0-9]{12}\\.png", parts[2])
        )
    return False


def audio_meta(saved):
    if not isinstance(saved, dict):
        raise core.UserError("The saved voice profile is invalid.")
    result = {k: saved[k] for k in ("profile", "path", "scriptTexts") if k in saved}
    path = result.get("path", "audio")
    if (
        not isinstance(path, str)
        or not re.fullmatch("audio(?:/[A-Za-z0-9_. -]+)*", path)
        or any((p in (".", "..") for p in PurePosixPath(path).parts))
    ):
        raise core.UserError("A voice profile points outside this project.")
    result["options"] = {k: v for k, v in saved.get("options", {}).items() if k in OPTIONS}
    return result


def clean_meta(meta):
    result = {k: meta[k] for k in ("revision", "created", "updated") if k in meta}
    for key in ("activeAudio", "pendingAudio"):
        if key in meta:
            result[key] = audio_meta(meta[key])
    return result


def clean_review(record):
    result = {
        k: record[k]
        for k in (
            "id",
            "issues",
            "areas",
            "redesign",
            "created",
            "updated",
            "attachments",
            "revision",
            "changes",
            "notes",
        )
        if k in record
    }
    result["attachments"] = [
        {"file": a["file"], "name": str(a.get("name", "Screenshot"))[:160]}
        for a in record.get("attachments", [])
        if isinstance(a, dict)
        and isinstance(a.get("file"), str)
        and re.fullmatch("reference_[a-f0-9]{12}\\.png", a["file"])
    ]
    result["status"] = (
        record.get("status") if record.get("status") in ("Updated", "No changes") else "Draft"
    )
    return result


def download(transfer_id):
    if not isinstance(transfer_id, str) or not re.fullmatch("[a-f0-9]{32}", transfer_id):
        raise core.UserError("Choose a prepared transfer.")
    path = core.DATA / "transfers" / transfer_id / "activity-projects.studio.zip"
    if not path.is_file():
        raise core.UserError("Prepare the transfer again.")
    return path


def export_projects(ids):
    if (
        not isinstance(ids, list)
        or not ids
        or len(ids) > 100
        or any((not isinstance(p, str) for p in ids))
        or (len(set(ids)) != len(ids))
    ):
        raise core.UserError("Select between one and 100 activities.")
    roots = [core.project_dir(p) for p in ids]
    import audio_engine

    if any(((audio_engine.public_job(p) or {}).get("running") for p in ids)):
        raise core.UserError(
            "Pause audio after its current recording before transferring these activities."
        )
    transfer_id = uuid.uuid4().hex
    out = core.DATA / "transfers" / transfer_id
    out.mkdir(parents=True)
    path = out / "activity-projects.studio.zip"
    manifest = {
        "Format": "ActivityStudioProjectTransfer",
        "Version": 1,
        "created": time.time(),
        "projects": [],
        "files": {},
    }
    total = 0
    try:
        with zipfile.ZipFile(
            path, "w", zipfile.ZIP_DEFLATED, compresslevel=5, allowZip64=True
        ) as z:
            for pid, root in zip(ids, roots):
                token = core.project_token(pid, editor_only=True)
                p = core.read_json(root / "activity.json")
                manifest["projects"].append({"id": pid, "Title": p["Title"]})
                for file in sorted(root.rglob("*")):
                    if not file.is_file():
                        continue
                    rel = file.relative_to(root).as_posix()
                    if not allowed(rel):
                        continue
                    if not file.resolve().is_relative_to(root.resolve()):
                        raise core.UserError("A project contains an external linked file.")
                    if len(manifest["files"]) >= 100000:
                        raise core.UserError("Select fewer activities for one transfer.")
                    name = "projects/" + pid + "/" + rel
                    raw = None
                    if rel == "meta.json":
                        raw = json.dumps(clean_meta(core.read_json(file))).encode()
                    elif rel.endswith("/review.json"):
                        raw = json.dumps(clean_review(core.read_json(file))).encode()
                    h = hashlib.sha256()
                    size = 0
                    with z.open(name, "w", force_zip64=True) as target:
                        if raw is not None:
                            target.write(raw)
                            h.update(raw)
                            size = len(raw)
                        else:
                            with file.open("rb") as source:
                                for chunk in iter(lambda: source.read(1024**2), b""):
                                    target.write(chunk)
                                    h.update(chunk)
                                    size += len(chunk)
                                    if total + size > MAX_EXPANDED:
                                        raise core.UserError(
                                            "Select fewer activities; this transfer exceeds 4 GB."
                                        )
                    total += size
                    manifest["files"][name] = {"size": size, "sha256": h.hexdigest()}
                if core.project_token(pid, editor_only=True) != token:
                    raise core.UserError(
                        "An activity changed during the transfer. Prepare it again after saving."
                    )
            z.writestr("transfer.json", json.dumps(manifest))
        if path.stat().st_size > MAX_UPLOAD:
            raise core.UserError("Select fewer activities; this ZIP exceeds 2 GB.")
        return {
            "id": transfer_id,
            "url": "/api/transfers/download/" + transfer_id,
            "count": len(ids),
            "bytes": path.stat().st_size,
        }
    except Exception:
        path.unlink(missing_ok=True)
        raise


def import_projects(archive):
    path = Path(archive)
    if path.stat().st_size > MAX_UPLOAD:
        raise core.UserError("Choose a project transfer ZIP smaller than 2 GB.")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024**2), b""):
            h.update(chunk)
    receipt = core.DATA / "transfers/receipts" / (h.hexdigest() + ".json")
    with IMPORT_LOCK:
        if receipt.is_file():
            record = core.read_json(receipt)
            if all(
                (
                    (core.DATA / "projects" / p["id"] / "activity.json").is_file()
                    for p in record["projects"]
                )
            ):
                return {**record, "alreadyImported": True}
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise core.UserError("Choose a valid Activity Studio project transfer ZIP.") from None
        created = []
        try:
            with z, tempfile.TemporaryDirectory(dir=core.DATA / "imports") as temporary:
                infos = z.infolist()
                names = [i.filename for i in infos]
                if len(infos) > 100001 or sum((i.file_size for i in infos)) > MAX_EXPANDED:
                    raise core.UserError("This transfer is too large.")
                if len(set((n.casefold() for n in names))) != len(names):
                    raise core.UserError("The transfer has duplicate filenames.")
                if (
                    "transfer.json" not in names
                    or z.getinfo("transfer.json").file_size > 16 * 1024**2
                ):
                    raise core.UserError(
                        "Choose an Activity Studio project transfer, not a learner export."
                    )
                manifest = json.loads(z.read("transfer.json"))
                if (
                    manifest.get("Format") != "ActivityStudioProjectTransfer"
                    or manifest.get("Version") != 1
                ):
                    raise core.UserError("This project transfer format is unsupported.")
                projects = manifest.get("projects", [])
                files = manifest.get("files", {})
                if (
                    not isinstance(projects, list)
                    or not 1 <= len(projects) <= 100
                    or (not isinstance(files, dict))
                    or (set(names) != set(files) | {"transfer.json"})
                ):
                    raise core.UserError("The transfer manifest is incomplete.")
                ids = [p.get("id") for p in projects]
                if any(
                    (not isinstance(p, str) or not re.fullmatch("[a-f0-9]{32}", p) for p in ids)
                ) or len(set(ids)) != len(ids):
                    raise core.UserError("The project identities are invalid.")
                staging = Path(temporary)
                for info in infos:
                    name = info.filename
                    if name == "transfer.json":
                        continue
                    parts = PurePosixPath(name).parts
                    if (
                        len(parts) < 3
                        or parts[0] != "projects"
                        or parts[1] not in ids
                        or ("\\" in name)
                        or (not allowed("/".join(parts[2:])))
                        or (info.external_attr >> 16 & 61440 == 40960)
                    ):
                        raise core.UserError("The transfer contains an unsafe or unsupported file.")
                    if name.endswith(".json") and info.file_size > 8 * 1024**2:
                        raise core.UserError("A project metadata file is too large.")
                    target = (staging / name).resolve()
                    if not target.is_relative_to(staging.resolve()):
                        raise core.UserError("The transfer contains an unsafe path.")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    digest = hashlib.sha256()
                    size = 0
                    with z.open(info) as source, target.open("wb") as output:
                        for chunk in iter(lambda: source.read(1024**2), b""):
                            output.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
                    if files[name] != {"size": size, "sha256": digest.hexdigest()}:
                        raise core.UserError(
                            "A transfer file is damaged or changed. Export the project again."
                        )
                prepared = []
                for source_id in ids:
                    base = staging / "projects" / source_id
                    p = core.read_json(base / "activity.json")
                    if p.get("Kind") == "audio":
                        core.parse_map(core.audio_map(p))
                    else:
                        errors = core.validate(p)
                        if errors:
                            raise core.UserError(
                                "An activity definition is incomplete: " + "; ".join(errors[:2])
                            )
                    meta = clean_meta(core.read_json(base / "meta.json"))
                    pid = uuid.uuid4().hex
                    meta.update(
                        revision=1,
                        updated=time.time(),
                        transfer={"sourceId": source_id, "imported": time.time()},
                    )
                    core.atomic(base / "meta.json", meta)
                    for review in (base / ".reviews").glob("*/review.json"):
                        record = clean_review(core.read_json(review))
                        record["pid"] = pid
                        core.atomic(review, record)
                    for video in (base / "videos").glob("*.json"):
                        record = core.read_json(video)
                        record["projectId"] = pid
                        if record.get("status") != "Ready":
                            record["status"] = "Needs attention"
                            record["message"] = (
                                "This unfinished video job belongs to the original PC. Its activity content was transferred."
                            )
                        core.atomic(video, record)
                    prepared.append((pid, base))
                with core.LOCK:
                    for pid, base in prepared:
                        base.rename(core.DATA / "projects" / pid)
                        created.append(pid)
                result = {
                    "projects": [
                        {
                            "id": pid,
                            "Title": core.read_json(core.DATA / "projects" / pid / "activity.json")[
                                "Title"
                            ],
                        }
                        for pid in created
                    ],
                    "alreadyImported": False,
                    "message": "Imported as separate editable copies. Running jobs and account credentials are not transferred.",
                }
                core.atomic(receipt, result)
                return result
        except Exception:
            for pid in created:
                target = (core.DATA / "projects" / pid).resolve()
                if target.exists() and target.is_relative_to((core.DATA / "projects").resolve()):
                    shutil.rmtree(target)
            raise
