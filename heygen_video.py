"""Explicit, per-activity HeyGen jobs. Credentials stay with the host Codex CLI."""

import hashlib
import json
import re
import shutil
import time
import uuid

from PIL import Image, ImageOps

import core
from companion.video_format import selected_levels, story_signature, video_errors


def presets():
    path = core.DATA / "heygen/templates.json"
    raw = core.read_json(path) if path.is_file() else {"templates": []}
    valid = []
    for row in raw.get("templates", [])[:20]:
        if not isinstance(row, dict):
            continue
        if (
            re.fullmatch(r"[a-f0-9]{32}", str(row.get("templateId", "")))
            and len(row.get("sceneIds", [])) == 5
            and all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(s)) for s in row["sceneIds"])
            and len(set(row.get("sceneIds", []))) == 5
            and isinstance(row.get("name"), str)
            and 1 <= len(row["name"]) <= 60
            and len(row.get("variables", [])) == 10
            and len(set(row.get("variables", []))) == 10
            and {f"narration_{i:02}" for i in range(1, 6)} <= set(row["variables"])
            and all(
                re.fullmatch(r"(?:narration_0[1-5]|scene_0[2-4]_image_0[1-5])", v)
                for v in row["variables"]
            )
        ):
            valid.append(row)
    return valid


