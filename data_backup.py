"""Explicit private backups of activity data, excluding replaceable runtime caches."""

import os
import re
import time
import uuid
import zipfile
from pathlib import Path

import core

SKIP = {
    "backups",
    "models",
    "logs",
    "imports",
    ".browser-profile",
    ".worker-instance",
    ".runner-instance",
}


def inventory():
    files = {}
    for directory, dirs, names in os.walk(core.DATA, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP and not (Path(directory) / d).is_symlink()]
        for name in names:
            file = Path(directory) / name
            if file.is_symlink() or name.startswith(".runner-") or name.endswith((".tmp", ".part")):
                continue
            stat = file.stat()
            files[file] = (stat.st_size, stat.st_mtime_ns)
    return files


def create(queue):
    import audio_engine

    if queue.public().get("active"):
        raise core.UserError("Pause audio generation before backing up.")
    with audio_engine.MUTEX, core.LOCK:
        if any((j.get("running") for j in audio_engine.JOBS.values())):
            raise core.UserError("Pause audio generation before backing up.")
        claims = list((core.DATA / "requests").glob("*/.runner-claim"))
        if claims:
            from tools.codex_runner import alive, read

            if any((alive(read(p, {}).get("ownerPid")) for p in claims)):
                raise core.UserError(
                    "Wait for the current Codex request to finish before backing up."
                )
        folder = core.DATA / "backups"
        if folder.is_symlink():
            raise core.UserError("Linked backup storage is not supported.")
        folder.mkdir(mode=448, exist_ok=True)
        if os.name != "nt":
            folder.chmod(448)
        token = uuid.uuid4().hex
        path = folder / (token + ".zip")
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 384)
        os.close(fd)
        try:
            original_files = inventory()
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                for directory, dirs, files in os.walk(core.DATA, followlinks=False):
                    dirs[:] = [
                        d
                        for d in dirs
                        if d not in SKIP and (not (Path(directory) / d).is_symlink())
                    ]
                    for name in files:
                        file = Path(directory) / name
                        if (
                            file.is_symlink()
                            or name.startswith(".runner-")
                            or name.endswith((".tmp", ".part"))
                        ):
                            continue
                        before = file.stat()
                        archive.write(file, "data/" + file.relative_to(core.DATA).as_posix())
                        after = file.stat()
                        if (before.st_size, before.st_mtime_ns) != (
                            after.st_size,
                            after.st_mtime_ns,
                        ):
                            raise core.UserError(
                                "A file changed during backup. Stop background work and try again."
                            )
                if inventory() != original_files:
                    raise core.UserError(
                        "Activity data changed during backup. Stop background work and try again."
                    )
                archive.writestr(
                    "RESTORE.txt",
                    "Stop Studio and its runners. Keep a copy of current data. Restore the entire data folder, including .secrets, into your installation. Keep your private .env separately. Models must be downloaded again. This ZIP contains private API keys: store it securely.\n",
                )
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return {
            "url": "/api/backups/" + token,
            "bytes": path.stat().st_size,
            "created": time.time(),
            "containsKeys": True,
        }


def download(token):
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise core.UserError("Choose a data backup.")
    return core.DATA / "backups" / (token + ".zip")
