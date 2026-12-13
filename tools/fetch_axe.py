"""Install pinned axe-core browser assets with npm's SHA-512 integrity check."""

import base64
import hashlib
import io
import json
import tarfile
import urllib.request
from pathlib import Path

VERSION = "4.10.3"


def main():
    with urllib.request.urlopen(
        f"https://registry.npmjs.org/axe-core/{VERSION}", timeout=30
    ) as response:
        metadata = json.load(response)
    dist = metadata["dist"]
    if not dist["tarball"].startswith("https://registry.npmjs.org/axe-core/"):
        raise RuntimeError("Unexpected axe distribution URL")
    with urllib.request.urlopen(dist["tarball"], timeout=60) as response:
        raw = response.read(8 * 1024**2 + 1)
    if len(raw) > 8 * 1024**2:
        raise RuntimeError("axe archive is unexpectedly large")
    expected = "sha512-" + base64.b64encode(hashlib.sha512(raw).digest()).decode()
    if dist.get("integrity") != expected:
        raise RuntimeError("axe archive integrity check failed")
    target = Path(__file__).resolve().parents[1] / "web/vendor"
    target.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for source, destination in [
            ("package/axe.min.js", "axe.min.js"),
            ("package/LICENSE", "axe-LICENSE.txt"),
        ]:
            member = archive.getmember(source)
            if not member.isfile() or member.size > 2 * 1024**2:
                raise RuntimeError("Invalid axe browser asset")
            with archive.extractfile(member) as stream:
                (target / destination).write_bytes(stream.read())


if __name__ == "__main__":
    main()
