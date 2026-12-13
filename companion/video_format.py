"""Shared five-scene presenter-script format and story grounding checks."""

import copy
import hashlib
import json
import re

LEVELS = {"LowerLevel": "Lower Level", "Level1": "Level 1"}


def selected_levels(p):
    return (
        ["LowerLevel"]
        if p.get("Levels") == "Lower Level"
        else ["Level1"] if p.get("Levels") == "Level 1" else list(LEVELS)
    )


def story_signature(p, key):
    source = {
        k: p.get(k, "") for k in ("Title", "Category", "Goal", "Character", "CharacterDescription")
    }
    field = "LowerText" if key == "LowerLevel" else "Text"
    source["Scenes"] = [{"Title": s["Title"], "Text": s[field]} for s in p["Scenes"]]
    return (
        hashlib.sha256(
            json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        )
        .hexdigest()
        .upper()
    )


def clean_script(script):
    return {
        "Presenter": script["Presenter"],
        "OnScreenVisuals": script["OnScreenVisuals"],
        "Scenes": [
            {k: s[k] for k in ("Title", "Speech", "VisualDirection", "StoryScenes")}
            for s in script["Scenes"]
        ],
    }


def bind_scripts(p):
    for key, script in p.get("VideoScripts", {}).items():
        p["VideoScripts"][key] = {
            **clean_script(script),
            "SourceFingerprint": story_signature(p, key),
        }


def video_opening(p):
    return "Hi, today we are going to learn about " + p.get("Title", "").strip().rstrip(".!?") + "."


def video_errors(p, required=False, require_opening=False):
    errors = []
    scripts = p.get("VideoScripts", {})
    if not isinstance(scripts, dict):
        return ["VideoScripts must be an object with LowerLevel and/or Level1 scripts."]
    if required:
        for key in selected_levels(p):
            if key not in scripts:
                errors.append(LEVELS[key] + ": prepare a presenter video script.")
    originals = {
        re.sub(r"\s+", " ", s.get(f, "")).strip().strip('"“”')
        for s in p.get("Scenes", [])
        for f in ("Text", "LowerText")
    }
    for key, script in scripts.items():
        name = LEVELS.get(key, "Video script")
        if key not in LEVELS:
            errors.append("Use LowerLevel or Level1 for a video script.")
            continue
        if not isinstance(script, dict):
            errors.append(name + ": video script must be an object.")
            continue
        for f in ("Presenter", "OnScreenVisuals"):
            if not isinstance(script.get(f), str) or not script[f].strip():
                errors.append(name + ": add " + f + ".")
        scenes = script.get("Scenes")
        if not isinstance(scenes, list) or len(scenes) != 5:
            errors.append(
                name
                + ": use five video scenes: introduction, three teaching sections and Activity Summary."
            )
            continue
        covered = set()
        words = 0
        for i, s in enumerate(scenes):
            if not isinstance(s, dict):
                errors.append(name + f": video scene {i+1} is incomplete.")
                continue
            for f in ("Title", "Speech", "VisualDirection"):
                if not isinstance(s.get(f), str) or not s[f].strip():
                    errors.append(name + f": video scene {i+1} needs " + f + ".")
            speech = s.get("Speech", "")
            if isinstance(speech, str):
                words += len(speech.split())
                if re.sub(r"\s+", " ", speech).strip().strip('"“”') in originals:
                    errors.append(
                        name
                        + f": rewrite video scene {i+1} as presenter narration instead of copying a complete story scene."
                    )
            refs = s.get("StoryScenes")
            if (
                not isinstance(refs, list)
                or not refs
                or any(type(n) is not int or not 1 <= n <= len(p.get("Scenes", [])) for n in refs)
            ):
                errors.append(name + f": link video scene {i+1} to valid story scene numbers.")
            elif i in (1, 2, 3):
                covered.update(refs)
        first = scenes[0] if isinstance(scenes[0], dict) else {}
        last = scenes[-1] if isinstance(scenes[-1], dict) else {}
        if str(first.get("Title", "")).strip().casefold() != "introduction":
            errors.append(name + ": the first video scene must be Introduction.")
        if require_opening:

            def spoken_words(text):
                return " ".join(re.sub(r"[^\w\s]", " ", str(text)).casefold().split())

            opening = spoken_words(video_opening(p))
            speech = spoken_words(first.get("Speech", ""))
            if speech != opening and not speech.startswith(opening + " "):
                errors.append(
                    name
                    + ': start the introduction with "'
                    + video_opening(p)
                    + '" Then explain the concept and why it matters before introducing the story example.'
                )
        if str(last.get("Title", "")).strip().casefold() != "activity summary":
            errors.append(name + ": the last video scene must be Activity Summary.")
        if covered != set(range(1, len(p.get("Scenes", [])) + 1)):
            errors.append(
                name + ": the three teaching sections must cover all story scenes in order."
            )
        order = [
            n
            for s in scenes[1:4]
            if isinstance(s, dict) and isinstance(s.get("StoryScenes"), list)
            for n in s["StoryScenes"]
            if type(n) is int
        ]
        if order != sorted(order):
            errors.append(name + ": keep teaching sections in story-event order.")
        if words > 450:
            errors.append(
                name
                + ": shorten the presenter speech; aim for about 150–210 words for Lower Level or 200–280 for Level 1."
            )
    return errors


def video_issues(p):
    errors = video_errors(p, required=True)
    for key in selected_levels(p):
        script = p.get("VideoScripts", {}).get(key)
        if isinstance(script, dict) and script.get("SourceFingerprint") != story_signature(p, key):
            errors.append(
                LEVELS[key]
                + ": the story changed; update or confirm the presenter script in Video."
            )
    return errors


def without_video(p):
    result = copy.deepcopy(p)
    result.pop("VideoScripts", None)
    for k in ("Reviewed", "ReviewedFingerprint"):
        result.pop(k, None)
    for s in result.get("Scenes", []):
        for k in ("ImageFile", "ImageFingerprint", "ImageApproved"):
            s.pop(k, None)
    return result


def narration_text(script):
    return "\n\n".join(s["Speech"].strip() for s in script["Scenes"])
