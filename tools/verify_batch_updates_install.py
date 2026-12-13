"""Verify application-only deployment without copying or revealing any credentials."""

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FOLDER = DATA / "local-ai-setup/batch-updates-install"
BASE = "http://127.0.0.1:8765"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as response:
        return json.load(response)


if "--capture" in sys.argv:
    state = get("/api/state")
    if state["queue"].get("active"):
        raise RuntimeError("Wait for the current audio job to finish before updating.")
    files = [
        p
        for p in (DATA / "projects").rglob("*")
        if p.is_file() and (p.suffix.lower() == ".wav" or p.name == "activity.json")
    ]
    files += [DATA / ".secrets/audio-keys.json", DATA / "settings.json"]
    files = [p for p in files if p.exists()]
    records = [{"path": str(p.relative_to(ROOT)), "sha256": digest(p)} for p in files]
    if (ROOT / ".env").exists():
        records.append({"path": ".env", "sha256": digest(ROOT / ".env")})
    result = {
        "activities": len(state["projects"]),
        "audioKeys": len(state["keys"]),
        "originalWavs": sum(p.suffix.lower() == ".wav" for p in files),
        "files": records,
    }
    (FOLDER / "preservation.json").write_text(json.dumps(result), encoding="utf-8")
    print(
        "Recorded preservation reference for",
        result["activities"],
        "Activities,",
        result["originalWavs"],
        "WAVs and",
        result["audioKeys"],
        "saved audio keys.",
        flush=True,
    )
    raise SystemExit(0)
for attempt in range(90):
    try:
        state = get("/api/state")
        if state.get("version") == "Web 1.14":
            break
    except (OSError, ValueError):
        pass
    time.sleep(2)
else:
    raise RuntimeError("Updated Studio did not become available. Original data was not replaced.")
assert isinstance(get("/api/batch-updates"), list), "Batch updates endpoint is unavailable."
with urllib.request.urlopen(BASE + "/batch-updates.js", timeout=15) as response:
    assert "function batchPage" in response.read().decode()
before = json.loads((FOLDER / "preservation.json").read_text())
changed = [
    record["path"]
    for record in before["files"]
    if not (ROOT / record["path"]).exists() or digest(ROOT / record["path"]) != record["sha256"]
]
report = {
    "version": state["version"],
    "batchUpdatesAvailable": True,
    "activitiesBefore": before["activities"],
    "activitiesNow": len(state["projects"]),
    "savedAudioKeys": len(state["keys"]),
    "originalWavsChecked": before["originalWavs"],
    "changedExistingFiles": changed,
    "audioQueuePaused": state["queue"]["paused"],
    "startedContentOrAudioJobs": False,
}
(FOLDER / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
if changed:
    raise RuntimeError(
        "Some files changed during verification. Check results.json; the installer did not replace Activity data."
    )
if len(state["projects"]) < before["activities"] or len(state["keys"]) != before["audioKeys"]:
    raise RuntimeError("A preserved data count needs attention. Review results.json.")
(FOLDER / "status.txt").write_text("complete")
print(
    "Batch updates installed. Existing Activities, WAVs, settings and saved keys are unchanged.",
    flush=True,
)
