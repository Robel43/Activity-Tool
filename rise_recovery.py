"""Read published Rise teaching data and web objects without executing scripts."""

import base64
import hashlib
import html
import io
import json
import posixpath
import re
import shutil
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

MAX_UPLOAD = 1024**3
MAX_EXPANDED = 3 * 1024**3
MAX_FILES = 20000
MAX_DEPTH = 4
MAX_MEMBER = 128 * 1024**2
MEDIA = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".svg",
    ".wav",
    ".mp3",
    ".ogg",
    ".m4a",
    ".aac",
    ".flac",
    ".pdf",
}
WEB = MEDIA | {".html", ".htm", ".js", ".css", ".json", ".txt", ".woff", ".woff2", ".ttf"}
ARCHIVE_ERRORS = (
    ValueError,
    OSError,
    KeyError,
    TypeError,
    zipfile.BadZipFile,
    RecursionError,
    RuntimeError,
    NotImplementedError,
    zlib.error,
)


class RecoveryError(ValueError):
    pass


class Budget:

    def __init__(self):
        self.files = 0
        self.bytes = 0

    def check(self, archive):
        entries = archive.infolist()
        seen = set()
        self.files += len(entries)
        self.bytes += sum((i.file_size for i in entries))
        if self.files > MAX_FILES or self.bytes > MAX_EXPANDED:
            raise RecoveryError(
                "Expanded ZIPs exceed 3 GB or 20,000 entries. Use a smaller main ZIP."
            )
        for item in entries:
            name = item.filename.replace("\\", "/")
            parts = PurePosixPath(name).parts
            if (
                not parts
                or name.startswith("/")
                or ":" in name
                or (".." in parts)
                or ("\x00" in name)
                or (item.external_attr >> 16 & 61440 == 40960)
            ):
                raise RecoveryError("The ZIP contains an unsafe or linked path.")
            if name.casefold() in seen:
                raise RecoveryError("The ZIP contains duplicate paths.")
            if item.flag_bits & 1:
                raise RecoveryError("Password-protected ZIPs cannot be read automatically.")
            seen.add(name.casefold())


