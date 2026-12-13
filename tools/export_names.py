"""Portable export names shared by the renderer and dependency-light host worker."""

import re


def export_title(title):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(title))
    name = re.sub(r"\s+", " ", name).strip(" .")[:100].rstrip(" .") or "Activity"
    if name.split(".")[0].rstrip(" ").upper() in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *[f"COM{i}" for i in range(1, 10)],
        *[f"LPT{i}" for i in range(1, 10)],
    }:
        name = "Activity " + name
    return name


def worksheet_filename(title):
    return export_title(title) + " (Worksheet).pdf"
