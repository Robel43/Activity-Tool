"""Bounded file transfers for HeyGen MCP jobs; no API keys, tokens or cookies."""

import hashlib
import ipaddress
import json
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tools.codex_runner import read, write

MAX_VIDEO = 512 * 1024 * 1024


def connection_ready(command, env):
    try:
        result = subprocess.run(
            command + ["mcp", "list", "--json"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        return result.returncode == 0 and any(
            row.get("enabled")
            and row.get("auth_status") == "o_auth"
            and row.get("transport", {}).get("url", "").rstrip("/")
            == "https://mcp.heygen.com/mcp/v1"
            for row in json.loads(result.stdout)
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def trusted_plan(data, folder):
    plan = read(Path(data) / "heygen/jobs" / (folder.name + ".json"))
    if (
        not plan
        or plan.get("id") != folder.name
        or not re.fullmatch(r"[a-f0-9]{32}", plan.get("projectId", ""))
    ):
        raise ValueError("Video job has no trusted plan. Start a fresh job from the Video page.")
    return plan


def safe_url(url, *, upload=False, resolve=socket.getaddrinfo):
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
        or parts.fragment
        or not any(
            host.endswith("." + domain) for domain in ("heygen.ai", "heygen.com", "amazonaws.com")
        )
    ):
        raise ValueError("HeyGen returned an unsupported media address.")
    if upload and not parts.query:
        raise ValueError("Only a presigned HeyGen upload URL is accepted.")
    for result in resolve(host, 443, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(result[4][0]).is_global:
            raise ValueError("Private network media addresses are not allowed.")
    return url


class MediaRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request, timeout=60):
    return urllib.request.build_opener(MediaRedirect()).open(request, timeout=timeout)


def upload_headers(headers, asset):
    """Preserve HeyGen's signed conditional headers without forwarding credentials."""
    allowed = {"content-type", "content-length", "if-none-match"}
    if not isinstance(headers, dict):
        raise ValueError("Invalid HeyGen upload headers.")
    for key, value in headers.items():
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[A-Za-z0-9-]+", key)
            or not isinstance(value, str)
            or "\n" in value
            or "\r" in value
            or (key.lower() not in allowed and not key.lower().startswith("x-amz-"))
        ):
            raise ValueError("Unsupported upload headers; credentials are never forwarded.")
        name = key.lower()
        if name == "if-none-match" and value != "*":
            raise ValueError("Unsupported conditional upload header.")
        if name == "content-type" and value.lower() != asset["content_type"]:
            raise ValueError("Upload content type does not match the captured image.")
        if name == "content-length" and value != str(asset["size"]):
            raise ValueError("Upload content length does not match the captured image.")
    return headers


def transfer_error(error):
    """Explain errors without exposing presigned URLs or credentials in logs/UI."""
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403):
            return (
                "HeyGen image storage rejected the upload (HTTP "
                + str(error.code)
                + "). The signed upload may have expired."
            )
        if error.code == 412:
            return "HeyGen reports this upload destination already exists (HTTP 412). Keep the original asset batch; no duplicate video was submitted."
        return "HeyGen image storage returned HTTP " + str(error.code) + "."
    if isinstance(error, urllib.error.URLError):
        return "The runner could not connect to HeyGen image storage. Check the host network connection."
    if isinstance(error, ValueError):
        message = str(error)
        if "http" not in message.lower() and "?" not in message and len(message) <= 200:
            return message
    return "The host could not read or transfer the captured HeyGen images."


