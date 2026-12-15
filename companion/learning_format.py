"""Portable contracts for concept teaching and practical simulation stages."""

NEW_LAYOUTS = {"branch": {"portrait"}, "browser": {"bookmarks"}, "allocate": {"pots"}}
INTROS = ("mission", "passport", "studio")


def teaching_errors(project, required=False):
    if project.get("ExerciseIntro", "mission") not in INTROS:
        return ["ExerciseIntro must be mission, passport or studio."]
    teaching = project.get("ConceptTeaching")
    if teaching is None and not required:
        return []
    if not isinstance(teaching, dict):
        return ["Add ConceptTeaching with LowerLevel and Level1 explanations."]
    errors = []
    for level in ("LowerLevel", "Level1"):
        row = teaching.get(level)
        if not isinstance(row, dict):
            errors.append("ConceptTeaching needs " + level + ".")
            continue
        for key in ("Meaning", "Why", "How", "Differences"):
            value = row.get(key)
            if not isinstance(value, str) or (key in ("Why", "How") and not value.strip()):
                errors.append(level + " concept teaching needs " + key + ".")
            elif len(value.split()) > (35 if level == "LowerLevel" else 60):
                errors.append(level + " " + key + " is too long. Use a brief concrete explanation.")
    if project.get("ExerciseIntro", "mission") not in INTROS:
        errors.append("ExerciseIntro must be mission, passport or studio.")
    return errors


def simulation_errors(stage, lower=True):
    kind = stage.get("Type")
    if kind not in NEW_LAYOUTS:
        return []
    errors = []
    if stage.get("Layout") not in NEW_LAYOUTS[kind]:
        errors.append("Choose the supported practical simulation Layout.")
    items = stage.get("Items", [])
    if (
        not isinstance(items, list)
        or not 2 <= len(items) <= 8
        or any(not isinstance(item, dict) for item in items)
    ):
        return ["Use a small list of two to eight text items."]
    if kind == "branch":
        if stage.get("Actor", "female") not in ("male", "female"):
            errors.append("Scenario Actor must be male or female.")
        for key, nodes, limit in (
            ("Items", items, 3 if lower else 6),
            ("UpperItems", stage.get("UpperItems", []), 6),
        ):
            if key == "UpperItems" and not nodes:
                continue
            if not isinstance(nodes, list) or not 2 <= len(nodes) <= limit:
                errors.append(
                    key
                    + ": use two or three lower-level decisions, or up to six upper-level decisions."
                )
                continue
            for i, node in enumerate(nodes):
                if not isinstance(node, dict):
                    errors.append("Each scenario decision must be an object.")
                    continue
                for field in ("Situation", "Text"):
                    if not isinstance(node.get(field), str) or not node[field].strip():
                        errors.append("Each scenario decision needs a short " + field + ".")
                choices = node.get("Choices")
                if not isinstance(choices, list) or not 2 <= len(choices) <= (
                    2 if key == "Items" and lower else 3
                ):
                    errors.append(
                        "Use two clear scenario actions at lower level; up to three at upper level."
                    )
                    continue
                if sum(isinstance(c, dict) and c.get("Correct") is True for c in choices) != 1:
                    errors.append("Each decision needs exactly one successful action.")
                for choice in choices:
                    if not isinstance(choice, dict):
                        errors.append("Each scenario action must be an object.")
                        continue
                    for field in ("Text", "Feedback"):
                        if not isinstance(choice.get(field), str) or not choice[field].strip():
                            errors.append("Each scenario action needs " + field + ".")
                    if type(choice.get("Correct")) is not bool:
                        errors.append("Scenario Correct must be true or false.")
                    if type(choice.get("Next")) is not int or choice["Next"] != (
                        i + 2 if choice.get("Correct") else i + 1
                    ):
                        errors.append(
                            "A successful action moves to the next decision; a retry stays at this decision."
                        )
                    if len(str(choice.get("Feedback", "")).split()) > (
                        25 if choice.get("Correct") else 15
                    ):
                        errors.append("Use a brief success explanation or a very short retry hint.")
    elif kind == "browser":
        titles = [item.get("Text") for item in items if isinstance(item, dict)]
        if len(titles) != len(set(titles)) or not all(
            isinstance(item.get("Target"), str) and item["Target"].strip() for item in items
        ):
            errors.append("Browser pages need distinct titles and short page content in Target.")
        if (
            not isinstance(stage.get("Targets"), list)
            or not stage["Targets"]
            or any(target not in titles for target in stage["Targets"])
        ):
            errors.append("Browser Targets must name the pages to save and find again.")
    elif kind == "allocate":
        try:
            from decimal import Decimal

            def cents(value):
                number = Decimal(str(value))
                if (
                    not number.is_finite()
                    or number <= 0
                    or number > 10000
                    or number * 100 != int(number * 100)
                ):
                    raise ValueError()
                return int(number * 100)

            pots = stage["Allocations"]
            if not isinstance(pots, list) or not 2 <= len(pots) <= 3:
                raise ValueError()
            labels = [p["Label"] for p in pots]
            if (
                not all(isinstance(label, str) and label.strip() for label in labels)
                or len(labels) != len(set(labels))
                or labels != stage["Targets"]
            ):
                raise ValueError()
            amounts = [cents(p["Amount"]) for p in pots]
            notes = [cents(item["Target"]) for item in items]
            possible = {(0,) * len(pots)}
            for value in notes:
                possible = {
                    tuple(n + value if j == index else n for j, n in enumerate(row))
                    for row in possible
                    for index in range(len(pots))
                    if row[index] + value <= amounts[index]
                }
            if tuple(amounts) not in possible:
                raise ValueError()
            if "SavingsGoal" in stage and cents(stage["SavingsGoal"]) < amounts[-1]:
                raise ValueError()
        except (ValueError, TypeError, KeyError, ArithmeticError):
            errors.append(
                "Use two or three named Allocations with positive Amounts reachable by distributing all money notes exactly. SavingsGoal cannot be below the savings amount."
            )
    return errors


