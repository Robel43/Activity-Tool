"""Portable scope checks for corrections to an existing Activity."""

import copy

AREAS = {"brief", "story", "questions", "exercise", "video", "images"}


def normalize(p):
    p = copy.deepcopy(p)
    for key in ("Reviewed", "ReviewedFingerprint"):
        p.pop(key, None)
    for scene in p.get("Scenes", []):
        for key in ("ImageFile", "ImageFingerprint", "ImageApproved"):
            scene.pop(key, None)
    for script in p.get("VideoScripts", {}).values():
        script.pop("SourceFingerprint", None)
    return p


def differences(before, after, path=""):
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        return [
            change
            for key in sorted(set(before) | set(after))
            for change in differences(
                before.get(key), after.get(key), path + "." + key if path else key
            )
        ]
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        return [
            change
            for i, (a, b) in enumerate(zip(before, after))
            for change in differences(a, b, path + "." + str(i))
        ]
    return [{"path": path, "before": before, "after": after}]


def permitted(path, areas):
    bits = path.split(".")
    root = bits[0]
    if root in (
        "Title",
        "Category",
        "Goal",
        "Character",
        "CharacterDescription",
        "Notes",
        "Levels",
    ):
        return "brief" in areas or root == "CharacterDescription" and "images" in areas
    if root in ("Questions", "RiseQuestions"):
        return "questions" in areas
    if root == "ConceptTeaching":
        return "story" in areas
    if root == "ExerciseIntro":
        return "exercise" in areas
    if root == "Stages":
        return "exercise" in areas
    if root == "VideoScripts":
        return "video" in areas
    if root == "Scenes" and len(bits) >= 3:
        return (
            bits[2] in ("Title", "Text", "LowerText", "Alt")
            and "story" in areas
            or bits[2] in ("ImagePrompt", "Alt")
            and "images" in areas
        )
    return False


def review_errors(before, after, areas):
    if not isinstance(areas, list) or not areas or any(x not in AREAS for x in areas):
        return ["Choose the Activity sections allowed to change."]
    denied = [
        x["path"]
        for x in differences(normalize(before), normalize(after))
        if not permitted(x["path"], areas)
    ]
    return (
        [
            "The correction changed protected content: "
            + ", ".join(denied[:12])
            + ". Change only the selected review sections."
        ]
        if denied
        else []
    )
