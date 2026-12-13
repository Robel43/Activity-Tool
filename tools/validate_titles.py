"""Portable, stdlib-only validation of AI title results; no model or key access."""

import argparse
import difflib
import hashlib
import json
import re
import unicodedata
from pathlib import Path


def key(text):
    text = unicodedata.normalize("NFKD", text).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def similar(a, b):
    a, b = key(a), key(b)
    return (
        a == b
        or difflib.SequenceMatcher(None, a, b).ratio() >= 0.93
        or set(a.split()) == set(b.split())
    )


def validate(data, brief, extra_excluded=()):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("Titles"), list)
        or len(data["Titles"]) != 21
    ):
        return ["Return exactly 21 title suggestions, three per category."]
    counts = {c: 0 for c in brief["Categories"]}
    seen = []
    errors = []
    excluded = list(brief.get("ExcludedTitles", [])) + list(extra_excluded)
    for item in data["Titles"]:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(k), str) and item[k].strip() for k in ("Category", "Title", "Goal")
        ):
            errors.append("Each suggestion needs a Category, Title and Goal.")
            continue
        title = item["Title"].strip()
        if len(title) > 160 or len(item["Goal"]) > 500 or any(c in title for c in "\n\r<>"):
            errors.append("Use plain short titles (up to 160 characters) and goals (up to 500).")
            continue
        if item["Category"] not in counts:
            errors.append("Use only the requested category names.")
            continue
        counts[item["Category"]] += 1
        if any(similar(title, old) for old in excluded + seen):
            errors.append("Replace the repeated or nearly identical title: " + title)
        seen.append(title)
    if any(n != 3 for n in counts.values()):
        errors.append("Provide exactly three titles in each requested category.")
    return errors


def finish(root):
    brief = json.loads((root / "request.json").read_text(encoding="utf-8-sig"))
    raw = (root / "results/titles.json").read_bytes()
    if len(raw) > 100_000:
        raise ValueError("Title result exceeds 100 KB.")
    errors = validate(json.loads(raw), brief)
    if errors:
        raise ValueError("\n".join(errors))
    marker = {
        "RequestId": brief["RequestId"],
        "ContentHash": hashlib.sha256(raw).hexdigest().upper(),
        "Kind": "titles",
    }
    target = root / "results/ready.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(marker), encoding="utf-8")
    temporary.replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--finish", action="store_true")
    args = parser.parse_args()
    try:
        finish(args.request.resolve())
        print("AI title suggestions validated.")
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, str(error) + "\n")
