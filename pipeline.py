"""Opt-in, versioned pipeline steps which never grant educator approvals."""

import json
import threading
import time

_MUTEX = threading.Lock()
_SEEN = {}
STEPS = (
    ("images", "autoPrepareImages"),
    ("audio", "autoQueueAudio"),
    ("export", "autoDraftExport"),
)


def hash_value(value):
    """Hash only relevant content, excluding timing and pipeline bookkeeping."""
    import core

    return core.digest(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def image_version(project):
    """Changes to story or image direction make preparation eligible again."""
    return hash_value(
        {
            "character": project.get("CharacterDescription"),
            "scenes": [
                {k: s.get(k) for k in ("Title", "Text", "LowerText", "ImagePrompt", "Alt")}
                for s in project.get("Scenes", [])
            ],
        }
    )


def audio_version(project, opts):
    """Track the exact spoken script and requested complete voice profile."""
    import core
    from audio_profiles import profile

    return hash_value({"clips": core.clips(project), "profile": profile(opts)})


def status(root):
    """Return a safe timeline, including defaults for disabled steps."""
    import core

    opts = core.settings()
    saved = core.read_json(root / "meta.json").get("pipeline", {})
    rows = []
    for step, setting in STEPS:
        row = saved.get(step, {})
        rows.append(
            {
                "step": step,
                **row,
                "enabled": bool(opts.get(setting)),
                "state": row.get("state", "Waiting") if opts.get(setting) else "Off",
            }
        )
    return {"steps": rows, "history": saved.get("history", [])[-15:]}


def record(root, step, version, state, detail, result=None):
    """Persist a transition without overwriting other project metadata."""
    import core

    row = {"step": step, "version": version, "state": state, "detail": detail}
    if result is not None:
        row["result"] = result
    with core.LOCK:
        meta = core.read_json(root / "meta.json")
        pipeline = meta.setdefault("pipeline", {})
        prior = {k: v for k, v in pipeline.get(step, {}).items() if k != "time"}
        if prior == row:
            return
        row["time"] = time.time()
        pipeline[step] = row
        if state in ("Prepared", "Queued", "Draft exported"):
            pipeline.setdefault("done", {}).setdefault(step, {})[version] = row
        pipeline["history"] = (pipeline.get("history", []) + [row])[-60:]
        core.atomic(root / "meta.json", meta)


def previous(root, step, version, state):
    """Find a completed action for this relevant content version after restart."""
    import core

    data = core.read_json(root / "meta.json").get("pipeline", {})
    durable = data.get("done", {}).get(step, {}).get(version)
    if durable and durable.get("state") == state:
        return durable
    return next(
        (
            row
            for row in reversed(data.get("history", []))
            if row.get("step") == step
            and row.get("version") == version
            and (row.get("state") == state)
        ),
        None,
    )


def matching_image_request(pid, version):
    """Recover a request created before an interrupted ledger write."""
    import core

    for folder in (core.DATA / "requests").iterdir():
        if not (folder / "request.json").exists() or not (folder / "snapshot.json").exists():
            continue
        try:
            brief = core.read_json(folder / "request.json")
            if (
                brief.get("Mode") == "images"
                and brief.get("OriginProject") == pid
                and (image_version(core.read_json(folder / "snapshot.json")) == version)
            ):
                return folder.name
        except (OSError, ValueError, KeyError):
            continue
    return None


def call_step(root, step, version, function):
    """Keep an operational failure visible on its own step, without retry loops."""
    import core

    try:
        return function()
    except Exception as error:
        detail = (
            str(error)
            if isinstance(error, core.UserError)
            else "This automatic step needs attention. Saved work was kept."
        )
        record(root, step, version, "Needs attention", detail)
        return None


def process(pid, queue, prepare_images=None, make_export=None):
    """Advance eligible steps, leaving all approval and voice-change gates intact."""
    import core
    from audio_profiles import directory
    from automation_exports import generate

    root = core.project_dir(pid)
    snap = core.snapshot(pid)
    project = snap["project"]
    if project.get("Kind") == "audio":
        return
    opts = core.settings()
    prepare_images = prepare_images or core.prepare_images
    make_export = make_export or generate
    image_hash = image_version(project)
    missing = [i + 1 for i, image in enumerate(snap["images"]) if not image["current"]]
    approved = bool(snap["images"]) and all(
        (image["current"] and image["approved"] for image in snap["images"])
    )
    if opts.get("autoPrepareImages"):
        if missing:
            prior = previous(root, "images", image_hash, "Prepared")
            request_id = (prior or {}).get("result") or matching_image_request(pid, image_hash)
            if not request_id:
                record(
                    root, "images", image_hash, "Starting", "Preparing missing scene image request."
                )
                request = call_step(
                    root, "images", image_hash, lambda: prepare_images(pid, missing)
                )
                if request is None:
                    return
                request_id = request["id"]
            record(
                root,
                "images",
                image_hash,
                "Prepared",
                "Image request prepared. Send it to the runner or use the manual companion; educator approval is still required.",
                request_id,
            )
        else:
            record(
                root,
                "images",
                image_hash,
                "Ready" if approved else "Waiting for educator",
                (
                    "Images are approved."
                    if approved
                    else "Review and approve the current scene images."
                ),
            )
    voice = snap["audioProfile"]
    audio_hash = audio_version(project, opts)
    if opts.get("autoQueueAudio"):
        if not approved:
            record(
                root,
                "audio",
                audio_hash,
                "Waiting for educator",
                "Review and approve every current image before automatic audio queuing.",
            )
        elif (voice["differs"] or voice["unknown"]) and voice.get("pending") != voice["desired"]:
            record(
                root,
                "audio",
                audio_hash,
                "Waiting for educator",
                "Confirm the complete voice replacement in Audio; automation cannot switch voices for you.",
            )
        elif all((c["Status"] in ("Ready", "Original recording") for c in snap["clips"])) and (
            not voice.get("pending")
        ):
            record(root, "audio", audio_hash, "Ready", "Current recordings are ready.")
        else:
            prior = previous(root, "audio", audio_hash, "Queued")
            existing = next(
                (
                    e
                    for e in queue.public()["entries"]
                    if e["pid"] == pid and e.get("pipelineVersion") == audio_hash
                ),
                None,
            )
            other = next(
                (
                    e
                    for e in queue.public()["entries"]
                    if e["pid"] == pid
                    and e["state"] in ("Waiting", "Running", "Paused", "Needs attention")
                ),
                None,
            )
            if prior or existing:
                record(
                    root,
                    "audio",
                    audio_hash,
                    "Queued",
                    "Audio is queued or needs manual resume/attention.",
                    (prior or existing).get("result") or (existing or {}).get("id"),
                )
            elif other:
                record(
                    root,
                    "audio",
                    audio_hash,
                    "Waiting",
                    "An earlier queue entry for this Activity must finish or be removed first.",
                )
            else:
                record(
                    root,
                    "audio",
                    audio_hash,
                    "Starting",
                    "Queuing the current audio script and voice profile.",
                )
                result = call_step(
                    root, "audio", audio_hash, lambda: queue.add([pid], pipeline_version=audio_hash)
                )
                if result is None:
                    return
                entry = next(
                    (
                        e
                        for e in result["entries"]
                        if e["pid"] == pid and e.get("pipelineVersion") == audio_hash
                    )
                )
                record(
                    root,
                    "audio",
                    audio_hash,
                    "Queued",
                    "Queued the current script; ready recordings will be skipped.",
                    entry["id"],
                )
    if opts.get("autoDraftExport"):
        if not snap["ready"]:
            record(
                root,
                "export",
                hash_value(core.content_hash(project)),
                "Waiting for educator",
                "Resolve checks before automatic Draft export: " + "; ".join(snap["issues"][:2]),
            )
        else:
            audio_dir = directory(root)
            export_hash = hash_value(
                {
                    "content": core.content_hash(project),
                    "images": [
                        core.digest((root / "images" / f"scene_{i + 1}.png").read_bytes())
                        for i in range(len(snap["images"]))
                    ],
                    "audio": [
                        (c["Name"], core.digest((audio_dir / c["Name"]).read_bytes()))
                        for c in snap["clips"]
                    ],
                    "qa": snap.get("audioQA", {}),
                }
            )
            prior = previous(root, "export", export_hash, "Draft exported")
            if not prior:
                record(
                    root,
                    "export",
                    export_hash,
                    "Starting",
                    "Creating a Draft export after all existing checks passed.",
                )
                result = call_step(
                    root, "export", export_hash, lambda: make_export(pid, export_hash)
                )
                if result is None:
                    return
                record(
                    root,
                    "export",
                    export_hash,
                    "Draft exported",
                    "Automatic Draft only. Review the package before learner use.",
                    result,
                )


def tick(queue):
    """Check changed projects serially; disabled automation has no side effects."""
    import audio_profiles
    import core

    opts = core.settings()
    if not any((opts.get(setting) for _, setting in STEPS)):
        return
    if not _MUTEX.acquire(blocking=False):
        return
    try:
        setting_hash = hash_value({"settings": opts, "voice": audio_profiles.profile(opts)})
        for item in core.list_projects():
            pid = item["id"]
            try:
                token = core.project_token(pid)
                if _SEEN.get(pid) == (token, setting_hash):
                    continue
                process(pid, queue)
                _SEEN[pid] = (core.project_token(pid), setting_hash)
            except Exception as error:
                root = core.project_dir(pid)
                message = (
                    str(error)
                    if isinstance(error, core.UserError)
                    else "An automatic step needs attention. Saved work was kept."
                )
                record(root, "export", "error", "Needs attention", message)
    finally:
        _MUTEX.release()
