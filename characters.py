"""Reserve varied fictional adult identities for new drafts, including pending ones."""

import uuid

PROFILES = [
    ("East Asian", "light skin with warm undertones; straight dark hair"),
    ("European", "fair skin with freckles; wavy auburn hair"),
    ("South Asian", "medium brown skin; straight dark hair"),
    ("Latin American", "tan skin; wavy dark brown hair"),
    ("Middle Eastern", "olive skin; curly dark hair"),
    ("Black Caribbean", "deep brown skin; tightly curled dark hair"),
    ("Southeast Asian", "golden brown skin; straight dark hair"),
    ("mixed heritage", "light brown skin; loose brown curls"),
]
NAMES = "Emi Luca Priya Mateo Farah Andre Linh Rowan Hana Oscar Kavya Elena Omar Imani Bao Robin Kenji Clara Ravi Diego Leila Darius Minh Avery Yuna Felix Anika Isabel Sami Nia Huy Morgan Akira Ingrid Dev Camila Amal Kofi Mai Ellis Rina Hugo Meera Rafael Nadia Zuri Lan Jamie Sora Alice Arun Lucia Tarek Aisha An Casey".split()
MALE_NAMES = "Luca Mateo Andre Oscar Ravi Diego Omar Darius Huy Kenji Felix Sami Akira Hugo Dev Rafael Arun Tarek Kofi Bao Minh Rowan Robin Ellis Jamie Casey".split()
FEMALE_NAMES = "Emi Priya Farah Linh Hana Kavya Elena Clara Imani Anika Isabel Yuna Nia Ingrid Meera Camila Amal Zuri Mai Lucia Nadia Aisha Rina Lan Sora Morgan Avery Casey".split()
SURNAMES = "Rivera Chen Patel Morgan Ali Santos Kim Taylor Singh Costa Tan Reed".split()


def reserve(core, rid):
    """Caller holds core.LOCK. Never reuse a reserved or existing name by default."""
    file = core.DATA / "character-history.json"
    history = core.read_json(file) if file.exists() else []
    if not isinstance(history, list) or any((not isinstance(x, dict) for x in history)):
        raise core.UserError(
            "The character history needs restoring from a backup before preparing a new draft."
        )
    used = {"maya"}

    def remember(name):
        if isinstance(name, str) and name.strip():
            used.update((name.strip().casefold(), name.split()[0].casefold()))

    for record in history:
        remember(record.get("Name"))
    for folder in (core.DATA / "projects").iterdir():
        try:
            remember(core.read_json(folder / "activity.json").get("Character"))
        except (OSError, ValueError):
            continue
    for folder in (core.DATA / "requests").iterdir():
        try:
            remember(core.read_json(folder / "request.json").get("CharacterPlan", {}).get("Name"))
        except (OSError, ValueError):
            continue
    previous_gender = history[-1].get("Gender") if history else None
    gender = (
        "female"
        if previous_gender == "male"
        else (
            "male"
            if previous_gender == "female"
            else (
                "male"
                if sum((x.get("Gender") == "male" for x in history))
                <= sum((x.get("Gender") == "female" for x in history))
                else "female"
            )
        )
    )
    names = MALE_NAMES if gender == "male" else FEMALE_NAMES
    offset = int(rid[:8], 16) % len(names)
    choices = names[offset:] + names[:offset]
    name = next((n for n in choices if n.casefold() not in used), None)
    if name is None:
        for count in range(1, 1000000):
            name = (
                f"{choices[count % len(choices)]} {SURNAMES[count // len(choices) % len(SURNAMES)]}"
            )
            if count > len(choices) * len(SURNAMES):
                name += f" {count // (len(choices) * len(SURNAMES))}"
            if name.casefold() not in used:
                break
        else:
            raise core.UserError("No unused character name could be reserved.")
    counts = {
        background: sum((x.get("Background") == background for x in history))
        for background, _ in PROFILES
    }
    last = history[-1].get("Background") if history else None
    available = [x for x in PROFILES if x[0] != last]
    minimum = min((counts[x[0]] for x in available))
    available = [x for x in available if counts[x[0]] == minimum]
    background, appearance = available[int(rid[-8:], 16) % len(available)]
    age = 25 + int(rid[8:12], 16) % 36
    pronouns = "he/him" if gender == "male" else "she/her"
    person = "man" if gender == "male" else "woman"
    plan = {
        "Name": name,
        "Gender": gender,
        "Pronouns": pronouns,
        "Background": background,
        "Appearance": f"A fictional adult {person} aged {age}, with {appearance}. Use {pronouns} consistently. Vary hairstyle, clothing and setting appropriately. Background is self-described fictional context, not inferred from a name or skin tone.",
    }
    history.append({**plan, "RequestId": rid})
    core.atomic(file, history)
    return plan
