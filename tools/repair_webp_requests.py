"""Retry only image preparation failures; never enqueue AI or generate audio."""

import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data/local-ai-setup/webp-fix-install"
plan = json.loads((FOLDER / "repair-plan.json").read_text(encoding="utf-8"))
bid = plan["batchId"]
record = json.loads(
    (ROOT / "data/batch-updates" / bid / "batch.json").read_text(encoding="utf-8-sig")
)
wanted = {i["id"]: i["requestId"] for i in plan["items"]}
healthy = {}
for item in record["items"]:
    rid = item.get("requestId")
    if not rid:
        continue
    if item["id"] in wanted:
        folder = ROOT / "data/requests" / rid
        if (
            (folder / ".runner-claim").exists()
            or (folder / ".runner-queued").exists()
            or (folder / "results/ready.json").exists()
        ):
            raise RuntimeError(
                "A previously failed request is now active or finished. Keep its work and retry manually."
            )
    else:
        healthy[rid] = hashlib.sha256(
            (ROOT / "data/requests" / rid / "request.json").read_bytes()
        ).hexdigest()
url = "http://127.0.0.1:8765/api/batch-updates/" + bid + "/prepare"
body = json.dumps({"items": list(wanted), "runner": False}).encode()
request = urllib.request.Request(
    url,
    data=body,
    headers={"Content-Type": "application/json", "X-Requested-With": "ActivityStudio"},
)
try:
    with urllib.request.urlopen(request, timeout=900) as response:
        result = json.load(response)
except urllib.error.HTTPError as error:
    raise RuntimeError(json.load(error).get("error", "Preparation could not complete.")) from None
repaired = []
failed = []
for item in result["items"]:
    if item["id"] not in wanted:
        continue
    assert item["requestId"] == wanted[item["id"]], "The repair must reuse the existing request."
    if item.get("errors"):
        failed.append({"title": item["title"], "errors": item["errors"]})
    else:
        repaired.append({"title": item["title"], "requestId": item["requestId"]})
for rid, expected in healthy.items():
    assert (
        hashlib.sha256((ROOT / "data/requests" / rid / "request.json").read_bytes()).hexdigest()
        == expected
    ), "A healthy request changed."
report = {
    "repaired": repaired,
    "failed": failed,
    "healthyRequestsUnchanged": len(healthy),
    "newRequestIdsCreated": False,
    "queuedAiOrAudio": False,
}
(FOLDER / "repair-results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
if failed:
    raise RuntimeError("Some preparation still needs attention; review the updated batch rows.")
print(
    "Repaired",
    len(repaired),
    "failed preparations using the same request IDs. Other requests were kept. No AI or audio jobs were queued.",
    flush=True,
)
