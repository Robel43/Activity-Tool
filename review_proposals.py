"""Immutable correction proposals; only explicit approval changes the main Activity."""

import copy
import io
import json
import re
import time

from PIL import Image

import core
from companion.review_format import differences, normalize, review_errors


def record_folder(pid, rid):
    from review_engine import folder

    return folder(pid, rid)


def stage(root, request_info, raw, marker):
    request = request_info["brief"]
    pid, rid = request["OriginProject"], request["ReviewId"]
    with core.LOCK:
        path = record_folder(pid, rid)
        record = core.read_json(path / "review.json")
        if record.get("requestId") != root.name:
            raise core.UserError("This result does not belong to the selected review.")
        fingerprint = core.digest(json.dumps(marker, sort_keys=True).encode())
        if record.get("status") in ("Approved", "Rejected"):
            raise core.UserError("This review is closed. Start another review for further changes.")
        if record.get("resultHash") == fingerprint:
            return core.snapshot(pid)
        baseline = path / "baseline.json"
        before = core.read_json(baseline if baseline.is_file() else root / "snapshot.json")
        candidate = core.parse_activity(raw.decode("utf-8-sig"), bind_video=False)
        errors = review_errors(before, candidate, record["areas"])
        if marker.get("ImageHashes") and "images" not in record["areas"]:
            errors.append("This review does not allow scene image replacements.")
        if errors:
            raise core.UserError("\n".join(errors))
        proposal = path / "proposal"
        images = {}
        blobs = {}
        for name, digest in marker.get("ImageHashes", {}).items():
            match = re.fullmatch(r"scene[_ -]?0?([1-6])\.(png|jpe?g)", name, re.I)
            if not match or int(match[1]) > len(candidate["Scenes"]):
                raise core.UserError("Choose a valid scene image.")
            blob = (root / "results/images" / name).read_bytes()
            if core.digest(blob) != digest.upper():
                raise core.UserError("The proposed image changed. Validate the result again.")
            with Image.open(io.BytesIO(blob)) as image:
                if image.width * image.height > 24000000:
                    raise core.UserError("The proposed image is too large.")
                image.verify()
            canonical = f"scene_{match[1]}.png"
            images[canonical] = core.digest(blob)
            blobs[canonical] = blob
        changes = differences(normalize(before), normalize(candidate))
        changes += [
            {
                "path": "Scene image " + name[6:-4],
                "before": "Previous image",
                "after": "Updated image",
            }
            for name in images
        ]
        core.atomic(proposal / "activity.json", candidate)
        core.atomic(proposal / "baseline.json", before)
        for name, blob in blobs.items():
            core.atomic(proposal / "images" / name, blob, True)
        notes = root / "results/review-notes.txt"
        record.update(
            status="Awaiting approval" if changes else "No changes",
            changes=changes,
            notes=notes.read_text(encoding="utf-8-sig")[:20000] if notes.is_file() else "",
            proposalHash=core.digest((proposal / "activity.json").read_bytes()),
            proposalImages=images,
            resultHash=fingerprint,
            updated=time.time(),
            revision=record["revision"] + 1,
        )
        core.atomic(path / "review.json", record)
        # Acknowledge this ready marker without rebasing the request's original snapshot.
        core.atomic(
            root / "imported.json", {"id": pid, "ResultHash": fingerprint, "ReviewPending": True}
        )
        return core.snapshot(pid)


def candidate(pid, rid):
    path = record_folder(pid, rid)
    record = core.read_json(path / "review.json")
    if record.get("status") not in ("Awaiting approval", "No changes", "Approved", "Rejected"):
        raise core.UserError("Wait for the proposed correction to finish.")
    raw = (path / "proposal/activity.json").read_bytes()
    if core.digest(raw) != record.get("proposalHash"):
        raise core.UserError("The saved proposal changed. Prepare a new review.")
    return core.parse_activity(raw.decode("utf-8-sig"), bind_video=False)


def decide(pid, rid, body, approve):
    with core.LOCK:
        path = record_folder(pid, rid)
        record = core.read_json(path / "review.json")
        if record.get("status") != "Awaiting approval":
            raise core.UserError("Choose a proposal that is awaiting approval.")
        if body.get("revision") != record["revision"] or body.get("proposalHash") != record.get(
            "proposalHash"
        ):
            raise core.UserError("This proposal changed. Reload it and review it before deciding.")
        if not approve:
            record.update(status="Rejected", revision=record["revision"] + 1, updated=time.time())
            core.atomic(path / "review.json", record)
            return record
        proposed = candidate(pid, rid)
        if not record.get("baseToken"):
            raise core.UserError("Prepare a fresh review before approving this older proposal.")
        if record.get("proposalImages") and "images" not in record["areas"]:
            raise core.UserError("This review does not allow image changes.")
        current = core.snapshot(pid)
        before = core.read_json(path / "proposal/baseline.json")
        if core.content_hash(current["project"]) != core.content_hash(before) or (
            record.get("baseToken")
            and core.project_token(pid, editor_only=True) != record["baseToken"]
        ):
            raise core.UserError(
                "The main Activity changed. Start a fresh review so your newer work is preserved."
            )
        errors = review_errors(before, proposed, record["areas"])
        if errors:
            raise core.UserError("\n".join(errors))
        image_blobs = {}
        for name, expected in record.get("proposalImages", {}).items():
            blob = (path / "proposal/images" / name).read_bytes()
            if core.digest(blob) != expected:
                raise core.UserError("A proposed image changed. Start a fresh review.")
            image_blobs[name] = blob
        # Preserve current image approvals; replacements are invalidated by put_image.
        for i, scene in enumerate(proposed["Scenes"]):
            scene["ImageApproved"] = current["project"]["Scenes"][i].get("ImageApproved", False)
        core.save_project(
            pid,
            proposed,
            current["revision"],
            current["syncToken"],
            bind_changed_scripts="video" in record["areas"],
        )
        for name, blob in image_blobs.items():
            core.put_image(pid, int(name[6:-4]) - 1, blob)
        record.update(status="Approved", revision=record["revision"] + 1, updated=time.time())
        core.atomic(path / "review.json", record)
        return record


def preview_image(pid, rid, name):
    path = record_folder(pid, rid)
    record = core.read_json(path / "review.json")
    if name in record.get("proposalImages", {}):
        file = path / "proposal/images" / name
        if core.digest(file.read_bytes()) != record["proposalImages"][name]:
            raise core.UserError("A proposed image changed. Start a fresh review.")
        return file
    if not re.fullmatch(r"scene_[1-6]\.png", name):
        raise core.UserError("Choose a scene image.")
    return core.project_dir(pid) / "images" / name
