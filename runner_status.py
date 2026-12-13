"""Opt-in runner markers; no execution occurs inside the web server."""

import re

from tools.codex_runner import queue_request, request_status


def info(folder):
    """Return public progress without reading Codex authentication files."""
    status = request_status(folder)
    if status.get("state") == "Images missing" and (folder / "imported.json").is_file():
        import core

        try:
            pid = core.read_json(folder / "imported.json")["id"]
            root = core.project_dir(pid)
            project = core.read_json(root / "activity.json")
            scenes = project.get("Scenes", [])
            if scenes and all(
                ((root / "images" / f"scene_{i}.png").is_file() for i in range(1, len(scenes) + 1))
            ):
                return {
                    **status,
                    "state": "Finished",
                    "reason": "Conversion imported. Scene image files are present; current image reviews remain separate.",
                }
        except (OSError, ValueError, KeyError, core.UserError):
            pass
    return status


def enqueue(request_id):
    """Queue only an existing request explicitly selected by the user."""
    import core

    if not re.fullmatch("[a-f0-9]{32}", request_id):
        raise core.UserError("Choose a prepared request.")
    try:
        return queue_request(core.DATA / "requests" / request_id)
    except ValueError as error:
        raise core.UserError(str(error)) from error
