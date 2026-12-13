"""Lightweight, read-only Studio status. Never opens saved keys or WAV data."""

import re
import time

import core
import runner_status


def safe_text(value):
    text = re.sub("data:[^,\\s]*,[A-Za-z0-9+/=\\s]+", "[embedded media]", str(value), flags=re.I)
    return text[:800]


def overview(queue=None):
    queue = queue or {}
    projects = {}
    notices = []
    for file in (core.DATA / "projects").glob("*/activity.json"):
        try:
            p = core.read_json(file)
            if p.get("Kind") == "audio":
                continue
            scenes = p.get("Scenes", [])
            missing, stale, unapproved = ([], [], [])
            for i, scene in enumerate(scenes):
                exists = (file.parent / "images" / f"scene_{i + 1}.png").is_file()
                current = exists and scene.get("ImageFingerprint") == core.image_prompt_hash(
                    p, scene
                )
                if not exists:
                    missing.append(i)
                elif not current:
                    stale.append(i)
                elif not scene.get("ImageApproved"):
                    unapproved.append(i)
            issues = missing or stale or unapproved
            projects[file.parent.name] = {
                "missing": len(missing),
                "stale": len(stale),
                "unapproved": len(unapproved),
                "total": len(scenes),
                "approved": len(scenes) - len(missing) - len(stale) - len(unapproved),
                "reviewed": bool(
                    p.get("Reviewed") and p.get("ReviewedFingerprint") == core.content_hash(p)
                ),
            }
            if issues:
                kind = "Missing image" if missing else "Image review"
                reason = (
                    f"{len(missing)} scene images need uploading."
                    if missing
                    else (
                        f"{len(stale)} images need review against updated character or scene details."
                        if stale
                        else f"{len(unapproved)} images are ready for your review."
                    )
                )
                notices.append(
                    {
                        "id": "images-" + file.parent.name,
                        "title": p["Title"],
                        "kind": kind,
                        "message": reason,
                        "action": "Open images",
                        "href": f"#/activity/{file.parent.name}/images?scene={issues[0]}",
                    }
                )
        except (OSError, ValueError, KeyError, TypeError):
            continue
    running, queued, stalled, beats = (0, 0, 0, [])
    try:
        beats.append(
            float(core.read_json(core.DATA / ".runner-instance/.runner-heartbeat").get("time", 0))
        )
    except (OSError, ValueError, TypeError):
        pass
    for folder in (core.DATA / "requests").iterdir():
        if not folder.is_dir() or not (folder / "request.json").is_file():
            continue
        try:
            status = runner_status.info(folder)
            state = status.get("state")
            if state == "Running":
                age = status.get("heartbeatAge", 10**9)
                if age < 90:
                    running += 1
                    beats.append(time.time() - age)
                else:
                    stalled += 1
            elif state == "Queued":
                queued += 1
            elif state in ("Failed", "Usage limit", "Images missing") and (
                not (folder / "imported.json").exists()
            ):
                brief = core.read_json(folder / "request.json")
                notices.append(
                    {
                        "id": "request-" + folder.name,
                        "title": brief.get("Title", "Codex request"),
                        "kind": state,
                        "message": safe_text(
                            status.get("reason", "Review this request before continuing.")
                        ),
                        "action": "Open requests",
                        "href": "#/requests",
                    }
                )
        except (OSError, ValueError, KeyError, TypeError):
            continue
    age = max(0, round(time.time() - max(beats))) if beats and max(beats) > 0 else None
    connected = age is not None and age < 90
    runner_state = (
        "Connected" if connected else "Offline" if queued or running or stalled else "Not running"
    )
    if (queued or running or stalled) and (not connected):
        notices.insert(
            0,
            {
                "id": "runner-offline",
                "title": "Codex runner",
                "kind": "Runner offline",
                "message": f"{queued} queued requests and {stalled} unfinished requests are kept. Start the Codex runner to continue.",
                "action": "Open runner status",
                "href": "#/requests",
            },
        )
    for job in queue.get("entries", []):
        if job.get("state") == "Needs attention":
            notices.insert(
                0,
                {
                    "id": "audio-" + job["id"],
                    "title": job.get("title", "Audio job"),
                    "kind": "Audio needs attention",
                    "message": safe_text(
                        job.get("message", "Review the failed recording before resuming.")
                    ),
                    "action": "Open audio queue",
                    "href": "#/queue",
                },
            )
    return {
        "runner": {
            "state": runner_state,
            "heartbeatAge": age,
            "running": running,
            "queued": queued,
            "stalled": stalled,
        },
        "audioRunning": bool(queue.get("active")),
        "notifications": notices,
        "projects": projects,
        "checkedAt": time.time(),
    }
