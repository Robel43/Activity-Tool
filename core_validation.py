"""Validation operations; core.py retains the public API."""

import copy
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import wave
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image, ImageOps

import core
from companion.validate_activity import CATEGORIES, content_only, validate
from companion.video_format import (
    bind_scripts,
    clean_script,
    selected_levels,
    story_signature,
    video_issues,
    without_video,
)
from game_rules import distraction_text, instruction_text, story_feedback


def content_hash(p):
    return core.digest(
        json.dumps(
            content_only(p), sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    )


def image_prompt_hash(p, s):
    return core.digest(
        (p.get("CharacterDescription", "") + "\n" + s.get("ImagePrompt", "")).encode()
    )


def clips(p):
    if p.get("Kind") == "audio":
        return p["Clips"]
    result = []

    def add(name, text):
        if text.strip():
            result.append({"Name": name + ".wav", "Text": text})

    from game_rules import INTRO_TEXTS

    if p.get("ExerciseIntro"):
        add("exercise_intro", INTRO_TEXTS[p["ExerciseIntro"]])
    for level in ("LowerLevel", "Level1"):
        if (level == "LowerLevel" and p["Levels"] == "Level 1") or (
            level == "Level1" and p["Levels"] == "Lower Level"
        ):
            continue
        teaching = p.get("ConceptTeaching", {}).get(level, {})
        for field, text in teaching.items():
            if field in ("Meaning", "Why", "How", "Differences"):
                add("concept_" + level + "_" + field, text)
    add("activity_title", p["Title"])
    add("activity_goal", p["Goal"])
    add(
        "exercise_complete",
        "You completed all six stages. Well done practising this skill. You can play again.",
    )
    add(
        "exercise_finished",
        "You reached the end of this Activity. You can revisit skipped stages or play again.",
    )
    for i, scene in enumerate(p["Scenes"], 1):
        for level, field in [("lower", "LowerText"), ("level1", "Text")]:
            if (
                p["Levels"] == "Lower Level"
                and level == "level1"
                or (p["Levels"] == "Level 1" and level == "lower")
            ):
                continue
            add(f"{level}_title_{i:02}", scene["Title"])
            for j, sentence in enumerate(re.split("(?<=[.!?])\\s+", scene[field].strip()), 1):
                add(f"{level}_story_{i:02}_{j:02}", sentence)
    if p["Levels"] != "Level 1":
        for i, q in enumerate(p["Questions"], 1):
            n = f"question_{i:02}"
            add(n, q["Prompt"])
            add(n + "_correct", story_feedback(q, True))
            add(n + "_retry", story_feedback(q, False))
            for j, item in enumerate(q["Items"], 1):
                add(f"{n}_choice_{j:02}", item["Text"])
            parts = [{"Name": n + ".wav", "Text": q["Prompt"]}] + [
                {"Name": f"{n}_choice_{j:02}.wav", "Text": item["Text"]}
                for j, item in enumerate(q["Items"], 1)
            ]
            result.append(
                {
                    "Name": n + "_full.wav",
                    "Text": "\n".join((x["Text"] for x in parts)),
                    "Parts": parts,
                }
            )
    for i, s in enumerate(p["Stages"], 1):
        n = f"stage_{i:02}"
        for suffix, field in [
            ("_title", "Title"),
            ("_instruction", "Instruction"),
            ("_correct", "CorrectFeedback"),
            ("_retry", "RetryFeedback"),
        ]:
            add(n + suffix, instruction_text(s, i - 1) if field == "Instruction" else s[field])
        if s["Type"] == "branch":
            for variant, nodes in (("", s["Items"]), ("upper_", s.get("UpperItems", []))):
                if variant and p["Levels"] == "Lower Level":
                    continue
                for j, node in enumerate(nodes, 1):
                    base = f"{n}_{variant}node_{j:02}"
                    add(
                        base + "_question",
                        node["Situation"]
                        + " "
                        + node["Text"]
                        + " "
                        + " ".join(
                            f"Choice {c}: " + choice["Text"]
                            for c, choice in enumerate(node["Choices"], 1)
                        ),
                    )
                    for c, choice in enumerate(node["Choices"], 1):
                        add(f"{base}_choice_{c:02}", choice["Text"])
                        add(
                            f"{base}_feedback_{c:02}",
                            ("Correct. " if choice["Correct"] else "Try again. ")
                            + choice["Feedback"],
                        )
        if s["Type"] == "browser":
            for j, item in enumerate(s["Items"], 1):
                add(f"{n}_page_{j:02}", item["Target"])
        if s["Type"] == "allocate":
            for j, pot in enumerate(s["Allocations"], 1):
                add(f"{n}_pot_{j:02}", pot["Label"] + ": " + pot["Amount"])
        if s["Type"] == "focus":
            add(n + "_distraction", distraction_text(s))
        for j, item in enumerate(s["Items"], 1):
            add(f"{n}_item_{j:02}", item["Text"])
            if s["Type"] in ("match", "memory", "practice", "chat", "scan"):
                add(f"{n}_pair_{j:02}", item["Target"])
        for j, text in enumerate(s["Targets"], 1):
            add(f"{n}_target_{j:02}", text)
    return result


def audio_map(p):
    return "\n".join((c["Name"] + '\n"' + c["Text"] + '"\n' for c in core.clips(p)))


def parse_map(text):
    lines = text.lstrip("\ufeff").splitlines()
    result = []
    current = None
    parts = []

    def finish():
        if not current:
            return
        words = "\n".join(parts).strip()
        if len(words) > 1 and words[0] == words[-1] and (words[0] in ('"', "“")):
            words = words[1:-1].strip()
        words = words.strip("“”")
        if not words:
            raise core.UserError("Add spoken text after " + current)
        result.append({"Name": current, "Text": words})

    for line in lines:
        match = re.fullmatch(
            "\\s*([A-Za-z0-9][A-Za-z0-9_. -]*\\.wav)\\s*(?:\\|\\s*(.*))?", line, re.I
        )
        if match:
            finish()
            current = match[1]
            parts = [match[2]] if match[2] else []
        elif current:
            parts.append(line)
        elif line.strip() and (not line.lstrip().startswith(("#", "//"))):
            raise core.UserError("Start the map with a WAV filename, followed by its spoken text.")
    finish()
    names = [x["Name"].lower() for x in result]
    if not result or len(result) > 1500:
        raise core.UserError("Import a map containing 1–1500 clips.")
    if len(names) != len(set(names)):
        raise core.UserError(
            "The map contains conflicting or repeated audio filenames. Give each clip a unique name."
        )
    return result


def parse_activity(text, bind_video=True):
    if len(text) > 4000000:
        raise core.UserError("The Activity JSON must be smaller than 4 MB.")
    text = text.strip().lstrip("\ufeff")
    start, end = (text.find("{"), text.rfind("}"))
    try:
        p = json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        raise core.UserError(
            "Paste the complete Activity JSON response, or import its JSON/ZIP file."
        )
    errors = validate(p)
    if errors:
        raise core.UserError("\n".join(errors))
    p.setdefault("Version", 1)
    p.setdefault("Levels", "Both")
    p.setdefault("Notes", "")
    allowed = {
        "Version",
        "Title",
        "Category",
        "Goal",
        "Character",
        "CharacterDescription",
        "Notes",
        "Levels",
        "Scenes",
        "Questions",
        "RiseQuestions",
        "Stages",
        "VideoScripts",
        "ConceptTeaching",
        "ExerciseIntro",
    }
    p = {k: v for k, v in p.items() if k in allowed}
    p["Reviewed"] = False
    p["ReviewedFingerprint"] = None
    for i, s in enumerate(p["Scenes"], 1):
        s["ImageFile"] = f"scene_{i}.png"
        s["ImageApproved"] = False
        s["ImageFingerprint"] = None
    if bind_video:
        bind_scripts(p)
    return p


def valid_wave(data):
    try:
        if data[:4] != b"RIFF" or int.from_bytes(data[4:8], "little") + 8 != len(data):
            return False
        with wave.open(io.BytesIO(data)) as w:
            return (
                w.getnchannels() == 1
                and w.getsampwidth() == 2
                and (w.getnframes() > 0)
                and (w.getcomptype() == "NONE")
            )
    except (wave.Error, EOFError):
        return False
