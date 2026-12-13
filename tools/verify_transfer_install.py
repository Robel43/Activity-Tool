"""Preservation checks for the Title generator installation; never prints saved secrets."""

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FOLDER = DATA / "local-ai-setup/transfer-install"
BASE = "http://127.0.0.1:8765"


def get(path, timeout=45):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as response:
        return json.load(response)


def wait_for_studio(version=None):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            state = get("/api/state", timeout=15)
            if version is None or state.get("version") == version:
                return state
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError(
        "Studio did not become ready. Check Docker Desktop and run the installer again; existing data is preserved."
    )


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as source:
        for block in iter(lambda: source.read(1024**2), b""):
            h.update(block)
    return h.hexdigest()


def capture():
    state = wait_for_studio()
    if state.get("queue", {}).get("active"):
        raise RuntimeError(
            "An audio job is running. Wait for it to finish, or pause after its current recording, then run the installer again."
        )
    for p in state["projects"]:
        if (get("/api/projects/" + p["id"] + "/job").get("job") or {}).get("running"):
            raise RuntimeError(
                "An individual audio job is running. Pause it after its current recording before installing."
            )
    exact = []
    waves = []
    for root in (DATA / "projects").iterdir():
        if not (root / "activity.json").is_file():
            continue
        for file in [
            root / "activity.json",
            root / "meta.json",
            *list((root / "images").glob("*")),
        ]:
            if file.is_file():
                exact.append({"path": str(file.relative_to(ROOT)), "sha256": digest(file)})
        for file in root.rglob("*.wav"):
            stat = file.stat()
            waves.append(
                {
                    "path": str(file.relative_to(ROOT)),
                    "size": stat.st_size,
                    "mtimeNs": stat.st_mtime_ns,
                }
            )
    for file in [DATA / "settings.json", DATA / ".secrets/audio-keys.json", ROOT / ".env"]:
        if file.is_file():
            exact.append({"path": str(file.relative_to(ROOT)), "sha256": digest(file)})
    requests = [p.name for p in (DATA / "requests").iterdir() if (p / "request.json").is_file()]
    FOLDER.mkdir(parents=True, exist_ok=True)
    record = {
        "activities": len(state["projects"]),
        "keys": len(state["keys"]),
        "exact": exact,
        "waves": waves,
        "requests": requests,
    }
    (FOLDER / "preservation.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    (FOLDER / "status.txt").write_text("preservation captured", encoding="utf-8")
    print(
        f"Captured {record['activities']} Activities, {record['keys']} saved keys and {len(waves)} WAV file records.",
        flush=True,
    )
    print(
        "Activity definitions, project metadata, images and settings use SHA-256; WAV checks use filename, size and timestamp.",
        flush=True,
    )


def verify(version="Web 1.19"):
    state = wait_for_studio(version)
    status = get("/api/studio-status")
    with urllib.request.urlopen(BASE + "/project-transfer.js", timeout=15) as response:
        assert "importProjectTransfer" in response.read().decode("utf-8")
    plans = get("/api/title-plans")
    assert isinstance(plans, list), "Title suggestions endpoint is unavailable."
    with urllib.request.urlopen(BASE + "/title-generator.js", timeout=15) as response:
        assert "createTitleActivities" in response.read().decode("utf-8")
    assert isinstance(status.get("notifications"), list), "Status notifications are unavailable."
    with urllib.request.urlopen(BASE + "/studio-ui.js", timeout=15) as response:
        js = response.read().decode("utf-8")
        assert "updateAudioSelection" in js and "reviewDisplayedImage" in js
    with urllib.request.urlopen(BASE + "/studio-ui.css", timeout=15) as response:
        assert "audio-selectbar" in response.read().decode("utf-8")
    before = json.loads((FOLDER / "preservation.json").read_text(encoding="utf-8"))
    changed = []
    for row in before["exact"]:
        file = ROOT / row["path"]
        if not file.is_file() or digest(file) != row["sha256"]:
            changed.append(row["path"])
    for row in before["waves"]:
        file = ROOT / row["path"]
        if not file.is_file():
            changed.append(row["path"])
            continue
        stat = file.stat()
        if stat.st_size != row["size"] or stat.st_mtime_ns != row["mtimeNs"]:
            changed.append(row["path"])
    missing_requests = [
        rid
        for rid in before["requests"]
        if not (DATA / "requests" / rid / "request.json").is_file()
    ]
    result = {
        "version": state["version"],
        "activitiesBefore": before["activities"],
        "activitiesNow": len(state["projects"]),
        "keysBefore": before["keys"],
        "keysNow": len(state["keys"]),
        "existingWavsChecked": len(before["waves"]),
        "wavCheck": "filename, size and timestamp",
        "sha256FilesChecked": len(before["exact"]),
        "changedExistingFiles": changed,
        "missingRequests": missing_requests,
        "uiAssetsAvailable": True,
        "startedGeneration": False,
    }
    (FOLDER / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if changed or missing_requests:
        raise RuntimeError(
            "An existing file changed during installation. Review results.json; the installer did not overwrite Activity data."
        )
    if len(state["projects"]) < before["activities"] or len(state["keys"]) != before["keys"]:
        raise RuntimeError(
            "An existing data count needs attention. The original preservation reference is kept."
        )
    (FOLDER / "status.txt").write_text("complete", encoding="utf-8")
    print(
        "Title generator installed. Existing Activities, images, recordings and audio keys are preserved.",
        flush=True,
    )
    print("Reload Studio with Ctrl+F5 to load the new interface.", flush=True)


if __name__ == "__main__":
    try:
        capture() if "--capture" in sys.argv else verify()
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
