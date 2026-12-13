"""Summarize passive timing logs without reading activity content or credentials."""

import argparse
import json
import math
import os
import time
from collections import defaultdict
from pathlib import Path


def summarize(folder, days=7):
    cutoff = time.time() - days * 86400
    groups = defaultdict(list)
    invalid = 0
    for file in sorted(Path(folder).glob("performance.jsonl*")):
        if file.is_symlink() or not file.is_file():
            continue
        with file.open(encoding="utf-8") as source:
            for line in source:
                try:
                    row = json.loads(line)
                    if row["time"] < cutoff:
                        continue
                    elapsed = float(row["elapsed_ms"])
                    if not math.isfinite(elapsed) or elapsed < 0:
                        raise ValueError("Invalid timing")
                    key = tuple(str(row.get(k, "")) for k in ("event", "route", "engine", "step"))
                    groups[key].append(
                        (elapsed, row.get("response_bytes", 0), row.get("status", 0))
                    )
                except (ValueError, TypeError, KeyError, AttributeError):
                    invalid += 1
    rows = []
    for key, samples in sorted(groups.items()):
        values = sorted(s[0] for s in samples)
        rows.append(
            {
                "event": key[0],
                "route": key[1],
                "engine": key[2],
                "step": key[3],
                "count": len(values),
                "p50_ms": values[math.ceil(len(values) * 0.5) - 1],
                "p95_ms": values[math.ceil(len(values) * 0.95) - 1],
                "max_ms": values[-1],
                "over_one_second": sum(v > 1000 for v in values),
                "declared_response_bytes": sum(s[1] for s in samples),
                "http_errors": sum(s[2] >= 400 for s in samples),
            }
        )
    return {"days": days, "invalid_lines": invalid, "groups": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=float, default=7)
    parser.add_argument("--logs", type=Path)
    args = parser.parse_args()
    if not math.isfinite(args.days) or args.days <= 0:
        parser.error("--days must be positive")
    data = Path(os.environ.get("ACTIVITY_DATA", Path(__file__).resolve().parents[1] / "data"))
    print(json.dumps(summarize(args.logs or data / "logs", args.days), indent=2))


if __name__ == "__main__":
    main()