def _read(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_MEMBER:
        raise RecoveryError("An individual course file is larger than 128 MB.")
    return archive.read(info)


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _scrub(value):
    """Keep teaching blocks, omitting publisher/account/credential configuration."""
    if isinstance(value, dict):
        return {
            k: _scrub(v)
            for k, v in value.items()
            if not re.search("api.?key|token|secret|cookie|author|tenant|subscription", k, re.I)
        }
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _decode(raw):
    text = raw.decode("utf-8-sig")
    match = re.search(
        '__jsonp\\(\\s*["\\\'][^"\\\']+["\\\']\\s*,\\s*"([A-Za-z0-9+/=\\r\\n]+)"\\s*\\)', text
    )
    if match:
        return json.loads(base64.b64decode(match[1], validate=False))
    if text.lstrip().startswith("{"):
        return json.loads(text)
    match = re.search("(?:window\\.)?(?:courseData|__COURSE_DATA__|__COURSE__)\\s*=\\s*", text)
    if match:
        return json.JSONDecoder().raw_decode(text[match.end() :].lstrip())[0]
    raise RecoveryError("This Rise data format is not recognized. The original ZIP is preserved.")


def _role(title):
    if re.search("\\bstor(?:y|ies)\\b|\\bread(?:ing)?\\b", title, re.I):
        return "story"
    if re.search("\\bexercises?\\b|\\bpractice\\b|\\bgames?\\b|\\bchallenges?\\b", title, re.I):
        return "exercise"
    return None


def _plain(value):
    return html.unescape(re.sub("<[^>]+>", " ", str(value))).strip()


class Course:

    def __init__(self, archive, prefix, data, dest, budget, depth, origin):
        self.archive = archive
        self.prefix = prefix
        self.data = data
        self.dest = dest
        self.budget = budget
        self.depth = depth
        self.origin = origin
        self.names = {
            n.replace("\\", "/").casefold(): n for n in archive.namelist() if not n.endswith("/")
        }
        self.blocks = {"story": [], "exercise": []}
        self.warnings = []
        self.media = []
        self.media_map = {}

    def resolve(self, value):
        if not isinstance(value, str) or value.startswith(("data:", "http:", "https:", "//")):
            return None
        path = unquote(urlsplit(value).path).replace("\\", "/")
        if path.startswith("/") or ":" in path:
            return None
        for relative in (path, "assets/" + path):
            target = posixpath.normpath(posixpath.join(self.prefix, relative))
            if target.startswith("../") or (
                self.prefix and (not target.startswith(self.prefix + "/"))
            ):
                continue
            name = self.names.get(target.casefold())
            if name:
                return name
        candidates = [
            n
            for n in self.names.values()
            if n.startswith(self.prefix + "/" if self.prefix else "")
            and PurePosixPath(n).name == PurePosixPath(path).name
        ]
        return candidates[0] if len(candidates) == 1 else None

    def write(self, relative, raw):
        path = self.dest / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def embedded(self, role, text, lesson):
        number = len(self.blocks[role]) + 1
        relative = f"{role}/index.html" if number == 1 else f"{role}/additional/{number}/index.html"
        self.write(relative, text.encode("utf-8"))
        self.blocks[role].append({"file": relative, "lesson": lesson, "kind": "embedded HTML"})
        self.inline_images(role, text)
        for match in re.finditer(
            "data:audio/(wav|x-wav|mpeg|mp3|ogg|mp4|aac|flac);base64,([A-Za-z0-9+/=]+)", text, re.I
        ):
            try:
                raw = base64.b64decode(match[2], validate=True)
            except ValueError:
                continue
            if len(raw) > MAX_MEMBER:
                continue
            suffix = {"x-wav": "wav", "mpeg": "mp3", "mp4": "m4a"}.get(
                match[1].lower(), match[1].lower()
            )
            relative = f"{role}/recovered-audio/{hashlib.sha256(raw).hexdigest()[:20]}.{suffix}"
            self.write(relative, raw)
            self.media.append(relative)
        for match in re.finditer(
            "[\"\\']([^\"\\'<>\\n]{1,600}\\.(?:png|jpe?g|webp|gif|svg|wav|mp3|ogg|m4a|aac|flac)(?:\\?[^\"\\'<>]*)?)[\"\\']",
            text,
            re.I,
        ):
            value = match[1]
            name = self.resolve(value)
            if not name:
                continue
            reference = posixpath.normpath(unquote(urlsplit(value).path))
            if reference.startswith(("../", "/")):
                reference = (
                    "recovered-media/"
                    + hashlib.sha256(name.encode()).hexdigest()[:12]
                    + "-"
                    + PurePosixPath(name).name
                )
            relative = role + "/" + reference
            self.write(relative, _read(self.archive, name))
            self.media.append(relative)
            self.media_map[value] = relative

    def inline_images(self, role, text):
        images = []
        for index, match in enumerate(
            re.finditer("data:image/(png|jpe?g|webp|gif);base64,([A-Za-z0-9+/=]+)", text, re.I), 1
        ):
            try:
                raw = base64.b64decode(match[2], validate=True)
            except ValueError:
                continue
            if len(raw) > 20 * 1024**2:
                continue
            suffix = ".jpg" if match[1].lower() in ("jpeg", "jpg") else "." + match[1].lower()
            digest = hashlib.sha256(raw).hexdigest()[:20]
            relative = f"{role}/recovered-images/{digest}{suffix}"
            self.write(relative, raw)
            images.append(relative)
        if images:
            self.media.extend(images)

    def sandbox(self, role, sandbox, lesson):
        src = sandbox.get("src", "")
        if not isinstance(src, str) or src.startswith(("http:", "https:", "//")):
            self.warnings.append(
                f"{lesson}: the embedded activity is externally hosted, not included in this ZIP."
            )
            return
        if (
            ":" in src
            or src.startswith(("/", "\\"))
            or ".." in PurePosixPath(unquote(src).replace("\\", "/")).parts
        ):
            self.warnings.append(
                f"{lesson}: the web object points outside its course folder and was not combined with another course."
            )
            return
        normalized = posixpath.normpath(posixpath.join(self.prefix, "assets", src)).rstrip("/")
        candidates = [n for n in self.names.values() if n.startswith(normalized + "/")]
        if not candidates:
            normalized = posixpath.normpath(posixpath.join(self.prefix, src)).rstrip("/")
            candidates = [n for n in self.names.values() if n.startswith(normalized + "/")]
        number = len(self.blocks[role]) + 1
        base = role if number == 1 else f"{role}/additional/{number}"
        copied = []
        for name in candidates:
            relative = PurePosixPath(name[len(normalized) + 1 :])
            if (
                any((p.startswith(".") for p in relative.parts))
                or relative.suffix.lower() not in WEB
            ):
                continue
            target = base + "/" + relative.as_posix()
            self.write(target, _read(self.archive, name))
            copied.append(target)
        if not any((n.endswith((".html", ".htm")) for n in copied)):
            archive_name = (
                self.resolve(src)
                or self.resolve(src + ".zip")
                or self.resolve(posixpath.join(src, sandbox.get("srcName", "index.zip")))
            )
            if archive_name and archive_name.lower().endswith(".zip"):
                if self.depth >= MAX_DEPTH:
                    raise RecoveryError("ZIP nesting is too deep.")
                with zipfile.ZipFile(io.BytesIO(_read(self.archive, archive_name))) as nested:
                    self.budget.check(nested)
                    for name in nested.namelist():
                        relative = PurePosixPath(name.replace("\\", "/"))
                        if (
                            name.endswith("/")
                            or any((p.startswith(".") for p in relative.parts))
                            or relative.suffix.lower() not in WEB
                        ):
                            continue
                        target = base + "/" + relative.as_posix()
                        self.write(target, _read(nested, name))
                        copied.append(target)
        pages = [n for n in copied if n.endswith((".html", ".htm"))]
        if pages:
            page = min(
                pages,
                key=lambda n: (
                    PurePosixPath(n).name.lower() != "index.html",
                    len(PurePosixPath(n).parts),
                ),
            )
            self.blocks[role].append(
                {"file": page, "lesson": lesson, "kind": "packaged web object"}
            )
            self.media.extend((n for n in copied if Path(n).suffix.lower() in MEDIA))
        else:
            self.warnings.append(
                f"{lesson}: an embedded activity was referenced but its HTML files were not found."
            )

    def native(self, role, lesson):
        """Retain native Rise process/question data as source, not a fabricated game."""
        blocks = [
            b
            for b in lesson.get("items", [])
            if isinstance(b, dict)
            and b.get("type") not in ("divider", "html")
            and (b.get("variant") != "embed")
        ]
        if not blocks:
            return
        safe = _scrub({"title": lesson.get("title", ""), "items": blocks})
        number = len(self.blocks[role]) + 1
        base = role if number == 1 else f"{role}/additional/{number}"
        self.write(
            base + "/rise-content.json", json.dumps(safe, ensure_ascii=False, indent=2).encode()
        )
        sections = []

        def text_values(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key in (
                        "title",
                        "text",
                        "body",
                        "caption",
                        "description",
                        "content",
                        "feedback",
                    ) and isinstance(child, str):
                        text = _plain(child)
                        if text:
                            sections.append(text)
                    else:
                        text_values(child)
            elif isinstance(value, list):
                for child in value:
                    text_values(child)

        text_values(safe)
        page = (
            '<!doctype html><html lang="en"><meta charset="utf-8"><title>'
            + html.escape(lesson.get("title", "Recovered source"))
            + "</title><h1>"
            + html.escape(lesson.get("title", "Recovered source"))
            + "</h1>"
            + "".join(("<p>" + html.escape(s) + "</p>" for s in dict.fromkeys(sections)))
        )
        self.write(base + "/index.html", page.encode())
        self.blocks[role].append(
            {
                "file": base + "/index.html",
                "lesson": lesson.get("title", ""),
                "kind": "native Rise source",
            }
        )
        for node in _walk(safe):
            for key in ("key", "src", "path", "filename", "fileName", "originalUrl", "url"):
                name = self.resolve(node.get(key))
                if name and Path(name).suffix.lower() in MEDIA:
                    relative = base + "/rise-media/" + PurePosixPath(name).name
                    if (self.dest / relative).exists() and (
                        self.dest / relative
                    ).read_bytes() != _read(self.archive, name):
                        relative = (
                            base
                            + "/rise-media/"
                            + hashlib.sha256(name.encode()).hexdigest()[:12]
                            + "-"
                            + PurePosixPath(name).name
                        )
                    self.write(relative, _read(self.archive, name))
                    self.media.append(relative)
                    self.media_map[name] = relative

    def recover(self):
        if not isinstance(self.data, dict):
            raise RecoveryError("No Rise course object was found.")
        course = self.data.get("course", self.data)
        if not isinstance(course, dict) or not isinstance(course.get("lessons"), list):
            raise RecoveryError("No Rise lesson data was found.")
        title = _plain(course.get("title", ""))[:160] or "Recovered Activity"
        for lesson in course["lessons"]:
            if not isinstance(lesson, dict):
                continue
            lesson_title = str(lesson.get("title", ""))
            role = _role(lesson_title)
            before = sum(map(len, self.blocks.values()))
            for node in _walk(lesson.get("items", [])):
                text = node.get("srcdoc")
                if isinstance(text, str) and text.strip():
                    target = (
                        "story" if re.search("\\b(?:const|let|var)\\s+stories\\s*=", text) else role
                    )
                    if re.search("\\b(?:const|let|var)\\s+SCENARIOS\\s*=", text):
                        target = "exercise"
                    if target:
                        if re.search("<iframe[^>]+src=[\"\\'](?:https?:)?//", text, re.I) and (
                            not re.search("\\bstories\\s*=", text)
                        ):
                            self.warnings.append(
                                f"{lesson_title}: an external-only frame could not be recovered."
                            )
                        else:
                            self.embedded(target, text, lesson_title)
                media = node.get("media")
                if isinstance(media, dict) and isinstance(media.get("sandbox"), dict):
                    try:
                        self.sandbox(role or "exercise", media["sandbox"], lesson_title)
                    except ARCHIVE_ERRORS as error:
                        self.warnings.append(
                            f"{lesson_title}: could not fully recover the web object: {str(error)[:300]}"
                        )
                if role:
                    for key in ("embed", "iframe"):
                        external = (media or {}).get(key) if isinstance(media, dict) else None
                        if isinstance(external, dict) and external.get("src"):
                            self.warnings.append(
                                f"{lesson_title}: includes an external embed; its remote content is not in the ZIP."
                            )
            if role and sum(map(len, self.blocks.values())) == before:
                self.native(role, lesson)
            if not role:
                for family, target in [
                    ("process", "story"),
                    ("knowledge-check", "exercise"),
                    ("sorting", "exercise"),
                ]:
                    selected = [
                        b
                        for b in lesson.get("items", [])
                        if isinstance(b, dict) and family in (b.get("family"), b.get("type"))
                    ]
                    if selected:
                        self.native(target, {**lesson, "items": selected})
            for node in _walk(lesson.get("items", [])):
                attachment = (
                    (node.get("media") or {}).get("attachment")
                    if isinstance(node.get("media"), dict)
                    else None
                )
                if not isinstance(attachment, dict):
                    continue
                for key in ("key", "src", "originalUrl"):
                    name = self.resolve(attachment.get(key))
                    if name and Path(name).suffix.lower() in MEDIA:
                        self.write("support/" + PurePosixPath(name).name, _read(self.archive, name))
                        break
        for role in ("story", "exercise"):
            if not self.blocks[role]:
                self.warnings.append(
                    f"No packaged {role} content was found. Add its original files or review the external link."
                )
        audio_names = {
            PurePosixPath(p).name
            for p in self.media
            if Path(p).suffix.lower() in {".wav", ".mp3", ".ogg", ".m4a", ".aac", ".flac"}
        }
        missing = set()
        for page in self.dest.rglob("*.html"):
            text = page.read_text(encoding="utf-8-sig", errors="replace")
            for reference in re.findall(
                "[\"\\']([^\"\\'\\s<>]+\\.(?:wav|mp3|ogg|m4a))[\"\\']", text, re.I
            ):
                if reference.startswith(("http:", "https:", "//")):
                    continue
                if PurePosixPath(reference).name not in audio_names:
                    missing.add(reference)
        if missing:
            self.warnings.append(
                "Audio referenced but not packaged: " + ", ".join(sorted(missing)[:8])
            )
        stats = {
            role: {
                "blocks": len(self.blocks[role]),
                "images": len(
                    set(
                        (
                            p
                            for p in self.media
                            if p.startswith(role + "/")
                            and Path(p).suffix.lower()
                            in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
                        )
                    )
                ),
                "audio": len(
                    set(
                        (
                            p
                            for p in self.media
                            if p.startswith(role + "/")
                            and Path(p).suffix.lower()
                            in {".wav", ".mp3", ".ogg", ".m4a", ".aac", ".flac"}
                        )
                    )
                ),
            }
            for role in self.blocks
        }
        if self.blocks["story"] and (not stats["story"]["audio"]):
            self.warnings.append(
                "No story audio files were packaged. New Kokoro narration will be generated during updating."
            )
        ancestor = PurePosixPath(self.prefix)
        manifest_names = set()
        for parent in (ancestor, *ancestor.parents):
            manifest_names.add((parent / "imsmanifest.xml").as_posix().casefold())
        manifest = {
            "title": title,
            "blocks": self.blocks,
            "stats": stats,
            "warnings": list(dict.fromkeys(self.warnings)),
            "packageType": "SCORM" if manifest_names & set(self.names) else "Web",
            "source": self.origin,
            "mediaFiles": sorted(set(self.media)),
            "mediaMap": self.media_map,
        }
        self.write("recovery.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode())
        self.write(
            "support/source-recovery.json",
            json.dumps(manifest, ensure_ascii=False, indent=2).encode(),
        )
        digest = hashlib.sha256(title.encode())
        for path in sorted(self.dest.rglob("*")):
            if (
                path.is_file()
                and path.parts
                and (path.relative_to(self.dest).parts[0] in ("story", "exercise"))
            ):
                digest.update(path.relative_to(self.dest).as_posix().encode())
                digest.update(path.read_bytes())
        manifest["fingerprint"] = digest.hexdigest()
        return manifest


def recover(archive_path, destination):
    """Recover one Rise ZIP, or a ZIP containing independent Rise ZIPs."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    budget = Budget()
    results = []
    failures = []

    def visit(source, label, depth=0):
        if depth > MAX_DEPTH:
            failures.append({"source": label, "error": "ZIP nesting is deeper than four levels."})
            return
        try:
            with zipfile.ZipFile(source) as archive:
                budget.check(archive)
                candidates = [
                    n
                    for n in archive.namelist()
                    if PurePosixPath(n).name.lower()
                    in ("runtime-data.js", "course-data.json", "course.json")
                ]
                recognized = []
                if candidates:
                    for name in candidates:
                        if len(results) >= 50:
                            failures.append(
                                {"source": label, "error": "Use up to 50 courses per batch."}
                            )
                            break
                        target = destination / f"course_{len(results) + len(failures) + 1}"
                        try:
                            data = _decode(_read(archive, name))
                            target.mkdir()
                            prefix = PurePosixPath(name).parent.as_posix()
                            prefix = "" if prefix == "." else prefix
                            result = Course(
                                archive, prefix, data, target, budget, depth, label
                            ).recover()
                            result["directory"] = target.name
                            results.append(result)
                            recognized.append(prefix)
                        except ARCHIVE_ERRORS as error:
                            failures.append(
                                {"source": label + "/" + name, "error": str(error)[:500]}
                            )
                nested = [
                    n
                    for n in archive.namelist()
                    if n.lower().endswith(".zip")
                    and (not any((p.startswith((".", "__MACOSX")) for p in PurePosixPath(n).parts)))
                    and (
                        not any((not prefix or n.startswith(prefix + "/") for prefix in recognized))
                    )
                ]
                if not nested and (not candidates):
                    failures.append(
                        {
                            "source": label,
                            "error": "No recognized Rise course data was found. This may be an unsupported or external-only export.",
                        }
                    )
                for name in nested:
                    try:
                        if archive.getinfo(name).file_size > MAX_UPLOAD:
                            raise RecoveryError("An inner ZIP exceeds 1 GB.")
                        if depth >= MAX_DEPTH:
                            raise RecoveryError("ZIP nesting is deeper than four levels.")
                        with tempfile.SpooledTemporaryFile(
                            max_size=16 * 1024**2, dir=destination
                        ) as spool:
                            with archive.open(name) as member:
                                shutil.copyfileobj(member, spool, 1024**2)
                            spool.seek(0)
                            visit(spool, label + " / " + name, depth + 1)
                    except ARCHIVE_ERRORS as error:
                        failures.append({"source": label + " / " + name, "error": str(error)[:500]})
        except ARCHIVE_ERRORS as error:
            failures.append({"source": label, "error": str(error)[:500]})

    visit(archive_path, Path(archive_path).name)
    return {"courses": results, "failures": failures}
