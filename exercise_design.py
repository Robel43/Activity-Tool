"""Title-relevant design suggestions informed by recent Activity designs."""

import hashlib
import random


def plan(core, brief):
    from game_rules import LAYOUTS

    recent = []
    for row in core.list_projects()[:8]:
        try:
            p = core.read_json(core.project_dir(row["id"]) / "activity.json")
            if p.get("Kind") == "audio":
                continue
            recent.append([{"Type": s["Type"], "Layout": s.get("Layout", "")} for s in p["Stages"]])
        except (OSError, ValueError, KeyError):
            continue
    category = brief.get("Category", "")
    pools = {
        "Technology Skills": [
            "device",
            "scan",
            "chat",
            "schedule",
            "sequence",
            "match",
            "sort",
            "build",
        ],
        "Financial Literacy": [
            "budget",
            "pack",
            "schedule",
            "sequence",
            "sort",
            "chat",
            "scan",
            "match",
        ],
        "Health & Safety": [
            "scan",
            "sequence",
            "chat",
            "build",
            "sort",
            "route",
            "schedule",
            "match",
        ],
        "Communication Skills": ["chat", "build", "match", "schedule", "scan", "sequence", "sort"],
        "Career Awareness": [
            "schedule",
            "pack",
            "chat",
            "sequence",
            "scan",
            "sort",
            "match",
            "build",
        ],
        "Community & Social Skills": [
            "chat",
            "route",
            "schedule",
            "build",
            "scan",
            "sequence",
            "match",
            "sort",
        ],
    }
    pool = pools.get(
        category,
        ["pack", "schedule", "scan", "chat", "sequence", "sort", "match", "build", "route"],
    )
    if category == "Technology Skills":
        pool = ["browser", "branch"] + pool
    elif category == "Financial Literacy":
        pool = ["allocate", "branch"] + pool
    else:
        pool = ["branch"] + pool
    seed = int(hashlib.sha256((brief.get("Title", "") + str(recent)).encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    usage = {
        kind: sum((s["Type"] == kind for design in recent[:5] for s in design)) for kind in pool
    }
    ranked = sorted(pool, key=lambda kind: (usage[kind], rng.random()))
    chosen = ranked[:6]
    simulations = {
        "chat",
        "scan",
        "focus",
        "device",
        "pack",
        "schedule",
        "branch",
        "browser",
        "allocate",
    }
    if not simulations.intersection(chosen):
        chosen[-1] = next((k for k in pool if k in simulations))
    suggestions = []
    for kind in chosen:
        counts = {
            layout: sum((s["Layout"] == layout for design in recent[:5] for s in design))
            for layout in LAYOUTS[kind]
        }
        layout = min(LAYOUTS[kind], key=lambda value: (counts[value], rng.random()))
        suggestions.append({"Type": kind, "Layout": layout})
    intros = ["mission", "passport", "studio"]
    previous = []
    for row in core.list_projects()[:3]:
        try:
            previous.append(
                core.read_json(core.project_dir(row["id"]) / "activity.json").get("ExerciseIntro")
            )
        except (OSError, ValueError):
            pass
    pending = sorted(
        (core.DATA / "requests").glob("*/request.json"),
        key=lambda file: file.stat().st_mtime_ns,
        reverse=True,
    )[:5]
    for file in reversed(pending):
        try:
            reserved = core.read_json(file).get("ExercisePlan", {}).get("Intro")
            if reserved:
                previous.insert(0, reserved)
        except (OSError, ValueError):
            pass
    eligible = [value for value in intros if not previous or value != previous[0]]
    intro = min(eligible, key=lambda value: (previous.count(value), rng.random()))
    return {
        "Intro": intro,
        "Suggestions": suggestions,
        "RecentDesigns": recent[:5],
        "Guidance": "Choose interactions for this title and learning goal. Use the suggestions when suitable; adapt when needed. Do not repeat a recent complete combination, even in a different order. Use actual game environments, not only different colours. Include a new practical type (branch, browser or allocate) when it suits the title. Browser is a save/leave/reopen playground; allocate distributes real money notes among pots; branch uses realistic character reactions and meaningful action consequences, never trivia MCQs. Timed distractions only for attention goals. Keep six stages, short instructions, WAV audio and Level 0 limits.",
    }
