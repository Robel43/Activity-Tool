"""Simple exercise design contracts and exercise-only snapshot comparison."""

import copy

THEMES = {
    "neutral",
    "home",
    "shop",
    "travel",
    "conversation",
    "work",
    "device",
    "wellbeing",
    "money",
}


def without_exercise(p):
    result = copy.deepcopy(p)
    for k in ("Stages", "Reviewed", "ReviewedFingerprint"):
        result.pop(k, None)
    for scene in result.get("Scenes", []):
        for k in ("ImageFile", "ImageApproved", "ImageFingerprint"):
            scene.pop(k, None)
    return result


def simple_errors(p):
    errors = []
    stages = p.get("Stages", [])
    if not isinstance(stages, list):
        return errors
    if sum(isinstance(s, dict) and s.get("Basis") == "concept" for s in stages) < 2:
        errors.append(
            "Include at least two concept-practice stages that do not require remembering the story."
        )
    if sum(isinstance(s, dict) and s.get("Basis") in ("story", "mixed") for s in stages) < 2:
        errors.append("Include at least two story-example stages alongside concept practice.")
    if len({s.get("Type") for s in stages if isinstance(s, dict)}) < 4:
        errors.append("Use at least four relevant mechanics across the six stages.")
    if not any(
        isinstance(s, dict)
        and s.get("Type")
        in ("chat", "scan", "focus", "device", "pack", "schedule", "branch", "browser", "allocate")
        for s in stages
    ):
        errors.append(
            "Include a title-relevant simulation: messaging, inspection, practice phone, packing, planner or focus desk."
        )
    for i, s in enumerate(stages, 1):
        if not isinstance(s, dict):
            continue
        name = f"Stage {i}: "
        basis = s.get("Basis")
        refs = s.get("StoryScenes")
        if basis not in ("concept", "story", "mixed"):
            errors.append(name + "set Basis to concept, story or mixed.")
        valid_refs = isinstance(refs, list) and all(
            type(n) is int and 1 <= n <= len(p.get("Scenes", [])) for n in refs
        )
        if not valid_refs or len(refs) != len(set(refs)):
            errors.append(name + "StoryScenes must be a list of unique valid scene numbers.")
        elif basis in ("story", "mixed") and not 1 <= len(refs) <= 2:
            errors.append(
                name
                + "link the one or two exact story scenes needed as a memory reminder; split unrelated examples across stages."
            )
        elif basis == "concept" and refs:
            errors.append(name + "concept practice must not require story scene references.")
        if not isinstance(s.get("Items"), list) or not isinstance(s.get("Targets"), list):
            continue
        layouts = {
            "branch": {"portrait"},
            "browser": {"bookmarks"},
            "allocate": {"pots"},
            "chat": {"messenger", "inbox"},
            "scan": {"radar", "inspection"},
            "focus": {"desk"},
            "sort": {"baskets", "shelves", "delivery"},
            "match": {"connect", "toolkit"},
            "build": {"speech", "message"},
            "sequence": {"path", "timeline", "notebook"},
            "route": {"route"},
            "adjust": {"dial"},
            "budget": {"wallet"},
            "device": {"settings"},
            "pack": {"packing"},
            "schedule": {"planner"},
        }
        if s.get("Type") in ("chat", "scan") and any(
            x.get("Correct") is True for x in s["Items"] if isinstance(x, dict)
        ):
            errors.append(
                name
                + "every message or scan point is part of the task; do not add MCQ answer flags."
            )
        if s.get("Type") in ("choice", "practice"):
            errors.append(
                name + "avoid MCQs and answer-picking practice; use a practical game or simulation."
            )
        if s.get("Layout") not in layouts.get(s.get("Type"), set()):
            errors.append(name + "choose a supported game Layout.")
        if s.get("Type") == "memory":
            errors.append(name + "hidden memory cards are removed.")
        if len(s["Items"]) > (
            6 if s.get("Type") == "branch" and p.get("Levels") == "Level 1" else 4
        ):
            errors.append(
                name
                + "keep the board to at most four short tasks/items; three or four may be visible together."
            )
        if (
            p.get("Levels") != "Level 1"
            and s.get("Type") in ("sequence", "route", "focus")
            and len(s["Items"]) > 3
        ):
            errors.append(
                name
                + "Level 0 (Lower Level) step activities have at most three cards; combine related actions meaningfully."
            )
        if s.get("Type") == "sort" and len(s["Targets"]) > 3:
            errors.append(name + "use two or three destination groups.")
        if isinstance(s.get("Instruction"), str) and len(s["Instruction"].split()) > 12:
            errors.append(
                name
                + "use one short task instruction, up to 12 words. Studio adds the controls separately."
            )
        if any(
            (isinstance(x.get("Text"), str) and len(x["Text"].split()) > 30)
            or (isinstance(x.get("Target"), str) and len(x["Target"].split()) > 25)
            for x in s["Items"]
            if isinstance(x, dict)
        ):
            errors.append(
                name
                + "keep item wording short (up to 30 words for a situation, 25 for a response)."
            )
        if s.get("Theme") not in THEMES:
            errors.append(name + "choose a supported title-relevant Theme.")
        if not isinstance(s.get("DesignNote"), str) or not s["DesignNote"].strip():
            errors.append(name + "explain why this interaction fits the title in DesignNote.")
    return errors


def variation_errors(p, plan):
    def signature(stages):
        return sorted(
            (s.get("Type", ""), s.get("Layout", "")) for s in stages if isinstance(s, dict)
        )

    current = signature(p.get("Stages", []))
    return (
        [
            "Choose a different mix of title-relevant game interactions; this complete design combination was used recently."
        ]
        if any(current == signature(old) for old in plan.get("RecentDesigns", []))
        else []
    )
