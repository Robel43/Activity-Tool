"""Saved issue reports, screenshot evidence and scoped companion corrections."""

import copy
import io
import json
import re
import shutil
import time
import uuid
from pathlib import Path

from PIL import Image, ImageOps

import core
from companion.review_format import AREAS, differences, normalize, review_errors


def folder(pid, rid):
    root = core.project_dir(pid)
    if not re.fullmatch("[a-f0-9]{32}", rid):
        raise core.UserError("Choose a saved review.")
    path = root / ".reviews" / rid
    if not (path / "review.json").is_file():
        raise core.UserError("This review could not be found.")
    return path


def info(pid, rid):
    path = folder(pid, rid)
    record = core.read_json(path / "review.json")
    if record.get("requestId"):
        request = core.request_info(record["requestId"])
        record["request"] = request
    if record.get("requestId") and record.get("status") in ("Queued", "Running", "With Codex"):
        import runner_status

        status = runner_status.info(core.DATA / "requests" / record["requestId"])
        record["runner"] = status
        if status.get("state") == "Running":
            record["status"] = "Running"
        elif status.get("state") in ("Failed", "Usage limit"):
            record["status"] = "Needs attention"
            record["error"] = status.get("reason")
    return record


def listing(pid):
    path = core.project_dir(pid) / ".reviews"
    if not path.exists():
        return []
    rows = []
    for item in path.iterdir():
        if (item / "review.json").is_file():
            r = core.read_json(item / "review.json")
            rows.append(
                {
                    k: r.get(k)
                    for k in ("id", "pid", "issues", "areas", "status", "updated", "requestId")
                }
            )
    return sorted(rows, key=lambda r: r["updated"], reverse=True)[:40]


def save(pid, body, rid=None):
    core.project_dir(pid)
    issues = body.get("issues", "")
    areas = body.get("areas", [])
    if not isinstance(issues, str) or len(issues) > 10000:
        raise core.UserError("Describe the issues in up to 10,000 characters.")
    if not isinstance(areas, list) or any((x not in AREAS for x in areas)):
        raise core.UserError("Choose the sections allowed to change.")
    with core.LOCK:
        if rid:
            path = folder(pid, rid)
            record = core.read_json(path / "review.json")
            if record["status"] != "Draft":
                raise core.UserError(
                    "This review has been sent. Start a new review for more changes."
                )
            if body.get("revision") != record["revision"]:
                raise core.UserError("This review changed in another tab. Reload it before saving.")
        else:
            rid = uuid.uuid4().hex
            path = core.project_dir(pid) / ".reviews" / rid
            path.mkdir(parents=True)
            record = {
                "id": rid,
                "pid": pid,
                "created": time.time(),
                "attachments": [],
                "status": "Draft",
                "revision": 0,
            }
        record.update(
            issues=issues.strip(),
            areas=list(dict.fromkeys(areas)),
            redesign=bool(body.get("redesign")) and "exercise" in areas,
            updated=time.time(),
            revision=record["revision"] + 1,
        )
        core.atomic(path / "review.json", record)
    return info(pid, rid)


def attach(pid, rid, raw, name="Screenshot"):
    if not raw or len(raw) > 16 * 1024 * 1024:
        raise core.UserError("Choose a screenshot smaller than 16 MB.")
    try:
        with Image.open(io.BytesIO(raw)) as original:
            if (
                original.format not in ("PNG", "JPEG")
                or original.width * original.height > 24000000
            ):
                raise ValueError()
            image = ImageOps.exif_transpose(original)
            image.thumbnail((2200, 2200))
            image = image.convert("RGB")
            buffer = io.BytesIO()
            image.save(buffer, "PNG", optimize=True)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise core.UserError("Choose a readable PNG or JPG screenshot.") from None
    with core.LOCK:
        path = folder(pid, rid)
        record = core.read_json(path / "review.json")
        if record["status"] != "Draft":
            raise core.UserError("Attach screenshots before sending the review.")
        if len(record["attachments"]) >= 8:
            raise core.UserError("Use up to eight screenshots per review.")
        file = "reference_" + uuid.uuid4().hex[:12] + ".png"
        core.atomic(path / file, buffer.getvalue(), True)
        title = (
            re.sub("[\\x00-\\x1f]", "", str(name)).replace("\\", "/").rsplit("/", 1)[-1][:160]
            or "Screenshot"
        )
        record["attachments"].append({"file": file, "name": title})
        record["revision"] += 1
        record["updated"] = time.time()
        core.atomic(path / "review.json", record)
    return info(pid, rid)


