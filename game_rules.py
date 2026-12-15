"""Shared learner instructions: the visible guide and WAV script stay identical."""

LAYOUTS = {
    "branch": ["portrait"],
    "browser": ["bookmarks"],
    "allocate": ["pots"],
    "choice": ["decision"],
    "sort": ["baskets", "shelves", "delivery"],
    "build": ["speech", "message"],
    "sequence": ["path", "timeline", "notebook"],
    "match": ["connect", "toolkit"],
    "memory": ["workbench"],
    "practice": ["workbench", "conversation"],
    "chat": ["messenger", "inbox"],
    "scan": ["radar", "inspection"],
    "focus": ["desk"],
    "device": ["settings"],
    "pack": ["packing"],
    "schedule": ["planner"],
    "route": ["route"],
    "adjust": ["dial"],
    "budget": ["wallet"],
}
GUIDES = {
    "portrait": "Choose an action. Listen to it and the feedback. Get it right to continue.",
    "bookmarks": "Save the page with the star. Open Bookmarks to find it again.",
    "pots": "Tap money, then a pot. Tap placed money to return it. Check your plan.",
    "settings": "Use the switches and slider. Set each control as shown. Check your phone.",
    "packing": "Tap plus to add an item. Tap minus to remove one. Check your bag.",
    "planner": "Drag a task to a time. Or tap it, then Place selected card. Tap a placed task to return it. Check your plan.",
    "inbox": "Drag a reply to its message. Or tap it, then Send selected reply. Tap a sent reply to return it. Check your work.",
    "notebook": "Drag a card to a space. Or tap it to fill the next space. Tap a placed card to return it. Check your work.",
    "messenger": "Drag a reply to its message. Or tap a reply, then Send selected reply. Tap a sent reply to return it. Check your work.",
    "radar": "Tap Start scan. Tap each number. Read or listen. Pause if needed. Check your work.",
    "inspection": "Tap each object. Read or listen. Check your work.",
    "desk": "Drag or tap each step into order. Turn on focus mode. Pause alerts if needed. Check your work.",
    "counter": "Drag a card to a group. Or tap it, then Place selected card. Check your work.",
    "guided": "Tap a card, then its match. Or drag between them. Check your work.",
    "workbench": "Drag an action to its match. Or tap it, then Place selected action. Check your work.",
    "conversation": "Drag a reply to its message. Or tap it, then Send selected reply. Check your work.",
    "decision": "Drag a card to the plan. Or tap it, then Place selected card. Tap a placed card to return it. Check your work.",
    "baskets": "Drag a card to a group. Or tap it, then Place selected card. Tap a placed card to return it. Check your work.",
    "shelves": "Drag a card to a shelf. Or tap it, then Place selected card. Tap a placed card to return it. Check your work.",
    "delivery": "Drag a card to a mailbox. Or tap it, then Place selected card. Tap a placed card to return it. Check your work.",
    "speech": "Tap or drag the cards to build a message. Tap a placed card to return it. Check your message.",
    "message": "Tap or drag the cards to build a message. Tap a placed card to return it. Check your message.",
    "path": "Drag a card to a space. Or tap it to fill the next space. Tap a placed card to return it. Check your work.",
    "timeline": "Drag a card to a space. Or tap it to fill the next space. Tap a placed card to return it. Check your work.",
    "connect": "Tap a left card, then its match. Or drag between them. Tap a left card to change a pair. Check your work.",
    "toolkit": "Drag an action to its match. Or tap it, then Place selected action. Tap a placed action to return it. Check your work.",
    "windows": "Match the actions. You can try again.",
    "tiles": "Match the actions. You can try again.",
    "route": "Tap stops in order. Tap a chosen stop to undo it and later stops. Check your route.",
    "dial": "Move the slider or tap plus or minus. Arrow keys work too. Set the level shown. Check your work.",
    "wallet": "Drag or tap money to add it. Tap money in the wallet to return it. Check the amount.",
}


def layout_for(stage, index):
    kind = stage.get("Type")
    legacy = stage.get("Layout")
    if kind == "sort" and legacy == "counter":
        return "baskets"
    if kind == "match" and legacy == "guided":
        return "connect"
    if kind in ("practice", "memory"):
        return "messenger" if kind == "practice" and legacy == "conversation" else "toolkit"
    options = LAYOUTS.get(kind, ["decision"])
    return stage.get("Layout") if stage.get("Layout") in options else options[index % len(options)]


def guide_for(stage, index):
    return GUIDES[layout_for(stage, index)] + (
        " You can skip and return later." if index < 5 else ""
    )


def stage_instruction(stage):
    return (
        "Match each situation with a useful response."
        if stage.get("Type") == "memory"
        else stage["Instruction"]
    )


def instruction_text(stage, index):
    text = stage_instruction(stage).strip()
    guide = guide_for(stage, index)
    return text if guide in text else text + "\n" + guide


def distraction_text(stage):
    return (
        stage.get("DistractionText")
        or "A new notification is waiting. You can return to it after the task."
    )


def story_feedback(question, correct):
    """One spoken prefix, shared by the learner HTML and WAV fingerprint."""
    import re

    text = question["CorrectFeedback" if correct else "RetryFeedback"].strip()
    text = re.sub("^(?:(?:correct|try again)\\b[.!,:;\\s-]*)+", "", text, flags=re.I)
    return ("Correct. " if correct else "Try again. ") + text


def exercise_data(project, lower):
    """Prepare learner-only adaptations without rewriting saved content or WAVs."""
    import copy
    import re

    stages = copy.deepcopy(project["Stages"])
    for number, stage in enumerate(stages, 1):
        if not lower and stage.get("Type") == "branch" and stage.get("UpperItems"):
            stage["Items"] = stage["UpperItems"]
            stage["NodeAudioVariant"] = "upper_"
        stage["StoryReminder"] = []
        if lower and stage.get("Basis") in ("story", "mixed"):
            for ref in stage.get("StoryScenes", []):
                if type(ref) is int and 1 <= ref <= len(project["Scenes"]):
                    scene = project["Scenes"][ref - 1]
                    stage["StoryReminder"].append(
                        {
                            "Title": scene["Title"],
                            "Text": scene["LowerText"],
                            "Audio": [
                                f"lower_story_{ref:02}_{j:02}"
                                for j, _ in enumerate(
                                    re.split("(?<=[.!?])\\s+", scene["LowerText"].strip()), 1
                                )
                            ],
                        }
                    )
        if lower and stage["Type"] in ("sequence", "route", "focus") and (len(stage["Items"]) > 3):
            ordered = sorted(enumerate(stage["Items"]), key=lambda pair: pair[1]["Order"])
            groups = [
                ordered[i * len(ordered) // 3 : (i + 1) * len(ordered) // 3] for i in range(3)
            ]
            stage["Items"] = [
                {
                    "Text": " ".join((x["Text"] for _, x in group)),
                    "Order": i + 1,
                    "Target": "",
                    "Correct": False,
                    "AudioParts": [f"stage_{number:02}_item_{j + 1:02}" for j, _ in group],
                }
                for i, group in enumerate(groups)
            ]
    return stages


INTRO_TEXTS = {
    "mission": "Try the skill in everyday situations. Take your time and collect skill tokens.",
    "passport": "Practise the skill on a short journey. Collect tokens as you go.",
    "studio": "Try, explore and practise. Use what you learn in your day.",
}
