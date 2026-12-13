"""Single-SCO SCORM 1.2 / 2004 (4th edition) packages using frozen exports."""

import html
import json
import shutil
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from urllib.parse import quote

import core
import exporter


def manifest(folder, title, version):
    if version == "1.2":
        namespace = "http://www.imsproject.org/xsd/imscp_rootv1p1p2"
        adl = "http://www.adlnet.org/xsd/adlcp_rootv1p2"
        schema = "1.2"
        scorm_type = "scormtype"
    else:
        namespace = "http://www.imsglobal.org/xsd/imscp_v1p1"
        adl = "http://www.adlnet.org/xsd/adlcp_v1p3"
        schema = "2004 4th Edition"
        scorm_type = "scormType"
    ET.register_namespace("", namespace)
    ET.register_namespace("adlcp", adl)
    root = ET.Element(
        f"{{{namespace}}}manifest", {"identifier": "ACTIVITY_" + uuid.uuid4().hex, "version": "1"}
    )
    metadata = ET.SubElement(root, "metadata")
    ET.SubElement(metadata, "schema").text = "ADL SCORM"
    ET.SubElement(metadata, "schemaversion").text = schema
    organizations = ET.SubElement(root, "organizations", {"default": "ORG"})
    org = ET.SubElement(organizations, "organization", {"identifier": "ORG"})
    ET.SubElement(org, "title").text = title
    item = ET.SubElement(org, "item", {"identifier": "ITEM", "identifierref": "SCO"})
    ET.SubElement(item, "title").text = title
    resources = ET.SubElement(root, "resources")
    resource = ET.SubElement(
        resources,
        "resource",
        {
            "identifier": "SCO",
            "type": "webcontent",
            f"{{{adl}}}{scorm_type}": "sco",
            "href": "index.html",
        },
    )
    for file in sorted(folder.rglob("*")):
        if file.is_file() and file.name != "imsmanifest.xml":
            ET.SubElement(
                resource, "file", {"href": quote(file.relative_to(folder).as_posix(), safe="/")}
            )
    ET.ElementTree(root).write(folder / "imsmanifest.xml", encoding="utf-8", xml_declaration=True)


def make(pid, version, draft=False, level="lower"):
    if version not in ("1.2", "2004") or level not in ("lower", "level1"):
        raise core.UserError("Choose SCORM 1.2 or 2004 and a supported learning level.")
    snap = core.snapshot(pid)
    if snap["project"].get("Kind") == "audio":
        raise core.UserError("SCORM needs a story/exercise activity.")
    levels = snap["project"]["Levels"]
    if level == "lower" and levels == "Level 1" or (level == "level1" and levels == "Lower Level"):
        raise core.UserError("Choose a learning level included in this activity.")
    result = exporter.make_export(pid, draft, expected_source=snap["syncToken"])
    root = core.project_dir(pid)
    source = root / "exports" / result["token"]
    title = snap["project"]["Title"]
    token = result["token"] + f" SCORM {version} {level}"
    folder = root / "exports" / token
    folder.mkdir(exist_ok=False)
    try:
        exercise = source / (
            "Level 1/Interactive exercise"
            if level == "level1" and levels == "Both"
            else "Interactive exercise"
        )
        shutil.copytree(exercise, folder / "exercise")
        if level == "lower":
            shutil.copytree(
                source / "Lower Level",
                folder / "story",
                ignore=shutil.ignore_patterns("*.docx", "*.txt"),
            )
        script = (core.BASE / "templates/ScormRuntime.js").read_text(encoding="utf-8")
        (folder / "scorm.js").write_text(
            script.replace("__SCORM_VERSION__", json.dumps(version)), encoding="utf-8"
        )
        links = '<button data-page="story/index.html">Story</button>' if level == "lower" else ""
        worksheet = next(
            (source / ("Lower Level" if level == "lower" else "Level 1")).glob("*.pdf"), None
        )
        if worksheet:
            shutil.copy2(worksheet, folder / worksheet.name)
            links += (
                '<a href="'
                + quote(worksheet.name)
                + '" target="_blank" rel="noopener">Worksheet (PDF)</a>'
            )
        (folder / "index.html").write_text(
            '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'
            + html.escape(title)
            + "</title><style>body{margin:0;font:18px system-ui;color:#16324a;background:#f4f7fa}header{padding:16px}h1{font-size:24px}nav{display:flex;flex-wrap:wrap;gap:12px}button,a{font:inherit;padding:10px;color:#16324a;background:white;border:2px solid #36587a;border-radius:8px}iframe{width:100%;height:80vh;border:0}:focus-visible{outline:3px solid #164eaa;outline-offset:3px}</style></head><body><header><h1>"
            + html.escape(title)
            + '</h1><nav aria-label="Activity sections">'
            + links
            + '<button data-page="exercise/index.html">Exercise</button></nav><p id="lmsStatus" role="status">Connecting to your LMS…</p></header><iframe id="activityFrame" title="Learning activity"></iframe><script src="scorm.js"></script></body></html>',
            encoding="utf-8",
        )
        manifest(folder, title, version)
        path = folder.with_name(folder.name + ".zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in folder.rglob("*"):
                if file.is_file():
                    archive.write(file, file.relative_to(folder).as_posix())
        return {
            "url": f"/files/{pid}/exports/{quote(path.name)}",
            "version": version,
            "level": level,
            "draft": draft,
        }
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
