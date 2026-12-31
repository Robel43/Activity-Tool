"""Portable HTML, Word and template-based PDF exports. No Windows dependency."""

import copy
import html
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from PIL import Image as RasterImage
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas
from reportlab.platypus import Image as FlowImage
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from companion.video_format import story_signature
from core import BASE, LOCK, UserError, audio_map, clips, project_dir, read_json, settings, snapshot
from game_rules import (
    distraction_text,
    exercise_data,
    guide_for,
    layout_for,
    stage_instruction,
    story_feedback,
)
from image_assets import image_path, optimize_export
from tools.export_names import export_title, worksheet_filename


def question_images(p):
    stop = set(
        "the and for with what when how can should could would does did that this their there they them have has had his her him she you your our are was were will into from before after say says person people please which about then each some help asking asked ask very need needs story".split()
    )

    def tokens(text):
        words = re.findall("[a-z]{3,}", text.lower())
        result = set()
        for w in words:
            if w.endswith("ing") and len(w) > 6:
                w = w[:-3]
            elif w.endswith("es") and len(w) > 5:
                w = w[:-2]
            elif w.endswith("s") and len(w) > 4:
                w = w[:-1]
            if w not in stop:
                result.add(w)
        return result

    scenes = [tokens(s["Title"] + " " + s["LowerText"] + " " + s["Text"]) for s in p["Scenes"]]
    result = []
    for j, q in enumerate(p["Questions"]):
        a = tokens(q["Prompt"])
        b = tokens(" ".join((x["Text"] for x in q["Items"] if x["Correct"])))
        scores = [len(a & s) * 3 + len(b & s) for s in scenes]
        result.append(
            max(range(len(scenes)), key=lambda i: scores[i])
            if max(scores) > 0
            else min(j, len(scenes) - 1)
        )
    return result


