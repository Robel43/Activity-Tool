"""Cache request summaries and keep completed requests out of the polling scan."""

import copy
import logging
import threading
import time
from pathlib import Path

LOCK = threading.RLock()
ROOT = None
STAMP = None
DIRECTORIES = []
CACHE = {}
COMPLETED = set()
LAST_COMPLETED_SCAN = 0
LAST_DISCOVERY = 0


def directories(data):
    global ROOT, STAMP, DIRECTORIES, LAST_DISCOVERY
    root = Path(data) / "requests"
    with LOCK:
        if ROOT != root:
            ROOT = root
            STAMP = None
            CACHE.clear()
            COMPLETED.clear()
        stamp = root.stat().st_mtime_ns
        now = time.monotonic()
        if stamp != STAMP or now - LAST_DISCOVERY >= 30:
            DIRECTORIES = [
                p for p in root.iterdir() if p.is_dir() and (p / "request.json").is_file()
            ]
            STAMP = stamp
            LAST_DISCOVERY = now
        return list(DIRECTORIES)


def pending(data):
    global LAST_COMPLETED_SCAN
    if time.monotonic() - LAST_COMPLETED_SCAN >= 30:
        COMPLETED.clear()
        LAST_COMPLETED_SCAN = time.monotonic()
    result = []
    for path in directories(data):
        if path in COMPLETED:
            continue
        if (path / "imported.json").exists():
            import core

            try:
                if not core.request_pending(path):
                    COMPLETED.add(path)
                    continue
            except (ValueError, OSError, core.UserError):
                logging.getLogger("activity_studio").exception(
                    "Request %s has incomplete import metadata", path.name
                )
                continue
        result.append(path)
    return result


def listing(data, reader, runner, errors):
    now = time.monotonic()
    rows = []
    with LOCK:
        for path in directories(data):
            cached = CACHE.get(path)
            if path in COMPLETED and cached:
                modified = cached[0]
            else:
                try:
                    modified = path.stat().st_mtime_ns
                except FileNotFoundError:
                    continue
            if (
                cached is None
                or cached[0] != modified
                or (path not in COMPLETED and now - cached[1] >= 3)
            ):
                try:
                    info = reader(path.name)
                except (ValueError, OSError):
                    logging.getLogger("activity_studio").exception(
                        "Request %s summary could not be read", path.name
                    )
                    continue
                info["runner"] = runner(path)
                CACHE[path] = (modified, now, info)
            info = copy.deepcopy(CACHE[path][2])
            info["error"] = errors.get(path.name)
            rows.append((modified, info))
    return [row for _, row in sorted(rows, key=lambda x: x[0], reverse=True)[:30]]
