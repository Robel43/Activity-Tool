"""Validate a prepared Activity Studio handoff; no network or third-party packages."""

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

try:
    from .exercise_format import THEMES, simple_errors, variation_errors, without_exercise
    from .learning_format import simulation_errors, teaching_errors
    from .video_format import video_errors, without_video
except ImportError:
    from exercise_format import THEMES, simple_errors, variation_errors, without_exercise
    from learning_format import simulation_errors, teaching_errors
    from video_format import video_errors, without_video

CATEGORIES = [
    "Daily Living Skills",
    "Community & Social Skills",
    "Health & Safety",
    "Technology Skills",
    "Communication Skills",
    "Career Awareness",
    "Financial Literacy",
]
TYPES = {
    "branch",
    "browser",
    "allocate",
    "choice",
    "sort",
    "sequence",
    "match",
    "memory",
    "build",
    "route",
    "adjust",
    "budget",
    "practice",
    "chat",
    "scan",
    "focus",
    "device",
    "pack",
    "schedule",
}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate(data, request=None):
    errors = []
    if not isinstance(data, dict):
        return ["Activity JSON must be one object."]
    errors += teaching_errors(
        data, bool(request and request.get("Mode") == "draft" and request.get("TeachConcept"))
    )
    for field in ["Title", "Goal", "Character", "CharacterDescription"]:
        if not nonempty(data.get(field)):
            errors.append(field + " is required.")
    if len(str(data.get("Title", ""))) > 160:
        errors.append("Title exceeds 160 characters.")
    if data.get("Category") not in CATEGORIES:
        errors.append("Choose one of the seven categories.")
    if data.get("Version", 1) != 1:
        errors.append("Version must be 1.")
    if data.get("Levels", "Both") not in ["Both", "Lower Level", "Level 1"]:
        errors.append("Levels must be Both, Lower Level or Level 1.")
    scenes = data.get("Scenes")
    if not isinstance(scenes, list) or len(scenes) not in [5, 6]:
        errors.append("Use five or six story scenes.")
        scenes = []
    for i, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            errors.append(f"Scene {i} must be an object.")
            continue
        for field in ["Title", "Text", "LowerText", "ImagePrompt", "Alt"]:
            if not nonempty(scene.get(field)):
                errors.append(f"Scene {i}: {field} is required.")
        if len(str(scene.get("Text", "")).split()) > 45:
            errors.append(f"Scene {i}: Level 1 text exceeds 45 words.")
        if len(str(scene.get("LowerText", "")).split()) > 30:
            errors.append(f"Scene {i}: Lower Level text exceeds 30 words.")
    questions = data.get("Questions")
    if not isinstance(questions, list) or not 3 <= len(questions) <= 6:
        errors.append("Use three to six Lower Level questions.")
        questions = []
    for i, q in enumerate(questions, 1):
        if not isinstance(q, dict):
            errors.append(f"Question {i} must be an object.")
            continue
        items = q.get("Items")
        if not nonempty(q.get("Prompt")) or not isinstance(items, list) or not 2 <= len(items) <= 4:
            errors.append(f"Question {i}: add a prompt and two to four choices.")
            continue
        if any(not isinstance(x, dict) or not nonempty(x.get("Text")) for x in items):
            errors.append(f"Question {i}: every choice needs text.")
            continue
        if sum(x.get("Correct") is True for x in items) != 1:
            errors.append(f"Question {i}: mark exactly one correct choice.")
        for f in ["CorrectFeedback", "RetryFeedback"]:
            if not nonempty(q.get(f)):
                errors.append(f"Question {i}: add {f}.")
            elif request and request.get("Mode") == "draft":
                body = re.sub(
                    r"^(?:(?:correct|try again)\b[.!,:;\s-]*)+", "", q[f].strip(), flags=re.I
                )
                if len(body.split()) > (20 if f == "CorrectFeedback" else 12):
                    errors.append(
                        f"Question {i}: use a short explanation (20 words maximum) or a very short retry hint (12 words maximum)."
                    )
    for section, allowed in [
        ("Stages", TYPES),
        ("RiseQuestions", {"dragdrop", "matching", "scenario"}),
    ]:
        stages = data.get(section)
        if not isinstance(stages, list):
            errors.append(section + " must be a list.")
            continue
        if section == "Stages" and len(stages) != 6:
            errors.append("The exercise must have exactly six stages.")
        if section == "RiseQuestions":
            if not 3 <= len(stages) <= 12:
                errors.append("Use three to twelve Level 1 interactions.")
            present = {s.get("Type") for s in stages if isinstance(s, dict)}
            if not allowed <= present:
                errors.append("Level 1 needs dragdrop, matching and scenario interactions.")
        for i, stage in enumerate(stages, 1):
            name = f"{section} {i}"
            if not isinstance(stage, dict):
                errors.append(name + " must be an object.")
                continue
            if section == "Stages" and stage.get("Theme", "neutral") not in THEMES:
                errors.append(name + ": unknown Theme.")
            if section == "Stages":
                if "Basis" in stage and stage["Basis"] not in ("concept", "story", "mixed"):
                    errors.append(name + ": Basis must be concept, story or mixed.")
                refs = stage.get("StoryScenes", [])
                if not isinstance(refs, list) or any(
                    type(n) is not int or not 1 <= n <= len(scenes) for n in refs
                ):
                    errors.append(name + ": StoryScenes must contain valid story scene numbers.")
                elif len(refs) != len(set(refs)) or len(refs) > 2:
                    errors.append(name + ": use one or two distinct relevant story scene numbers.")
                elif stage.get("Basis") in ("story", "mixed") and not refs:
                    errors.append(name + ": link the story scene needed for this example.")
                elif stage.get("Basis") == "concept" and refs:
                    errors.append(name + ": concept practice does not need story scene links.")
            if section == "Stages":
                errors += [
                    name + ": " + error
                    for error in simulation_errors(stage, data.get("Levels") != "Level 1")
                ]
            kind = stage.get("Type")
            if kind not in allowed:
                errors.append(name + ": unsupported interaction type.")
            for f in ["Title", "Instruction", "CorrectFeedback", "RetryFeedback"]:
                if not nonempty(stage.get(f)):
                    errors.append(name + ": add " + f + ".")
            items, targets = stage.get("Items"), stage.get("Targets")
            if (
                not isinstance(items, list)
                or not 2 <= len(items) <= 8
                or any(not isinstance(x, dict) or not nonempty(x.get("Text")) for x in items)
            ):
                errors.append(name + ": use two to eight text items.")
                continue
            if not isinstance(targets, list) or any(not isinstance(t, str) for t in targets):
                errors.append(name + ": Targets must be a list of strings.")
                continue
            if kind in ["choice", "scenario"] and sum(x.get("Correct") is True for x in items) != 1:
                errors.append(name + ": mark exactly one correct choice.")
            if kind in ["sort", "dragdrop", "schedule"]:
                if (
                    len(targets) < 2
                    or len(set(targets)) != len(targets)
                    or not all(nonempty(t) for t in targets)
                    or any(x.get("Target") not in targets for x in items)
                ):
                    errors.append(
                        name + ": each item needs a valid, distinct named destination group."
                    )
            if kind == "schedule" and not 2 <= len(targets) <= 3:
                errors.append(name + ": use two or three clear times or parts of the day.")
            if kind == "pack":
                if targets or any(
                    not re.fullmatch(r"(?:[1-9]|10)", str(x.get("Target", ""))) for x in items
                ):
                    errors.append(
                        name
                        + ": use empty Targets and a whole-number Item.Target from 1 to 10. Do not use medication quantities."
                    )
            if kind == "device":
                values = [x.get("Target", "") for x in items]
                if (
                    targets
                    or any(
                        not isinstance(v, str)
                        or not re.fullmatch(
                            r"(?:(?:wifi|bluetooth|focus):(on|off)|volume:(?:100|[1-9]?\d))", v
                        )
                        for v in values
                    )
                    or len({str(v).split(":")[0] for v in values}) != len(values)
                ):
                    errors.append(
                        name
                        + ": use unique practice controls: wifi:on/off, bluetooth:on/off, focus:on/off or volume:0–100; Targets is empty."
                    )
            if kind in ["match", "matching", "memory", "practice", "chat", "scan"]:
                values = [x.get("Target") for x in items]
                if not all(nonempty(t) for t in values) or len(set(values)) != len(values):
                    errors.append(name + ": use unique nonempty matching answers.")
            if kind in ["sequence", "build", "route", "focus"]:
                order = [x.get("Order") for x in items]
                if not all(type(x) is int for x in order) or sorted(order) != list(
                    range(1, len(items) + 1)
                ):
                    errors.append(name + ": number the pieces from 1 without duplicates.")
            if kind == "focus" and (
                type(stage.get("DistractionSeconds", 12)) is not int
                or not 6 <= stage.get("DistractionSeconds", 12) <= 30
            ):
                errors.append(name + ": use 6 to 30 seconds between practice notifications.")
            if (
                kind == "focus"
                and "DistractionText" in stage
                and not nonempty(stage["DistractionText"])
            ):
                errors.append(name + ": add readable notification text.")
            if kind == "adjust":
                try:
                    low, high = [int(t) for t in targets]
                    if not 0 <= low < high <= 100 or any(
                        str(int(x.get("Target", ""))) != str(x.get("Target", ""))
                        or not low <= int(x["Target"]) <= high
                        for x in items
                    ):
                        raise ValueError()
                except (ValueError, TypeError):
                    errors.append(
                        name
                        + ": use two integer Targets for the minimum/maximum and an in-range integer Target string for each control card."
                    )
            if kind == "budget":
                try:
                    from decimal import Decimal, InvalidOperation

                    def cents(value):
                        n = Decimal(str(value))
                        if not n.is_finite() or not 0 < n <= 10000 or n * 100 != int(n * 100):
                            raise ValueError()
                        return int(n * 100)

                    if len(targets) != 1:
                        raise ValueError()
                    goal = cents(targets[0])
                    values = [cents(x.get("Target")) for x in items]
                    possible = {0}
                    for v in values:
                        possible |= {n + v for n in possible}
                    if goal not in possible:
                        raise ValueError()
                except (ValueError, TypeError, InvalidOperation):
                    errors.append(
                        name
                        + ": give one reachable target amount and positive numeric Target strings for the money cards, with at most two decimal places."
                    )
    if request and request.get("SimpleExercise"):
        errors += simple_errors(data)
        if request.get("ExercisePlan"):
            errors += variation_errors(data, request["ExercisePlan"])
    if request and request.get("Mode") == "draft" and request.get("CharacterPlan"):
        plan = request["CharacterPlan"]
        if data.get("Character", "").strip() != plan["Name"]:
            errors.append(
                "Use the reserved new CharacterPlan.Name exactly; do not reuse a sample name."
            )
        if plan["Background"].casefold() not in data.get("CharacterDescription", "").casefold():
            errors.append(
                "Include the fictional CharacterPlan.Background in CharacterDescription and follow its appearance guidance consistently."
            )
        if plan.get("Gender") in ("male", "female"):
            description = data.get("CharacterDescription", "")
            person = re.search(
                re.escape(plan["Name"]) + r"\b[^.!?]*?\b(man|woman|male|female)\b",
                description,
                re.I,
            )
            expected = {"male": {"man", "male"}, "female": {"woman", "female"}}[plan["Gender"]]
            if not person or person[1].lower() not in expected:
                errors.append(
                    "Describe the main character as the planned adult man/woman and use "
                    + plan["Pronouns"]
                    + " consistently."
                )
            if re.search(
                r"\b(?:they\s*/\s*them|he\s*/\s*they|she\s*/\s*they|gender.neutral pronouns)\b",
                description,
                re.I,
            ):
                errors.append(
                    "Use the planned he/him or she/her pronouns for the individual character."
                )
    if request:
        if data.get("Title", "").strip() != request.get("Title", "").strip():
            errors.append("The result title does not match the request.")
        if request.get("Category") != "Choose automatically" and data.get(
            "Category"
        ) != request.get("Category"):
            errors.append("The result category does not match the request.")
        if request.get("Scenes") and len(scenes) != request["Scenes"]:
            errors.append("The scene count does not match the request.")
        if data.get("Levels", "Both") != request.get("Levels"):
            errors.append("Levels does not match the request.")
    if isinstance(data.get("Scenes"), list) and all(isinstance(s, dict) for s in data["Scenes"]):
        errors.extend(
            video_errors(
                data,
                required=bool(request and request.get("RequireVideoScripts")),
                require_opening=bool(request and request.get("Mode") in ("draft", "video")),
            )
        )
    return errors