def remove_attachment(pid, rid, name):
    with core.LOCK:
        path = folder(pid, rid)
        record = core.read_json(path / "review.json")
        if record["status"] != "Draft":
            raise core.UserError("This review has already been sent.")
        match = next((x for x in record["attachments"] if x["file"] == name), None)
        if not match:
            raise core.UserError("Choose an attached screenshot.")
        record["attachments"].remove(match)
        (path / name).unlink(missing_ok=True)
        record["revision"] += 1
        record["updated"] = time.time()
        core.atomic(path / "review.json", record)
    return info(pid, rid)


def prepare(pid, rid):
    with core.LOCK:
        path = folder(pid, rid)
        record = core.read_json(path / "review.json")
        if record["status"] != "Draft":
            return info(pid, rid)
        if not record["issues"] or not record["areas"]:
            raise core.UserError("Describe the issue and select at least one section to update.")
        base = core.snapshot(pid)
        p = base["project"]
        record["baseToken"] = core.project_token(pid, editor_only=True)
        core.atomic(path / "baseline.json", p)
        result = core.prepare_request({**p, "Scenes": len(p["Scenes"])}, preserve_character=True)
        root = core.DATA / "requests" / result["id"]
        request = core.read_json(root / "request.json")
        request.update(
            Mode="review",
            OriginProject=pid,
            ReviewId=rid,
            ReviewIssues=record["issues"],
            ReviewAreas=record["areas"],
            RequireVideoScripts=False,
            SimpleExercise=record["redesign"],
        )
        if record["redesign"]:
            from exercise_design import plan

            request["ExercisePlan"] = plan(core, p)
        references = []
        for i, attachment in enumerate(record["attachments"], 1):
            name = f"review_{i}.png"
            dest = root / "reference" / name
            dest.parent.mkdir(exist_ok=True)
            shutil.copy2(path / attachment["file"], dest)
            references.append({"File": "reference/" + name, "Description": attachment["name"]})
        request["ReviewAttachments"] = references
        request["ReviewImageHashes"] = {
            f"scene_{i}.png": core.digest(
                (core.project_dir(pid) / "images" / f"scene_{i}.png").read_bytes()
            )
            for i in range(1, len(p["Scenes"]) + 1)
            if (core.project_dir(pid) / "images" / f"scene_{i}.png").is_file()
        }
        core.atomic(root / "request.json", request)
        core.atomic(root / "snapshot.json", p)
        core.atomic(root / "results/activity.json", p)
        import runner_status

        runner_status.enqueue(result["id"])
        record.update(
            status="Queued",
            requestId=result["id"],
            updated=time.time(),
            revision=record["revision"] + 1,
        )
        core.atomic(path / "review.json", record)
    return info(pid, rid)


def apply_request(root, request_info, raw, marker):
    from review_proposals import stage

    return stage(root, request_info, raw, marker)


def import_response(pid, rid, text):
    record = info(pid, rid)
    if not record.get("requestId"):
        raise core.UserError("Prepare this review request first.")
    p = core.parse_activity(text, bind_video=False)
    root = core.DATA / "requests" / record["requestId"]
    before = core.read_json(root / "snapshot.json")
    errors = review_errors(before, p, record["areas"])
    if errors:
        raise core.UserError("\n".join(errors))
    with core.LOCK:
        core.atomic(root / "results/activity.json", p)
        raw = (root / "results/activity.json").read_bytes()
        core.atomic(
            root / "results/ready.json",
            {"RequestId": record["requestId"], "ContentHash": core.digest(raw), "ImageHashes": {}},
        )
        core.load_request(record["requestId"])
    return info(pid, rid)
