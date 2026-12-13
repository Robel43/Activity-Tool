"""Restore dereferenced model files without overwriting existing model data."""

import shutil
import sys
import tarfile
import uuid
from pathlib import Path, PurePosixPath


def restore(archive, destination):
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    total = 0
    seen = set()
    count = 0
    with tarfile.open(archive, "r|") as tar:
        for member in tar:
            name = member.name
            parts = PurePosixPath(name).parts
            if (
                not member.isfile()
                or not parts
                or name.startswith("/")
                or "\\" in name
                or ":" in name
                or any(p in (".", "..") for p in parts)
            ):
                raise RuntimeError("A model archive path or file type is unsafe.")
            if name.casefold() in seen:
                raise RuntimeError("A model archive filename is duplicated.")
            seen.add(name.casefold())
            count += 1
            total += member.size
            if count > 100000 or total > 16 * 1024**3:
                raise RuntimeError("The model archive exceeds its limit.")
            target = (destination / name).resolve()
            if not target.is_relative_to(destination):
                raise RuntimeError("A model archive path leaves the model directory.")
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
            try:
                with tar.extractfile(member) as source, temporary.open("xb") as output:
                    shutil.copyfileobj(source, output, 1024**2)
                if not target.exists():
                    temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
    print(f"Local models restored ({count} files checked). Existing files were kept.", flush=True)


if __name__ == "__main__":
    restore(Path(sys.argv[1]), Path(sys.argv[2]))
