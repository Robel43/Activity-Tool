"""Advisory English Easy Read heuristics, never a diagnosis or approval gate."""

import re


def syllables(word):
    word = re.sub("[^a-z]", "", word.lower())
    groups = len(re.findall("[aeiouy]+", word))
    return max(1, groups - int(word.endswith("e") and (not word.endswith(("le", "ye")))))


def analyze(project):
    fields = []
    for i, scene in enumerate(project.get("Scenes", []), 1):
        fields.append((f"Story scene {i}", scene.get("LowerText", "")))
    exercise = project.get("Stages", project.get("Exercise", []))
    stages = exercise.get("Stages", []) if isinstance(exercise, dict) else exercise
    for i, stage in enumerate(stages, 1):
        for key in ("Instruction", "Prompt"):
            if stage.get(key):
                fields.append((f"Exercise stage {i} {key.lower()}", stage[key]))
    if isinstance(project.get("Exercise"), list):
        fields = [f for f in fields if not f[0].startswith("Exercise")]
        for i, stage in enumerate(project["Exercise"], 1):
            for key in ("Instruction", "Prompt"):
                if stage.get(key):
                    fields.append((f"Exercise stage {i}", stage[key]))
    findings, words, sentences, syllable_count = ([], 0, 0, 0)
    for label, text in fields:
        for sentence in re.split("(?<=[.!?])\\s+|\\n+", text.strip()):
            tokens = re.findall("[A-Za-z]+(?:'[A-Za-z]+)?", sentence)
            if not tokens:
                continue
            words += len(tokens)
            sentences += 1
            syllable_count += sum((syllables(w) for w in tokens))
            if len(tokens) > 12:
                findings.append(
                    {
                        "area": label,
                        "message": f"{len(tokens)} words in one sentence; consider 12 or fewer.",
                        "text": sentence,
                    }
                )
    for i, scene in enumerate(project.get("Scenes", []), 1):
        if not str(scene.get("Alt", "")).strip():
            findings.append(
                {
                    "area": f"Story scene {i}",
                    "message": "Add meaningful alternative text to the scene image.",
                }
            )
    grade = (
        max(0, 0.39 * words / sentences + 11.8 * syllable_count / words - 15.59)
        if words and sentences
        else None
    )
    return {
        "advisory": True,
        "words": words,
        "sentences": sentences,
        "averageWords": round(words / sentences, 1) if sentences else 0,
        "estimatedGrade": round(grade, 1) if grade is not None else None,
        "findings": findings,
        "note": "English reading-grade estimates and sentence length are rough signals. Review meaning, vocabulary, image descriptions and learner suitability yourself.",
    }