def player(p, mode, root=None, lower=None, image_files=None):
    import audio_profiles

    data = copy.deepcopy(p)
    data["Notes"] = ""
    data["CharacterDescription"] = ""
    data["RiseQuestions"] = []
    lower = p["Levels"] != "Level 1" if lower is None else lower
    if mode != "story" and any(stage.get("Type") == "branch" for stage in p["Stages"]):
        import base64

        sheet = (BASE / "web/assets/scenario-characters.b64").read_text().strip()
        data["CharacterSheet"] = "data:image/jpeg;base64," + sheet
    data["ExerciseLevel"] = "Lower Level" if lower else "Level 1"
    data["SceneImages"] = image_files or [
        image_path(root, n).name if root else f"scene_{n}.png"
        for n in range(1, len(p["Scenes"]) + 1)
    ]
    if mode != "story":
        data["FeedbackSounds"] = {
            key: "data:audio/mpeg;base64,"
            + (BASE / "templates/audio" / (key + ".b64")).read_text(encoding="ascii").strip()
            for key in ("correct", "wrong")
        }
        data["Stages"] = exercise_data(p, lower)
    for q in data["Questions"]:
        q["CorrectFeedback"] = story_feedback(q, True)
        q["RetryFeedback"] = story_feedback(q, False)
    data["DistractionTexts"] = [distraction_text(s) for s in p["Stages"]]
    data["StageInstructions"] = [stage_instruction(s) for s in p["Stages"]]
    data["StageGuides"] = [guide_for(s, i) for i, s in enumerate(p["Stages"])]
    data["StageLayouts"] = [layout_for(s, i) for i, s in enumerate(p["Stages"])]
    data["QuestionAudio"] = []
    for i, q in enumerate(p["Questions"], 1):
        record = (
            audio_profiles.directory(Path(root)) / ".progress" / f"question_{i:02}_full.wav.json"
            if root
            else None
        )
        data["QuestionAudio"].append(
            {"file": f"question_{i:02}_full.wav", "cues": read_json(record)["Cues"]}
            if record and record.exists()
            else None
        )
    for s in data["Scenes"]:
        for k in ("ImageFingerprint", "ImagePrompt"):
            s[k] = ""
    text = (
        BASE / "templates" / ("StoryPlayer.html" if mode == "story" else "ExercisePlayer.html")
    ).read_text(encoding="utf-8-sig")
    if mode != "story":
        text = text.replace(
            "__GAME_SCRIPT__",
            (BASE / "templates/ExerciseFeedback.js").read_text(encoding="utf-8")
            + "\n"
            + (BASE / "templates/ExerciseExtras.js").read_text(encoding="utf-8")
            + "\n"
            + (BASE / "templates/ExerciseWorlds.js").read_text(encoding="utf-8")
            + "\n"
            + (BASE / "templates/ExercisePlayer.js").read_text(encoding="utf-8"),
        ).replace(
            "__GAME_STYLE__",
            (BASE / "templates/ExercisePlayer.css").read_text(encoding="utf-8")
            + "\n"
            + (BASE / "templates/ExerciseExtras.css").read_text(encoding="utf-8")
            + "\n"
            + (BASE / "templates/ExerciseWorlds.css").read_text(encoding="utf-8"),
        )
    text = (
        text.replace("__ACTIVITY_TITLE__", html.escape(p["Title"], quote=True))
        .replace("__ACTIVITY_GOAL__", html.escape(p["Goal"], quote=True))
        .replace("__QUESTION_IMAGES__", json.dumps(question_images(p)))
    )
    encoded = (
        json.dumps(data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return text.replace("__PROJECT__", encoded)


def video(p, lower):
    key = "LowerLevel" if lower else "Level1"
    script = p.get("VideoScripts", {}).get(key)
    lines = [
        p["Title"],
        "Lower Level presenter video script" if lower else "Level 1 presenter video script",
    ]
    if not script or script.get("SourceFingerprint") != story_signature(p, key):
        return "\n".join(
            lines
            + [
                "VIDEO SCRIPT NEEDS PREPARING OR UPDATING. Open Video in Studio, prepare a presenter-led script from the current story, then export again."
            ]
        )
    lines += [
        "Presenter: " + script["Presenter"],
        "On-screen visuals: " + script["OnScreenVisuals"],
        "Paste only Presenter Speech into HeyGen narration. Visual directions and scene labels are not spoken.",
    ]
    for i, s in enumerate(script["Scenes"], 1):
        lines.extend(
            [
                "",
                f"Scene {i}: {s['Title']}",
                "Presenter Speech:",
                s["Speech"],
                "Video Visual Direction:",
                s["VisualDirection"],
                "Related story scenes: " + ", ".join(map(str, s["StoryScenes"])),
            ]
        )
    return "\n".join(lines)


def rise_text(p):
    lines = []
    for i, s in enumerate(p["RiseQuestions"], 1):
        lines += [f"Question {i} — {s['Title']} ({s['Type']})", s["Instruction"]]
        if s["Targets"]:
            lines.append("Destinations: " + " | ".join(s["Targets"]))
        for item in s["Items"]:
            lines.append(
                "- " + item["Text"] + (" [Correct]" if item["Correct"] else " [Incorrect]")
                if s["Type"] == "scenario"
                else "- " + item["Text"] + " → " + item["Target"]
            )
        lines += [
            "Correct feedback: " + s["CorrectFeedback"],
            "Retry feedback: " + s["RetryFeedback"],
            "",
        ]
    return "\n".join(lines)


def answers(p):
    lines = [p["Title"] + " — educator answer sheet"]
    for i, q in enumerate(p["Questions"], 1):
        lines += [
            "",
            f"Question {i}: {q['Prompt']}",
            "Answer: " + next((x["Text"] for x in q["Items"] if x["Correct"])),
        ]
    lines += ["", "Level 1", rise_text(p)]
    for i, s in enumerate(p["Stages"], 1):
        lines += ["", f"Stage {i}: {s['Title']} ({s['Type']})"]
        for x in sorted(s["Items"], key=lambda x: x.get("Order", 0)):
            suffix = (
                (" [Correct]" if x["Correct"] else "")
                if s["Type"] == "choice"
                else (
                    " [" + str(x["Order"]) + "]"
                    if s["Type"] in ("build", "sequence", "route")
                    else " → " + x["Target"]
                )
            )
            lines.append(x["Text"] + suffix)
    return "\n".join(lines)


def word(p, root, path, lower):
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Inches(0.65)
    for name in ("Normal", "Title", "Subtitle", "Heading 1", "Heading 2", "Caption"):
        style = doc.styles[name]
        style.font.name = "Arial"
        style.font.color.rgb = RGBColor(0, 0, 0)
    doc.styles["Normal"].font.size = Pt(11)
    doc.styles["Normal"].paragraph_format.space_after = Pt(8)
    doc.add_heading(p["Title"], 0)
    doc.add_paragraph(
        ("Lower Level" if lower else "Level 1") + " Activity · " + p["Category"], "Subtitle"
    )
    doc.add_paragraph("Learning goal: " + p["Goal"])
    doc.add_heading("Part 1 Social story and visual prompts", 1)
    doc.add_paragraph("Main character: " + p["Character"] + ". " + p["CharacterDescription"])
    for i, s in enumerate(p["Scenes"], 1):
        doc.add_heading(f"Scene {i} {s['Title']}", 2)
        doc.add_paragraph(s["LowerText"] if lower else s["Text"])
        image = image_path(root, i)
        if image.exists():
            doc.add_picture(str(image), width=Inches(4.6))
        doc.add_paragraph("Visual prompt: " + s["ImagePrompt"], "Caption")
    doc.add_page_break()
    doc.add_heading(
        "Part 2 Worksheet questions" if lower else "Part 2 Connected Rise 360 questions", 1
    )
    if lower:
        for i, q in enumerate(p["Questions"], 1):
            doc.add_heading(f"Question {i}", 2)
            doc.add_paragraph(q["Prompt"])
            for j, x in enumerate(q["Items"]):
                doc.add_paragraph(chr(65 + j) + ". " + x["Text"])
            doc.add_paragraph(
                "Correct answer: " + next((x["Text"] for x in q["Items"] if x["Correct"]))
            )
            doc.add_paragraph("Correct feedback: " + q["CorrectFeedback"])
            doc.add_paragraph("Retry feedback: " + q["RetryFeedback"])
    else:
        for line in rise_text(p).splitlines():
            doc.add_paragraph(line)
    doc.add_page_break()
    doc.add_heading("Part 3 Presenter video script for HeyGen", 1)
    key = "LowerLevel" if lower else "Level1"
    script = p.get("VideoScripts", {}).get(key)
    if not script or script.get("SourceFingerprint") != story_signature(p, key):
        doc.add_paragraph(
            "Video script needs preparing or updating. Open Video in Studio and prepare a presenter-led script from the current story."
        )
    else:
        doc.add_paragraph("Presenter: " + script["Presenter"])
        doc.add_paragraph("On-screen visuals: " + script["OnScreenVisuals"])
        doc.add_paragraph(
            "Paste only Presenter Speech into HeyGen narration. Visual directions and scene labels are not spoken."
        )
        for i, s in enumerate(script["Scenes"], 1):
            doc.add_heading(f"Scene {i} {s['Title']}", 2)
            doc.add_paragraph("Presenter Speech")
            doc.add_paragraph(s["Speech"])
            doc.add_paragraph("Video Visual Direction: " + s["VisualDirection"], "Caption")
            doc.add_paragraph(
                "Related story scenes: " + ", ".join(map(str, s["StoryScenes"])), "Caption"
            )
    doc.save(path)


class Sheet:
    W, H = (713, 1102)

    def __init__(self, path):
        self.c = canvas.Canvas(str(path), pagesize=(self.W, self.H))
        self.c.setTitle("Activity worksheet")
        self.photos = {}

    def round(self, x, y, w, h, fill, edge, radius=15, line=2):
        c = self.c
        c.setFillColor(HexColor(fill))
        c.setStrokeColor(HexColor(edge))
        c.setLineWidth(line)
        c.roundRect(x, self.H - y - h, w, h, radius, stroke=1, fill=1)

    def text(self, text, x, y, w, h, size=20, minimum=14.5, color="#161D2C", center=True):
        font = "Times-Bold"
        chosen = size
        while chosen >= minimum:
            lines = simpleSplit(str(text), font, chosen, w)
            if len(lines) * chosen * 1.13 <= h:
                break
            chosen -= 0.5
        if chosen < minimum:
            raise UserError(
                "This text is too long for your worksheet template. Shorten it: " + str(text)
            )
        c = self.c
        c.setFont(font, chosen)
        c.setFillColor(HexColor(color))
        top = y + (h - len(lines) * chosen * 1.13) / 2 + chosen * 0.86
        for i, line in enumerate(lines):
            if center:
                c.drawCentredString(x + w / 2, self.H - top - i * chosen * 1.13, line)
            else:
                c.drawString(x, self.H - top - i * chosen * 1.13, line)

    def image(self, path, x, y, w, h):
        c = self.c
        c.setFillColor(HexColor("#F7FAFC"))
        c.rect(x, self.H - y - h, w, h, fill=1, stroke=0)
        if path.is_file():
            key = str(path)
            if key not in self.photos:
                with RasterImage.open(path) as original:
                    if original.format == "JPEG" and max(original.size) <= 1280:
                        self.photos[key] = ImageReader(str(path))
                    else:
                        im = original.convert("RGB")
                        im.thumbnail((1200, 900))
                        buffer = io.BytesIO()
                        im.save(buffer, format="JPEG", quality=90)
                        buffer.seek(0)
                        self.photos[key] = ImageReader(buffer)
            c.drawImage(
                self.photos[key], x, self.H - y - h, w, h, preserveAspectRatio=True, anchor="c"
            )

    def circle(self, x, y, r, color):
        self.c.setFillColor(HexColor(color))
        self.c.circle(x, self.H - y, r, fill=1, stroke=0)

    def start(self):
        self.round(4, 4, 705, 1093, "#FFFFFF", "#43C6E6", 12, 4)
        self.text("Name:", 26, 19, 80, 30, 23, 23, center=False)
        self.text("Date:", 457, 19, 75, 30, 23, 23, center=False)
        self.c.setStrokeColor(HexColor("#44C8E7"))
        self.c.setLineWidth(1.4)
        self.c.line(92, self.H - 45, 414, self.H - 45)
        self.c.line(516, self.H - 45, 684, self.H - 45)


def worksheet(p, root, path, lower):
    if not lower:
        return level1_worksheet(p, root, path)
    page = Sheet(path)
    page.start()
    page.round(18, 58, 677, 120, "#0C73C7", "#0C73C7", 24, 1)
    page.text(p["Title"], 34, 77, 645, 62, 28, 21, "#FFFFFF")
    page.text(p["Character"] + "'s Story", 34, 136, 645, 30, 23, 18, "#FFFFFF")
    page.round(20, 188, 673, 48, "#FFF4AD", "#F4C548")
    page.text(
        "Read the story. Notice how " + p["Character"] + " practises the skill.",
        32,
        195,
        649,
        32,
        20,
        16,
    )
    tints = ["#E9FFF5", "#ECF9FF", "#FFF8E8", "#F4EFFF", "#FFF0F9", "#E9FAFC"]
    edges = ["#08BC8B", "#00A6E8", "#F4A000", "#8A58FF", "#F13B9A", "#13ACC0"]
    for i, s in enumerate(p["Scenes"]):
        row = 0 if i < 3 else 1
        col = i if i < 3 else i - 3
        count = 3 if not row else len(p["Scenes"]) - 3
        width = (673 - (count - 1) * 10) / count
        x = 20 + col * (width + 10)
        y = 249 if not row else 641
        h = 378 if not row else 389
        imageh = 224 if count == 2 else 210
        page.round(x, y, width, h, tints[i], edges[i])
        page.image(image_path(root, i + 1), x + 8, y + 12, width - 16, imageh)
        page.circle(x + 31, y + 41, 26, edges[i])
        page.text(str(i + 1), x + 9, y + 17, 44, 48, 29, 29, "#FFFFFF")
        page.text(s["LowerText"], x + 10, y + imageh + 25, width - 20, h - imageh - 39)
    page.c.showPage()
    index = 0
    scenes = question_images(p)
    while index < len(p["Questions"]):
        page.start()
        page.round(18, 60, 677, 106, "#FFF166", "#F4C548", 23)
        page.text("What Do I Do?", 30, 75, 653, 54, 40, 34)
        page.text("Look at the picture. Choose the correct answer.", 30, 128, 653, 30, 21, 17)
        y = 176
        k = 0
        while index < len(p["Questions"]):
            q = p["Questions"][index]
            h = 260 if len(q["Items"]) > 2 else 150
            if y + h > 978:
                break
            fill = ["#F3E9FF", "#E8F8FF", "#FFF5E5", "#E8FFF1", "#FFF0F7"][k % 5]
            edge = ["#9B5BF4", "#21BCE8", "#FF9100", "#10BF71", "#EF5BA0"][k % 5]
            page.round(18, y, 677, h, fill, edge, 17)
            page.text(q["Prompt"], 30, y + 7, 653, 38, 20, 16)
            top = y + 50
            inside = h - 62
            page.round(30, top, 184, inside, "#FFFFFF", edge, 12, 1)
            page.image(image_path(root, scenes[index] + 1), 35, top + 5, 174, inside - 10)
            rows = (len(q["Items"]) + 1) // 2
            opt_h = (inside - (rows - 1) * 7) / rows
            for j, item in enumerate(q["Items"]):
                ox = 228 + j % 2 * 234
                oy = top + j // 2 * (opt_h + 7)
                colour = "#00A6E8" if j % 2 == 0 else "#8C5AFF"
                page.round(ox, oy, 220, opt_h, "#FFFFFF", colour, 12)
                page.circle(ox + 28, oy + 28, 20, colour)
                page.text(chr(65 + j), ox + 9, oy + 9, 38, 38, 23, 21, "#FFFFFF")
                page.c.setStrokeColor(black)
                page.c.setLineWidth(1.8)
                page.c.rect(ox + 184, page.H - oy - 45, 21, 21, fill=0, stroke=1)
                page.text(item["Text"], ox + 8, oy + 46, 204, opt_h - 51, 20, 12.5)
            index += 1
            k += 1
            y += h + 12
        page.round(18, 990, 677, 88, "#EAF6FF", "#78BDE9")
        page.text("Skill Focus:", 34, 999, 645, 27, 21, 19, "#0070C4", False)
        page.text(p["Goal"], 34, 1029, 645, 40, 19, 14.5, center=False)
        page.c.showPage()
    page.c.save()


def level1_worksheet(p, root, path):
    styles = getSampleStyleSheet()
    story = [
        Paragraph(html.escape(p["Title"]), styles["Title"]),
        Paragraph("Level 1 Activity worksheet", styles["Heading2"]),
        Paragraph("Name ____________________  Date ___________", styles["Normal"]),
    ]
    for i, s in enumerate(p["Scenes"], 1):
        story += [Paragraph(f"{i}. " + html.escape(s["Title"]), styles["Heading2"])]
        file = image_path(root, i)
        if file.exists():
            story.append(FlowImage(str(file), width=360, height=240, kind="proportional"))
        story += [Paragraph(html.escape(s["Text"]), styles["Normal"]), Spacer(1, 16)]
    story.append(PageBreak())
    for s in p["RiseQuestions"]:
        story += [
            Paragraph(html.escape(s["Title"]), styles["Heading2"]),
            Paragraph(html.escape(s["Instruction"]), styles["Normal"]),
        ]
        if s["Targets"]:
            story.append(
                Paragraph("Groups: " + html.escape(" / ".join(s["Targets"])), styles["Normal"])
            )
        if s["Type"] == "matching":
            for j, x in enumerate(sorted(s["Items"], key=lambda x: x["Target"])):
                story.append(
                    Paragraph(chr(65 + j) + ". " + html.escape(x["Target"]), styles["Normal"])
                )
        for x in s["Items"]:
            story.append(
                Paragraph(
                    ("□ " if s["Type"] == "scenario" else "")
                    + html.escape(x["Text"])
                    + (" _______________" if s["Type"] != "scenario" else ""),
                    styles["Normal"],
                )
            )
        story.append(Spacer(1, 18))
    SimpleDocTemplate(
        str(path), pagesize=(612, 792), rightMargin=45, leftMargin=45, topMargin=40, bottomMargin=40
    ).build(story)


def export_name(root, title):
    folder = root / "exports"
    folder.mkdir(exist_ok=True)
    base = export_title(title)
    name = base
    number = 2
    while (folder / name).exists() or (folder / (name + ".zip")).exists():
        name = f"{base} ({number})"
        number += 1
    return name


def capture_export(pid, draft, _reserved_token=None, *, expected_source=None):
    import audio_profiles
    import batch_updates
    import core

    if _reserved_token is not None and (
        not isinstance(_reserved_token, str)
        or Path(_reserved_token).name != _reserved_token
        or any((c in _reserved_token for c in ("/", "\\")))
        or (_reserved_token in (".", ".."))
    ):
        raise UserError("Choose a safe export name.")
    with LOCK:
        if expected_source is not None and core.project_token(pid) != expected_source:
            raise UserError(
                "This activity changed while preparing the export. Try again using the latest saved version."
            )
        snap = snapshot(pid)
        p = snap["project"]
        root = project_dir(pid)
        batch_updates.export_guard(pid, snap)
        if snap["issues"] and (not draft):
            raise UserError(
                "\n".join(snap["issues"]) + "\nYou can export a draft to review unfinished work."
            )
        token = _reserved_token or export_name(root, p["Title"])
        folder = root / "exports" / token
        folder.mkdir(parents=True, exist_ok=bool(_reserved_token))
        try:
            (folder / "activity.json").write_text(
                json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (folder / "audio-text-map.txt").write_text(audio_map(p), encoding="utf-8")
            ready = {
                c["Name"] for c in snap["clips"] if c["Status"] in ("Ready", "Original recording")
            }
            (folder / "audio/.progress").mkdir(parents=True, exist_ok=True)
            for name in ready:
                shutil.copy2(audio_profiles.directory(root) / name, folder / "audio" / name)
                shutil.copy2(
                    audio_profiles.directory(root) / ".progress" / (name + ".json"),
                    folder / "audio/.progress" / (name + ".json"),
                )
            if p.get("Kind") != "audio":
                (folder / "images").mkdir(exist_ok=True)
                for i, img in enumerate(snap["images"], 1):
                    if img["current"]:
                        shutil.copy2(
                            root / "images" / f"scene_{i}.png", folder / "images" / f"scene_{i}.png"
                        )
            return (snap, p, root, token, folder, ready)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise


def make_export(pid, draft=False, _reserved_token=None, *, expected_source=None):
    snap, p, root, token, folder, ready = capture_export(
        pid, draft, _reserved_token, expected_source=expected_source
    )
    image_report = None
    try:
        if p.get("Kind") != "audio":
            image_report = optimize_export(folder, p)
            (folder / "activity.json").write_text(
                json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            modes = (
                [("Interactive exercise", "exercise", p["Levels"] != "Level 1")]
                + ([("Lower Level", "story", True)] if p["Levels"] != "Level 1" else [])
                + (
                    [("Level 1/Interactive exercise", "exercise", False)]
                    if p["Levels"] == "Both"
                    else []
                )
            )
            for component, mode, lower in modes:
                dest = folder / component
                (dest / "assets/images").mkdir(parents=True, exist_ok=True)
                (dest / "assets/audio").mkdir(exist_ok=True)
                for image in (folder / "images").iterdir():
                    if image.suffix in (".jpg", ".png"):
                        shutil.copy2(image, dest / "assets/images" / image.name)
                for name in ready:
                    story_audio = name.startswith(("lower_", "question_", "concept_"))
                    if (
                        name.startswith("activity_")
                        or (mode == "story" and story_audio)
                        or (
                            mode == "exercise"
                            and (
                                name.startswith(("stage_", "exercise_"))
                                or (lower and name.startswith("lower_"))
                            )
                        )
                    ):
                        shutil.copy2(folder / "audio" / name, dest / "assets/audio" / name)
                (dest / "index.html").write_text(
                    player(p, mode, folder, lower=lower), encoding="utf-8"
                )
            for lower in (True, False):
                if (
                    lower
                    and p["Levels"] == "Level 1"
                    or (not lower and p["Levels"] == "Lower Level")
                ):
                    continue
                dest = folder / ("Lower Level" if lower else "Level 1")
                dest.mkdir(exist_ok=True)
                word(p, folder, dest / "Activity.docx", lower)
                worksheet(p, folder, dest / worksheet_filename(p["Title"]), lower)
                (dest / "HeyGen script.txt").write_text(video(p, lower), encoding="utf-8")
                if not lower:
                    rise = dest / "Rise 360 content"
                    rise.mkdir()
                    lines = [p["Title"], p["Goal"], "", "PROCESS ACTIVITY"]
                    for i, s in enumerate(p["Scenes"], 1):
                        lines += [
                            "",
                            f"Step {i}: {s['Title']}",
                            s["Text"],
                            "Image: " + image_path(folder, i).name,
                            "Alternative text: " + s["Alt"],
                        ]
                        if image_path(folder, i).exists():
                            shutil.copy2(image_path(folder, i), rise / image_path(folder, i).name)
                    (rise / "Content and answers.txt").write_text(
                        "\n".join(lines) + "\n\nCONNECTED INTERACTIONS\n" + rise_text(p),
                        encoding="utf-8",
                    )
            import heygen_video

            heygen_video.export_videos(pid, folder)
            (folder / "Answer sheet.txt").write_text(answers(p), encoding="utf-8")
        (folder / "CHECKS.txt").write_text(
            (
                "DRAFT — review unfinished assets.\n"
                if draft
                else "READY — automated checks passed and educator approval recorded.\n"
            )
            + "\n".join(snap["issues"])
            + "\n\nADVISORY AUDIO CHECKS\n"
            + (
                "\n".join(
                    (
                        c["Name"] + ": Listen to this clip"
                        for c in snap["clips"]
                        if snap.get("audioQA", {}).get(c["Name"], {}).get("status")
                        == "Listen to this clip"
                    )
                )
                or "No current flags. Unchecked audio still needs listening review."
            )
            + "\n\nExtract this ZIP before opening HTML files. Keep each index.html beside its assets folder.\nReview teaching suitability, image consistency and audio before learner use.\n",
            encoding="utf-8",
        )
        shutil.make_archive(str(folder), "zip", folder)
        encoded = quote(token, safe="")
        return {
            "token": token,
            "url": f"/files/{pid}/exports/{encoded}.zip",
            "folder": f"/files/{pid}/exports/{encoded}/",
            "draft": draft,
            "imageCompression": image_report,
            "files": (
                ["audio-text-map.txt"]
                if p.get("Kind") == "audio"
                else ["Interactive exercise/index.html"]
                + (["Level 1/Interactive exercise/index.html"] if p["Levels"] == "Both" else [])
                + (
                    [
                        "Lower Level/" + worksheet_filename(p["Title"]),
                        "Lower Level/index.html",
                        "Lower Level/Activity.docx",
                        "Lower Level/HeyGen script.txt",
                    ]
                    if p["Levels"] != "Level 1"
                    else []
                )
                + (
                    [
                        "Level 1/Activity.docx",
                        "Level 1/" + worksheet_filename(p["Title"]),
                        "Level 1/HeyGen script.txt",
                        "Level 1/Rise 360 content/Content and answers.txt",
                    ]
                    if p["Levels"] != "Lower Level"
                    else []
                )
            ),
        }
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def audio_zip(pid):
    import audio_profiles

    snap = snapshot(pid)
    root = project_dir(pid)
    ready = [c for c in snap["clips"] if c["Status"] in ("Ready", "Original recording")]
    if not ready:
        raise UserError("Generate or import at least one recording first.")
    with LOCK:
        token = export_name(root, snap["project"]["Title"] + " - Audio")
        file = root / "exports" / (token + ".zip")
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("audio-text-map.txt", audio_map(snap["project"]))
            for c in ready:
                z.write(audio_profiles.directory(root) / c["Name"], "audio/" + c["Name"])
    return {"url": f"/files/{pid}/exports/{quote(token, safe='')}.zip", "count": len(ready)}
