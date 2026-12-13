"""Explicit host validation, route matching and bounded disk-backed uploads."""

import ipaddress
import os
import re
import tempfile
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def hostname(value):
    if not value or "*" in value or re.search("[\\s/@?#\\\\]", value):
        return None
    try:
        parsed = urllib.parse.urlsplit("//" + value)
        if parsed.username or parsed.password or parsed.path or (parsed.port == 0):
            return None
        host = parsed.hostname
        if not host:
            return None
        if ":" in host:
            return ipaddress.IPv6Address(host).compressed
        return host.rstrip(".").encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        return None


def allowed_host(value):
    configured = LOCAL_HOSTS | {
        hostname(x.strip()) for x in os.environ.get("ALLOWED_HOSTS", "").split(",") if x.strip()
    }
    candidate = hostname(value)
    return candidate is not None and candidate in configured


@dataclass(frozen=True)
class Route:
    method: str
    pattern: str
    handler: str
    upload_limit: int = 0

    def match(self, method, path):
        return re.fullmatch(self.pattern, path) if self.method == method else None


class Upload:

    def __init__(self, stream, length, limit, directory, error):
        if not 0 < length <= limit:
            raise error(f"Choose a file smaller than {limit // 1024 ** 2} MB.")
        self.temporary = tempfile.TemporaryDirectory(dir=directory)
        self.path = Path(self.temporary.name) / "upload"
        try:
            with self.path.open("wb") as target:
                remaining = length
                while remaining:
                    block = stream.read(min(1024**2, remaining))
                    if not block:
                        raise error("The upload was interrupted. Try again.")
                    target.write(block)
                    remaining -= len(block)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.temporary.cleanup()
