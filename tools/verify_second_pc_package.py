"""Verify all packaged application, runtime and model files before first setup."""

import hashlib
import json
import sys
from pathlib import Path


def verify(package):
    package = package.resolve()
    manifest = json.loads((package / "package-manifest.json").read_text())
    for i, (name, expected) in enumerate(manifest["files"].items(), 1):
        file = (package / name).resolve()
        if not file.is_relative_to(package) or not file.is_file():
            raise RuntimeError("A package file is missing: " + name)
        h = hashlib.sha256()
        with file.open("rb") as f:
            for chunk in iter(lambda: f.read(1024**2), b""):
                h.update(chunk)
        if expected != {"size": file.stat().st_size, "sha256": h.hexdigest()}:
            raise RuntimeError("A package file changed or was damaged: " + name)
        if i % 50 == 0:
            print(f"Checked {i} package files.", flush=True)
    print("Complete app, runtime and local models verified.", flush=True)


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