def service_uploads(data, folder, *, opener=_open, validate_url=safe_url):
    """The CLI may request uploads only of the exact captured scene-image bytes."""
    manifest = folder / "upload-plan.json"
    done = folder / "upload-result.json"
    if not manifest.is_file() or done.exists():
        return
    if manifest.stat().st_size > 256000:
        raise ValueError("Upload manifest is too large.")
    plan = trusted_plan(data, folder)
    requested = read(manifest)
    expected = {asset["filename"]: asset for asset in plan["assets"]}
    receipt_path = Path(data) / "heygen/jobs" / (folder.name + ".uploads.json")
    receipts = read(receipt_path, {})
    files = requested.get("files", []) if isinstance(requested, dict) else []
    if not isinstance(files, list) or any(not isinstance(f, dict) for f in files):
        raise ValueError("Invalid HeyGen upload manifest.")
    if len(files) != len(expected) or {f.get("filename") for f in files} != set(expected):
        raise ValueError("HeyGen upload files do not match the captured images.")
    for item in files:
        write(folder / ".runner-heartbeat", {"time": time.time()})
        name = item["filename"]
        if not re.fullmatch(r"scene_0[2-4]_image_0[1-5]\.png", name):
            raise ValueError("Only captured scene images may be uploaded.")
        path = folder / "assets" / name
        if path.is_symlink() or not path.resolve().is_relative_to((folder / "assets").resolve()):
            raise ValueError("An upload file points outside the image folder.")
        asset = expected[name]
        if path.stat().st_size != asset["size"] or asset["size"] > 32 * 1024 * 1024:
            raise ValueError("An image changed after the video was queued.")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != asset["sha256"]:
            raise ValueError("An image changed after the video was queued.")
        headers = upload_headers(item.get("headers", {}), asset)
        url = validate_url(item["upload_url"], upload=True)
        parsed = urllib.parse.urlsplit(url)
        destination = hashlib.sha256((parsed.netloc + parsed.path).encode()).hexdigest()
        received = {"sha256": asset["sha256"], "destination": destination}
        if receipts.get(name) == received:
            continue
        request = urllib.request.Request(url, data=raw, headers=headers, method="PUT")
        with opener(request, timeout=90) as response:
            if not 200 <= response.status < 300:
                raise ValueError("A HeyGen image upload did not finish.")
        receipts[name] = received
        write(receipt_path, receipts)
    write(done, {"ok": True, "files": list(expected)})


def finish(data, folder, *, opener=_open, validate_url=safe_url):
    """Store only an actual MP4, bound to a trusted activity/level snapshot."""
    plan = trusted_plan(data, folder)
    record_path = Path(data) / "projects" / plan["projectId"] / "videos" / (folder.name + ".json")
    remote = read(folder / "results/remote.json", {})
    video_id = remote.get("video_id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", video_id):
        return (
            "Failed",
            "No confirmed HeyGen video ID. Resume this job to recover; do not submit a duplicate.",
        )
    record = {**plan, "remoteVideoId": video_id}
    if remote.get("status") != "completed":
        record.update(
            status="Needs attention",
            message="The saved HeyGen render is unfinished. Resume checks to continue this same video.",
        )
        write(record_path, record)
        return "Failed", record["message"]
    path = record_path.with_suffix(".mp4")
    temp = path.with_suffix(".mp4.part")
    try:
        request = urllib.request.Request(validate_url(remote.get("video_url", "")))
        total = 0
        with opener(request, timeout=120) as response, temp.open("wb") as output:
            size = int(response.headers.get("Content-Length", 0))
            if size > MAX_VIDEO:
                raise ValueError("HeyGen video exceeds the 512 MB download limit.")
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_VIDEO:
                    raise ValueError("HeyGen video exceeds the 512 MB download limit.")
                output.write(chunk)
        with temp.open("rb") as stream:
            header = stream.read(32)
        if total < 32 or header[4:8] != b"ftyp":
            raise ValueError("HeyGen did not return an MP4 video.")
        temp.replace(path)
        record.update(
            status="Ready", completed=time.time(), bytes=total, message="Video is ready to review."
        )
        write(record_path, record)
        return "Finished", "HeyGen video downloaded. Review it on the Activity Video page."
    finally:
        temp.unlink(missing_ok=True)


def prompt(folder):
    return (
        f"Complete the explicitly authorized HeyGen video job in {folder}. "
        "Read VIDEO-GENERATION.md and plan.json. Use the connected HeyGen MCP tools with OAuth only. "
        "Do not use API keys, read credentials, change activity content or generate any music. "
        "Use the exact selected template, its existing presenter/voice, all five narration variables "
        "and all five supplied image variables. The host performs bounded presigned uploads/downloads. "
        "Save every remote video ID immediately. Resume an existing render rather than generating again. "
        "When done write results/remote.json. Never create results/ready.json or results/activity.json."
    )
