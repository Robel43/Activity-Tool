"""Check a code-only Rise importer update while preserving existing user data."""

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FOLDER = DATA / "local-ai-setup/rise-import-install"
BASE = "http://127.0.0.1:8765"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024**2), b""):
            h.update(block)
    return h.hexdigest()


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as response:
        return json.load(response)


if "--capture" in sys.argv:
    state = get("/api/state")
    if state["queue"].get("active"):
        raise RuntimeError("Wait for the current audio queue job to finish before installing.")
    for project in state["projects"]:
        if (get("/api/projects/" + project["id"] + "/job")["job"] or {}).get("running"):
            raise RuntimeError("Pause the current audio job and run this installer again.")
    exact = []
    waves = []
    for root in (DATA / "projects").iterdir():
        if not root.is_dir():
            continue
        p = root / "activity.json"
        if p.exists():
            exact.append({"path": str(p.relative_to(ROOT)), "sha256": digest(p)})
        for p in root.rglob("*.wav"):
            s = p.stat()
            waves.append(
                {"path": str(p.relative_to(ROOT)), "size": s.st_size, "mtimeNs": s.st_mtime_ns}
            )
    for p in [DATA / ".secrets/audio-keys.json", DATA / "settings.json", ROOT / ".env"]:
        if p.exists():
            exact.append({"path": str(p.relative_to(ROOT)), "sha256": digest(p)})
    (FOLDER / "preservation.json").write_text(
        json.dumps(
            {
                "activities": len(state["projects"]),
                "keys": len(state["keys"]),
                "exact": exact,
                "waves": waves,
            }
        ),
        encoding="utf-8",
    )
    print(
        "Preservation reference: activity/settings/key-file SHA-256 checks and",
        len(waves),
        "WAV filename/size/timestamp checks.",
        flush=True,
    )
    raise SystemExit(0)
for attempt in range(90):
    try:
        state = get("/api/state")
        if state.get("version") == "Web 1.15":
            break
    except (OSError, ValueError):
        pass
    time.sleep(2)
else:
    raise RuntimeError("Updated Studio did not become available. Existing data was not replaced.")
get("/api/batch-updates")
with urllib.request.urlopen(BASE + "/batch-updates.js", timeout=15) as response:
    assert "Add Rise / SCORM ZIPs" in response.read().decode()
before = json.loads((FOLDER / "preservation.json").read_text(encoding="utf-8"))
changed = []
for row in before["exact"]:
    p = ROOT / row["path"]
    if not p.exists() or digest(p) != row["sha256"]:
        changed.append(row["path"])
for row in before["waves"]:
    p = ROOT / row["path"]
    if not p.exists():
        changed.append(row["path"])
        continue
    s = p.stat()
    if s.st_size != row["size"] or s.st_mtime_ns != row["mtimeNs"]:
        changed.append(row["path"])
result = {
    "version": state["version"],
    "riseUploadAvailable": True,
    "activitiesBefore": before["activities"],
    "activitiesNow": len(state["projects"]),
    "keysNow": len(state["keys"]),
    "existingWavsChecked": len(before["waves"]),
    "wavCheck": "filename, size and last-write timestamp",
    "exactChecks": "SHA-256 of Activity definitions, settings, saved audio-key file and .env",
    "changedExistingFiles": changed,
    "startedConversionsOrAudio": False,
}
(FOLDER / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
if changed:
    raise RuntimeError(
        "Some existing files changed while the update was running. Review results.json; no data was replaced by the installer."
    )
if len(state["projects"]) < before["activities"] or len(state["keys"]) != before["keys"]:
    raise RuntimeError("An existing data count needs attention.")
(FOLDER / "status.txt").write_text("complete")
print(
    "Rise ZIP import installed. Existing activity definitions, recordings, settings and saved keys are preserved.",
    flush=True,
)
