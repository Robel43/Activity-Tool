"""Immutable content/image snapshots and revision-checked educator rollback."""

import contextlib
import copy
import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

STATE = threading.local()


def is_suspended():
    return getattr(STATE, "suspended", False)


@contextlib.contextmanager
def suspend_capture():
    previous = is_suspended()
    STATE.suspended = True
    try:
        yield
    finally:
        STATE.suspended = previous


def capture(root):
    import core

    root = Path(root)
    project = core.read_json(root / "activity.json")
    images = {}
    assets = root / "versions" / "assets"
    for image in (root / "images").glob("scene_*.png"):
        if image.is_symlink():
            continue
        digest = core.digest(image.read_bytes())
        dest = assets / (digest + ".png")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy2(image, dest)
        images[image.name] = digest
    token = core.digest(json.dumps([project, images], sort_keys=True).encode())
    folder = root / "versions"
    latest = folder / "latest.json"
    if latest.exists() and core.read_json(latest).get("token") == token:
        return
    record = {
        "id": uuid.uuid4().hex,
        "saved": time.time(),
        "project": project,
        "images": images,
        "token": token,
    }
    core.atomic(folder / (record["id"] + ".json"), record)
    core.atomic(latest, {"token": token})


def listing(pid):
    import core

    root = core.project_dir(pid)
    rows = []
    for file in (root / "versions").glob("*.json"):
        if not re.fullmatch("[a-f0-9]{32}\\.json", file.name):
            continue
        record = core.read_json(file)
        rows.append(
            {
                "id": record["id"],
                "saved": record["saved"],
                "title": record["project"]["Title"],
                "images": len(record["images"]),
            }
        )
    return sorted(rows, key=lambda r: r["saved"], reverse=True)


@suspend_capture()
def restore(pid, version, revision, source_token):
    import core

    if not re.fullmatch("[a-f0-9]{32}", str(version)):
        raise core.UserError("Choose a saved version.")
    with core.LOCK:
        root = core.project_dir(pid)
        if revision != core.read_json(root / "meta.json")[
            "revision"
        ] or source_token != core.project_token(pid):
            raise core.UserError("This activity changed. Reload before restoring a version.")
        file = root / "versions" / (version + ".json")
        if not file.is_file():
            raise core.UserError("That saved version is not available.")
        record = core.read_json(file)
        project = copy.deepcopy(record["project"])
        project["Reviewed"] = False
        project["ReviewedFingerprint"] = None
        for scene in project.get("Scenes", []):
            scene["ImageApproved"] = False
        for name, digest in record["images"].items():
            if not re.fullmatch("scene_[1-6]\\.png", name) or not re.fullmatch(
                "[A-F0-9]{64}", digest
            ):
                raise core.UserError("This saved version has invalid image references.")
            asset = root / "versions/assets" / (digest + ".png")
            if not asset.is_file() or core.digest(asset.read_bytes()) != digest:
                raise core.UserError("An image in this saved version is missing or damaged.")
        capture(root)
        if project.get("Kind") == "audio":
            core.atomic(root / "activity.json", project)
            meta = core.read_json(root / "meta.json")
            meta.update(revision=meta["revision"] + 1, updated=time.time())
            core.atomic(root / "meta.json", meta)
        else:
            core.save_project(pid, project, revision, source_token)
        for image in (root / "images").glob("scene_*.png"):
            image.unlink()
        for name, digest in record["images"].items():
            shutil.copy2(root / "versions/assets" / (digest + ".png"), root / "images" / name)
        project = core.read_json(root / "activity.json")
        for scene in project.get("Scenes", []):
            scene["ImageApproved"] = False
            scene["ImageFingerprint"] = core.image_prompt_hash(project, scene)
        core.atomic(root / "activity.json", project)
        return core.snapshot(pid)
