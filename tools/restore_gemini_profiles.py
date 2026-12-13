"""Restore the original Gemini metadata declared by the user; never generate audio."""

import hashlib
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data/local-ai-setup/gemini-profile-fix"
plan = json.loads((FOLDER / "plan.json").read_text())
base = "http://127.0.0.1:8765"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def api(path, body=None):
    raw = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        base + path,
        data=raw,
        headers={"Content-Type": "application/json", "X-Requested-With": "ActivityStudio"},
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(json.load(error).get("error", "Studio needs attention.")) from None


if "--capture" in sys.argv:
    rows = []
    for pid in plan["projects"]:
        root = ROOT / "data/projects" / pid
        saved = FOLDER / "metadata-backup" / pid
        saved.mkdir(parents=True, exist_ok=True)
        if not (saved / "meta.json").exists():
            shutil.copy2(root / "meta.json", saved / "meta.json")
        for p in [root / "activity.json", *root.rglob("*.wav")]:
            rows.append({"path": str(p.relative_to(ROOT / "data")), "sha256": digest(p)})
    key = ROOT / "data/.secrets/audio-keys.json"
    rows.append({"path": str(key.relative_to(ROOT / "data")), "sha256": digest(key)})
    (FOLDER / "preservation.json").write_text(json.dumps(rows))
    print("Preservation reference and original metadata backups saved.")
    raise SystemExit(0)
for attempt in range(60):
    try:
        state = api("/api/state")
        break
    except (OSError, RuntimeError):
        time.sleep(2)
else:
    raise RuntimeError("Studio did not restart. Existing data is preserved.")
s = state["settings"]
profile = {
    "engine": s.get("engine", "gemini"),
    "voice": s["voice"],
    "speed": 1.0,
    "modelVersion": s["model"],
    "styleHash": hashlib.sha256(s["style"].encode()).hexdigest().upper(),
}
if profile != plan["profile"]:
    raise RuntimeError(
        "Audio preferences changed. Confirm the original voice manually in each Activity."
    )
results = []
for pid in plan["projects"]:
    meta = json.loads((ROOT / "data/projects" / pid / "meta.json").read_text(encoding="utf-8-sig"))
    if meta.get("activeAudio", {}).get("profile") == plan["profile"]:
        result = {"id": pid, "alreadyConfirmed": True}
    else:
        snap = api(
            "/api/projects/" + pid + "/audio/confirm-legacy-voice", {"profileId": plan["profileId"]}
        )
        result = {
            "id": pid,
            "title": snap["project"]["Title"],
            "confirmed": not snap["audioProfile"]["differs"]
            and not snap["audioProfile"]["unknown"],
        }
        if not result["confirmed"]:
            raise RuntimeError(
                "The voice profile still differs. Existing recordings are preserved."
            )
    results.append(result)
    print("Original Gemini voice confirmed for " + pid, flush=True)
changed = []
for record in json.loads((FOLDER / "preservation.json").read_text()):
    p = ROOT / "data" / record["path"]
    if not p.exists() or digest(p) != record["sha256"]:
        changed.append(record["path"])
report = {"projects": results, "changedExistingFiles": changed, "audioGenerationStarted": False}
(FOLDER / "results.json").write_text(json.dumps(report, indent=2))
if changed:
    raise RuntimeError(
        "Some content changed during verification; review results.json. No audio generation was started by this repair."
    )
print(
    "All existing activity text, WAVs and saved audio keys are unchanged. The audio queue has not been resumed."
)
(FOLDER / "status.txt").write_text("complete")