def signature(pid, level):
    root = core.project_dir(pid)
    project = core.read_json(root / "activity.json")
    images = []
    for i in range(1, len(project.get("Scenes", [])) + 1):
        path = root / "images" / f"scene_{i}.png"
        images.append(hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
    raw = json.dumps(
        [project["Title"], project["Levels"], project.get("VideoScripts", {}).get(level), images],
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def job_path(pid, rid):
    if not re.fullmatch(r"[a-f0-9]{32}", str(rid)):
        raise core.UserError("Choose a video job.")
    return core.project_dir(pid) / "videos" / (rid + ".json")


def jobs(pid):
    import runner_status

    rows = []
    source = {}
    for file in (core.project_dir(pid) / "videos").glob("*.json"):
        row = core.read_json(file)
        if row.get("projectId") != pid or row.get("id") != file.stem:
            continue
        level = row["level"]
        if level not in source:
            source[level] = signature(pid, level)
        row["current"] = source[level] == row.get("sourceSignature")
        row["canResume"] = (core.DATA / "requests" / row["id"] / "request.json").is_file()
        row["runner"] = runner_status.info(core.DATA / "requests" / row["id"])
        state = row["runner"].get("state")
        if row.get("status") != "Ready" and state in ("Queued", "Running", "Failed", "Usage limit"):
            row["status"] = "Needs attention" if state in ("Failed", "Usage limit") else state
            row["message"] = row["runner"].get("reason", row.get("message", ""))
        receipt = core.DATA / "requests" / row["id"] / "results/remote.json"
        if receipt.is_file():
            remote = core.read_json(receipt)
            row["remoteVideoId"] = remote.get("video_id", "")
            row["remoteStatus"] = remote.get("status", "")
        if row.get("status") == "Ready":
            row["url"] = f"/api/projects/{pid}/heygen/{row['id']}/video"
        rows.append(row)
    return sorted(rows, key=lambda row: row["created"], reverse=True)


def _visual(root, refs, dest):
    """Keep every referenced story image visible, including six-scene stories."""
    images = []
    for index in refs:
        with Image.open(root / "images" / f"scene_{index}.png") as image:
            images.append(image.convert("RGB"))
    if len(images) == 1:
        images[0].save(dest, "PNG", optimize=True)
        return
    canvas = Image.new("RGB", (1200, 800), "white")
    height = 800 // len(images)
    for i, image in enumerate(images):
        tile = ImageOps.contain(image, (1200, height))
        canvas.paste(tile, ((1200 - tile.width) // 2, i * height + (height - tile.height) // 2))
    canvas.save(dest, "PNG", optimize=True)


def prepare(pid, body):
    import runner_status

    with core.LOCK:
        root = core.project_dir(pid)
        p = core.read_json(root / "activity.json")
        level = body.get("level")
        preset = next((r for r in presets() if r["templateId"] == body.get("templateId")), None)
        if level not in selected_levels(p) or preset is None:
            raise core.UserError("Choose an available video level and HeyGen template.")
        script = p.get("VideoScripts", {}).get(level, {})
        selected = {
            **p,
            "Levels": "Lower Level" if level == "LowerLevel" else "Level 1",
            "VideoScripts": {level: script},
        }
        errors = video_errors(selected, required=True)
        if errors or script.get("SourceFingerprint") != story_signature(p, level):
            raise core.UserError("Review and confirm the current video script before generating.")
        for i, scene in enumerate(p.get("Scenes", []), 1):
            if not (root / "images" / f"scene_{i}.png").is_file() or not scene.get("ImageApproved"):
                raise core.UserError("Approve all current story images before generating a video.")
            if scene.get("ImageFingerprint") != core.image_prompt_hash(p, scene):
                raise core.UserError("A story image is outdated. Update and approve it first.")
        source = signature(pid, level)
        for prior in jobs(pid):
            if (
                prior.get("sourceSignature") == source
                and prior.get("templateId") == preset["templateId"]
            ):
                return prior  # A retried click must not buy a duplicate render.
        rid = uuid.uuid4().hex
        folder = core.DATA / "requests" / rid
        (folder / "assets").mkdir(parents=True)
        (folder / "results").mkdir()
        variables, assets = {}, []
        for i, scene in enumerate(script["Scenes"], 1):
            variables[f"narration_{i:02}"] = {"type": "text", "content": scene["Speech"]}
            slots = sorted(v for v in preset["variables"] if v.startswith(f"scene_{i:02}_image_"))
            refs = scene.get("StoryScenes", [])
            if not slots:
                continue
            if not refs or any(
                not isinstance(n, int) or not 1 <= n <= len(p["Scenes"]) for n in refs
            ):
                raise core.UserError("Map each teaching scene to the story images it covers.")
            groups = [
                refs[j * len(refs) // len(slots) : (j + 1) * len(refs) // len(slots)] or [refs[-1]]
                for j in range(len(slots))
            ]
            for name, group in zip(slots, groups):
                filename = name + ".png"
                path = folder / "assets" / filename
                _visual(root, group, path)
                assets.append(
                    {
                        "filename": filename,
                        "size": path.stat().st_size,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "content_type": "image/png",
                        "storyScenes": group,
                    }
                )
                variables[name] = {"type": "image", "filename": filename, "fit": "contain"}
        plan = {
            "id": rid,
            "projectId": pid,
            "level": level,
            "templateId": preset["templateId"],
            "templateName": preset["name"],
            "sceneIds": preset["sceneIds"],
            "variables": variables,
            "assets": assets,
            "title": p["Title"] + " - " + level + " [Studio " + rid[:12] + "]",
            "sourceSignature": source,
            "created": time.time(),
            "status": "Queued",
        }
        trusted = core.DATA / "heygen/jobs" / (rid + ".json")
        core.atomic(trusted, plan)
        core.atomic(folder / "plan.json", plan)
        core.atomic(
            folder / "request.json",
            {
                "Mode": "heygen-render",
                "RequestId": rid,
                "OriginProject": pid,
                "Title": p["Title"],
                "Levels": p["Levels"],
            },
        )
        shutil.copy2(core.BASE / "companion/heygen-render.md", folder / "VIDEO-GENERATION.md")
        core.atomic(job_path(pid, rid), plan)
        runner_status.enqueue(rid)
        return next(row for row in jobs(pid) if row["id"] == rid)


def resume(pid, rid):
    import runner_status

    row = core.read_json(job_path(pid, rid))
    if row.get("projectId") != pid or row.get("status") == "Ready":
        raise core.UserError("Choose an unfinished video job.")
    runner_status.enqueue(rid)
    return {"id": rid, "status": "Queued"}


def video_file(pid, rid):
    row = core.read_json(job_path(pid, rid))
    path = core.project_dir(pid) / "videos" / (rid + ".mp4")
    if row.get("status") != "Ready" or not path.is_file():
        raise core.UserError("This video is not ready yet.")
    return path


def export_videos(pid, folder):
    copied = set()
    for row in jobs(pid):
        if row.get("status") != "Ready" or not row["current"] or row["level"] in copied:
            continue
        target = folder / ("Lower Level" if row["level"] == "LowerLevel" else "Level 1")
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(video_file(pid, row["id"]), target / "Presenter video.mp4")
        copied.add(row["level"])