def dimensions(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data.startswith(b"\xff\xd8"):
        i = 2
        while i + 4 <= len(data):
            if data[i] != 255:
                i += 1
                continue
            while i < len(data) and data[i] == 255:
                i += 1
            if i >= len(data):
                break
            marker = data[i]
            i += 1
            if marker in [0xD8, 0xD9] or 0xD0 <= marker <= 0xD7:
                continue
            if i + 2 > len(data):
                break
            length = int.from_bytes(data[i : i + 2], "big")
            if marker in [
                0xC0,
                0xC1,
                0xC2,
                0xC3,
                0xC5,
                0xC6,
                0xC7,
                0xC9,
                0xCA,
                0xCB,
                0xCD,
                0xCE,
                0xCF,
            ] and i + 7 <= len(data):
                h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                return w, h
            if length < 2:
                break
            i += length
    raise ValueError("not a supported PNG/JPEG image")


def content_only(data):
    result = {k: v for k, v in data.items() if k not in ["Reviewed", "ReviewedFingerprint"]}
    result["Scenes"] = [
        {k: v for k, v in s.items() if k not in ["ImageFile", "ImageFingerprint", "ImageApproved"]}
        for s in data["Scenes"]
    ]
    if isinstance(result.get("VideoScripts"), dict):
        result["VideoScripts"] = {
            key: {k: v for k, v in script.items() if k != "SourceFingerprint"}
            for key, script in result["VideoScripts"].items()
        }
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--request", required=True)
    ap.add_argument("--finish", action="store_true")
    args = ap.parse_args()
    root = Path(args.request).resolve()
    request = json.loads((root / "request.json").read_text(encoding="utf-8-sig"))
    if request.get("Version") != 1 or not re.fullmatch(
        r"[a-f0-9]{32}", request.get("RequestId", "")
    ):
        raise ValueError("not an Activity companion request")
    folder = root / "results"
    file = folder / "activity.json"
    if file.is_symlink() or file.stat().st_size > 4_000_000:
        raise ValueError("invalid or oversized activity.json")
    raw = file.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    errors = validate(data, request)
    if not errors and request.get("Mode") == "images":
        snapshot = json.loads((root / "snapshot.json").read_text(encoding="utf-8-sig"))
        if content_only(snapshot) != content_only(data):
            errors.append(
                "Image-only request changed the Activity content. Restore snapshot.json exactly."
            )
    if not errors and request.get("Mode") == "video":
        snapshot = json.loads((root / "snapshot.json").read_text(encoding="utf-8-sig"))
        if without_video(snapshot) != without_video(data):
            errors.append(
                "Video-only request changed the story or other Activity content. Preserve snapshot.json and change only VideoScripts."
            )
    if not errors and request.get("Mode") == "review":
        try:
            from .review_format import review_errors
        except ImportError:
            from review_format import review_errors
        snapshot = json.loads((root / "snapshot.json").read_text(encoding="utf-8-sig"))
        errors += review_errors(snapshot, data, request.get("ReviewAreas", []))
    if not errors and request.get("Mode") == "exercise":
        snapshot = json.loads((root / "snapshot.json").read_text(encoding="utf-8-sig"))
        if without_exercise(snapshot) != without_exercise(data):
            errors.append("Exercise-only request changed other content. Change only Stages.")
    hashes, images = {}, {}
    image_folder = folder / "images"
    if image_folder.exists():
        if image_folder.is_symlink():
            errors.append("Linked image folders are not supported.")
        else:
            for image in image_folder.iterdir():
                match = re.fullmatch(r"scene[_ -]?0?([1-6])\.(png|jpe?g)", image.name, re.I)
                if not match:
                    continue
                scene = int(match[1])
                if scene > len(data.get("Scenes", [])):
                    continue
                if scene in images:
                    errors.append(f"Scene {scene} has duplicate images.")
                    continue
                if image.is_symlink() or image.stat().st_size > 32 * 1024 * 1024:
                    errors.append(f"Scene {scene} image is linked or too large.")
                    continue
                try:
                    blob = image.read_bytes()
                    w, h = dimensions(blob)
                    if w <= h or w < 300 or h < 200:
                        raise ValueError("use a landscape image at least 300 by 200 pixels")
                    images[scene] = image.name
                    hashes[image.name] = hashlib.sha256(blob).hexdigest()
                except ValueError as exc:
                    errors.append(f"Scene {scene}: {exc}")
    if (
        request.get("Mode") == "review"
        and hashes
        and "images" not in request.get("ReviewAreas", [])
    ):
        errors.append("This review does not allow scene image replacements.")
    if errors:
        print(
            "Activity needs corrections:\n" + "\n".join("- " + e for e in errors), file=sys.stderr
        )
        return 1
    missing = (
        []
        if request.get("Mode") in ("video", "exercise", "edit", "review")
        else [n for n in range(1, len(data["Scenes"]) + 1) if n not in images]
    )
    marker = {
        "Version": 1,
        "RequestId": request["RequestId"],
        "Status": "partial" if missing else "complete",
        "ContentHash": hashlib.sha256(raw).hexdigest(),
        "ImageHashes": hashes,
        "MissingImages": missing,
    }
    if args.finish:
        temp = folder / "ready.json.partial"
        temp.write_text(json.dumps(marker, indent=2), encoding="utf-8")
        os.replace(temp, folder / "ready.json")
    print(
        f"Content valid; {len(images)} landscape images; {len(missing)} missing."
        + (" Activity Studio can load the result." if args.finish else "")
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print("Validation could not finish: " + str(exc), file=sys.stderr)
        sys.exit(1)