def examples():
    common = {
        "Title": "A useful action",
        "Instruction": "Practise the skill.",
        "Basis": "concept",
        "StoryScenes": [],
        "Theme": "conversation",
        "DesignNote": "Actions have practical consequences.",
        "Targets": [],
        "CorrectFeedback": "You used the skill.",
        "RetryFeedback": "Look at the current task.",
    }
    nodes = []
    for i, (situation, prompt, right, wrong, explanation, hint) in enumerate(
        [
            (
                "My legs feel tired.",
                "What will you do?",
                "Would you like my seat?",
                "Keep looking at your phone.",
                "Offering a seat can help someone rest.",
                "Ask if she would like a seat.",
            ),
            (
                "Yes, please. Thank you.",
                "Make room for her.",
                "Stand up and lift your bag.",
                "Stay in your seat.",
                "You made room for her to sit.",
                "Stand up and lift your bag.",
            ),
            (
                "I can sit down now.",
                "Put your bag somewhere safe.",
                "Put it by your feet, out of the aisle.",
                "Leave it in the middle of the aisle.",
                "Your bag is out of the way.",
                "Keep the aisle clear.",
            ),
        ]
    ):
        choices = [
            {"Text": right, "Correct": True, "Feedback": explanation, "Next": i + 2},
            {"Text": wrong, "Correct": False, "Feedback": hint, "Next": i + 1},
        ]
        if i % 2:
            choices.reverse()
        nodes.append(
            {
                "Text": prompt,
                "Situation": situation,
                "Target": "",
                "Order": i + 1,
                "Correct": False,
                "Choices": choices,
            }
        )
    return [
        {
            **common,
            "Type": "branch",
            "Layout": "portrait",
            "Actor": "female",
            "ActorName": "Nora",
            "Items": nodes,
        },
        {
            **common,
            "Type": "browser",
            "Layout": "bookmarks",
            "Theme": "device",
            "Instruction": "Save the lunch page. Find it again.",
            "Targets": ["An easy lunch"],
            "Items": [
                {
                    "Text": "An easy lunch",
                    "Target": "A cheese and tomato sandwich.",
                    "Order": 0,
                    "Correct": False,
                },
                {
                    "Text": "The weather",
                    "Target": "A clear day is expected.",
                    "Order": 0,
                    "Correct": False,
                },
            ],
        },
        {
            **common,
            "Type": "allocate",
            "Layout": "pots",
            "Theme": "money",
            "Instruction": "Keep lunch money safe. Save the rest.",
            "Targets": ["Lunch money", "Headphone savings"],
            "Allocations": [
                {"Label": "Lunch money", "Amount": "5"},
                {"Label": "Headphone savings", "Amount": "10"},
            ],
            "SavingsGoal": "20",
            "Items": [
                {"Text": "5 US dollars", "Target": "5", "Order": 0, "Correct": False}
                for _ in range(3)
            ],
        },
    ]
