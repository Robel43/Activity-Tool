"""Bounded, content-free timings. Importing this module does not open a log."""

import functools
import json
import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path

from app_logging import PrivateRotatingHandler

LOGGER = logging.getLogger("activity_studio.performance")
LOGGER.addHandler(logging.NullHandler())
LOGGER.propagate = False
FIELDS = {"method", "route", "status", "response_bytes", "step", "engine", "outcome"}


def configure(data):
    """Use private rotating JSONL files; failure must not stop Studio."""
    try:
        folder = Path(data) / "logs"
        target = folder / "performance.jsonl"
        if folder.is_symlink() or target.is_symlink():
            return False
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            folder.chmod(0o700)
        target = target.resolve()
        for handler in list(LOGGER.handlers):
            if isinstance(handler, PrivateRotatingHandler):
                if handler.baseFilename == str(target):
                    return True
                LOGGER.removeHandler(handler)
                handler.close()
        handler = PrivateRotatingHandler(
            target, maxBytes=10 * 1024**2, backupCount=7, encoding="utf-8", delay=True
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        LOGGER.addHandler(handler)
        LOGGER.setLevel(logging.INFO)
        return True
    except OSError:
        return False


@contextmanager
def measure(event, **labels):
    """Measure active invocation wall time, including its blocking IO, not user waiting."""
    started = time.perf_counter()
    labels["outcome"] = "ok"
    try:
        yield labels
    except BaseException:
        labels["outcome"] = "error"
        raise
    finally:
        try:
            elapsed = max(0, time.perf_counter() - started)
            level = logging.WARNING if elapsed > 1 else logging.INFO
            row = {
                "time": time.time(),
                "event": event,
                "elapsed_ms": round(elapsed * 1000, 3),
                "level": logging.getLevelName(level),
                **{k: v for k, v in labels.items() if k in FIELDS},
            }
            LOGGER.log(level, json.dumps(row, separators=(",", ":")))
        except Exception:
            # Telemetry cannot turn a completed request into an application failure.
            pass


def timed(event, **labels):
    def decorate(function):
        @functools.wraps(function)
        def wrapped(*args, **kwargs):
            with measure(event, **labels):
                return function(*args, **kwargs)

        return wrapped

    return decorate
