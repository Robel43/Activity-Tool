"""Accept legacy byte callers and disk-backed HTTP uploads without large copies."""

import hashlib
import io
import shutil
from pathlib import Path


def size(value):
    return value.stat().st_size if isinstance(value, Path) else len(value)


def open_upload(value):
    return value.open("rb") if isinstance(value, Path) else io.BytesIO(value)


def digest(value):
    result = hashlib.sha256()
    with open_upload(value) as stream:
        for block in iter(lambda: stream.read(1024**2), b""):
            result.update(block)
    return result.hexdigest().upper()


def copy(value, target):
    with open_upload(value) as source, Path(target).open("wb") as output:
        shutil.copyfileobj(source, output, 1024**2)
