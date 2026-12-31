"""A loopback-only personal web app. Start with Python or the supplied Docker Compose."""

import argparse
import io
import json
import mimetypes
import re
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import activity_history
import audio_profiles
import audio_qa
import batch_updates
import core
import data_backup
import learning_checks
import local_tts
import performance_metrics
import pipeline
import project_transfer
import request_catalog
import runner_status
import scorm_export
import studio_status
import title_generator
from app_logging import configure
from http_support import Route, Upload, allowed_host

LOGGER = configure(core.DATA)
performance_metrics.configure(core.DATA)
import audio_engine as audio
import exporter
import review_engine

audio.load_saved_keys()
from audio_queue import AudioQueue

QUEUE = AudioQueue()
from game_rules import LAYOUTS
from image_assets import cached_image, preview_manifest

ROUTES = [
    Route("GET", "/api/heygen/templates", "heygen_templates"),
    Route("GET", "/api/projects/([a-f0-9]{32})/heygen", "heygen_jobs"),
    Route("POST", "/api/projects/([a-f0-9]{32})/heygen", "heygen_create"),
    Route("POST", "/api/projects/([a-f0-9]{32})/heygen/([a-f0-9]{32})/resume", "heygen_resume"),
    Route("GET", "/api/projects/([a-f0-9]{32})/heygen/([a-f0-9]{32})/video", "heygen_download"),
    Route(
        "GET",
        "/project/([a-f0-9]{32})/review/([a-f0-9]{32})/preview/(story|exercise)/index.html",
        "review_preview",
    ),
    Route(
        "GET",
        "/project/([a-f0-9]{32})/review/([a-f0-9]{32})/preview/(story|exercise)/assets/(images|audio)/([A-Za-z0-9_. -]+)",
        "review_preview_asset",
    ),
    Route("POST", "/api/projects/([a-f0-9]{32})/scorm", "scorm_export"),
    Route("GET", "/healthz", "health"),
    Route("GET", "/api/backups/([a-f0-9]{32})", "backup_download"),
    Route("POST", "/api/backups", "backup_create"),
    Route("GET", "/api/projects/([a-f0-9]{32})/history", "history_list"),
    Route("POST", "/api/projects/([a-f0-9]{32})/history/([a-f0-9]{32})/restore", "history_restore"),
    Route("GET", "/api/projects/([a-f0-9]{32})/learning-checks", "learning_check"),
    Route("GET", "/api/transfers/download/([a-f0-9]{32})", "handle_transfer_download", 0),
    Route("GET", "/api/title\\-plans", "handle_title_plans", 0),
    Route("GET", "/api/title-plans/([a-f0-9]{32})", "handle_title_plan", 0),
    Route("GET", "/api/batch\\-updates", "handle_batch_list", 0),
    Route(
        "GET",
        "/api/batch-updates/([a-f0-9]{32})(?:/(prompt|download/(.+)))?",
        "handle_batch_detail",
        0,
    ),
    Route("GET", "/api/projects/([a-f0-9]{32})/qa", "handle_audio_qa", 0),
    Route("GET", "/api/audio\\-queue", "handle_audio_queue", 0),
    Route("GET", "/api/studio\\-status", "handle_studio_status", 0),
    Route("GET", "/api/state", "handle_state", 0),
    Route("GET", "/api/projects/([a-f0-9]{32})(/editor)?", "handle_project", 0),
    Route(
        "GET",
        "/api/projects/([a-f0-9]{32})/reviews(?:/([a-f0-9]{32})(?:/images/(reference_[a-f0-9]{12}\\.png))?)?",
        "handle_reviews",
        0,
    ),
    Route("GET", "/api/projects/([a-f0-9]{32})/status", "handle_project_status", 0),
    Route("GET", "/api/projects/([a-f0-9]{32})/job", "handle_audio_job", 0),
    Route("GET", "/api/requests/([a-f0-9]{32})/download", "handle_request_download", 0),
    Route(
        "GET", "/project/([a-f0-9]{32})/preview/(story|exercise)/index.html", "handle_preview", 0
    ),
    Route(
        "GET",
        "/project/([a-f0-9]{32})/preview/(story|exercise)/assets/(images|audio)/([A-Za-z0-9_. -]+)",
        "handle_preview_asset",
        0,
    ),
    Route("GET", "/files/([a-f0-9]{32})/preview-images/scene_([1-6])", "handle_preview_image", 0),
    Route("GET", "/files/([a-f0-9]{32})/(.+)", "handle_project_file", 0),
    Route("POST", "/api/transfers/import", "handle_transfer_import", 2147483648),
    Route("POST", "/api/batch-updates/([a-f0-9]{32})/rise", "handle_rise_import", 1073741824),
    Route("POST", "/api/transfers/export", "handle_transfer_export", 0),
    Route("POST", "/api/title\\-plans", "handle_title_generate", 0),
    Route("POST", "/api/title-plans/([a-f0-9]{32})/create", "handle_title_create", 0),
    Route("POST", "/api/batch\\-updates", "handle_batch_create", 0),
    Route(
        "POST",
        "/api/batch-updates/([a-f0-9]{32})/(upload|discover|pair|prepare|queue-audio|check|export)",
        "handle_batch_action",
        0,
    ),
    Route(
        "POST", "/api/projects/([a-f0-9]{32})/qa/(start|pause|queue)", "handle_audio_qa_action", 0
    ),
    Route(
        "POST", "/api/projects/([a-f0-9]{32})/audio/keep-existing", "handle_keep_existing_audio", 0
    ),
    Route(
        "POST",
        "/api/projects/([a-f0-9]{32})/audio/confirm-legacy-voice",
        "handle_confirm_legacy_voice",
        0,
    ),
    Route("POST", "/api/audio\\-queue/add", "handle_queue_add", 0),
    Route("POST", "/api/audio\\-queue/pause", "handle_queue_pause", 0),
    Route("POST", "/api/audio\\-queue/resume", "handle_queue_resume", 0),
    Route("POST", "/api/audio\\-queue/remove", "handle_queue_remove", 0),
    Route("POST", "/api/audio\\-queue/move", "handle_queue_move", 0),
    Route("POST", "/api/requests/([a-f0-9]{32})/runner", "handle_runner_enqueue", 0),
    Route("POST", "/api/settings", "handle_settings_update", 0),
    Route("POST", "/api/keys", "handle_keys_save", 0),
    Route("POST", "/api/keys/change", "handle_keys_change", 0),
    Route("POST", "/api/import/zip", "handle_zip_import", 0),
    Route("POST", "/api/import/json", "handle_json_import", 0),
    Route("POST", "/api/import/txt", "handle_text_import", 0),
    Route("POST", "/api/example", "handle_example", 0),
    Route("POST", "/api/requests", "handle_request_create", 0),
    Route("POST", "/api/audit", "handle_audit", 0),
    Route("POST", "/api/requests/([a-f0-9]{32})/load", "handle_request_load", 0),
    Route(
        "POST",
        "/api/projects/([a-f0-9]{32})/reviews(?:/([a-f0-9]{32})/(save|attachment|remove-attachment|prepare|import|approve|reject))?",
        "handle_review_action",
        0,
    ),
    Route("POST", "/api/projects/([a-f0-9]{32})/image/([0-5])/review", "handle_review_image", 0),
    Route(
        "POST",
        "/api/projects/([a-f0-9]{32})/(save|image/[0-5]|audio/start|audio/pause|audio/zip|export|edit/request|edit/import|images/request|video/request|video/import|video/confirm|exercise/request|exercise/import)",
        "route_project_action",
        0,
    ),
]
REQUEST_ERRORS = {}


def requests_list():
    return request_catalog.listing(core.DATA, core.request_info, runner_status.info, REQUEST_ERRORS)


def watch_requests(stop):
    while not stop.wait(3):
        for d in request_catalog.pending(core.DATA):
            try:
                with core.LOCK:
                    if not core.request_pending(d):
                        REQUEST_ERRORS.pop(d.name, None)
                        continue
                    core.load_request(d.name)
                REQUEST_ERRORS.pop(d.name, None)
            except Exception as e:
                LOGGER.exception("Request %s could not be imported", d.name)
                REQUEST_ERRORS[d.name] = (
                    str(e)
                    if isinstance(e, core.UserError)
                    else "The result is incomplete. Run the included validation helper again."
                )
        try:
            pipeline.tick(QUEUE)
        except Exception:
            LOGGER.exception("Automatic pipeline tick failed")


class Handler(BaseHTTPRequestHandler):
    server_version = "ActivityStudioWeb/1.24"

    def log_message(self, *args):
        LOGGER.info(
            "%s %s %s",
            getattr(self, "command", "?"),
            urllib.parse.urlsplit(getattr(self, "path", "")).path,
            args[2] if len(args) > 2 else "diagnostic",
        )

    def headers_common(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")

    def json(self, data, status=200):
        if getattr(self, "_upload", None):
            self._upload.close()
            self._upload = None
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.headers_common()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def raw(self, data, mime="text/html; charset=utf-8"):
        self.send_response(200)
        self.headers_common()
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def file(self, path):
        path = Path(path)
        if not path.is_file():
            return self.json({"error": "This file is not available yet."}, 404)
        length = path.stat().st_size
        start = 0
        end = length - 1
        partial = False
        if self.headers.get("Range"):
            m = re.fullmatch("bytes=(\\d+)-(\\d*)", self.headers["Range"])
            if not m:
                return self.json({"error": "Unsupported file range."}, 416)
            start = int(m[1])
            end = min(int(m[2]) if m[2] else end, end)
            partial = True
            if start > end:
                return self.json({"error": "File range is outside this file."}, 416)
        self.send_response(206 if partial else 200)
        self.headers_common()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_header("Content-Type", mime)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{length}")
        if path.suffix.lower() in (".zip", ".docx", ".txt", ".json"):
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + urllib.parse.quote(path.name),
            )
        self.end_headers()
        if self.command != "HEAD":
            with path.open("rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    def check_host(self):
        return allowed_host(self.headers.get("Host", ""))

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def send_response(self, code, message=None):
        self._timing_status = code
        return super().send_response(code, message)

    def send_header(self, keyword, value):
        if keyword.lower() == "content-length":
            self._timing_bytes = int(value)
        return super().send_header(keyword, value)

    def dispatch(self, method):
        self._timing_status = 0
        self._timing_bytes = 0
        self._timing_route = "unmatched"
        with performance_metrics.measure("http.request", method=self.command) as timing:
            try:
                return self._dispatch(method)
            finally:
                timing.update(
                    route=self._timing_route,
                    status=self._timing_status,
                    response_bytes=0 if self.command == "HEAD" else self._timing_bytes,
                )

    def _dispatch(self, method):
        if not self.check_host():
            self.close_connection = True
            return self.json({"error": "Open Studio using its configured address."}, 403)
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if method == "POST":
            origin = self.headers.get("Origin")
            if self.headers.get("X-Requested-With") != "ActivityStudio" or (
                origin
                and origin
                not in ("http://" + self.headers["Host"], "https://" + self.headers["Host"])
            ):
                self.close_connection = True
                return self.json({"error": "Reload Activity Studio before making changes."}, 403)
        upload = None
        try:
            for route in ROUTES:
                match = route.match(method, path)
                if match is None:
                    continue
                self._timing_route = route.handler
                body, raw = ({}, None)
                if method == "POST":
                    length = int(self.headers.get("Content-Length", "0"))
                    binary = (
                        route.upload_limit
                        or path in ("/api/import/zip", "/api/audit")
                        or path.endswith("/upload")
                        or re.search("/image/[0-5]$|/attachment$", path)
                    )
                    limit = (
                        route.upload_limit
                        or (
                            32 * 1024**2
                            if "/image/" in path
                            else 16 * 1024**2 if path.endswith("/attachment") else core.MAX_UPLOAD
                        )
                        if binary
                        else 2 * 1024**2
                    )
                    if self.headers.get("Transfer-Encoding"):
                        raise core.UserError("Use a fixed-length upload.")
                    upload = Upload(
                        self.rfile, length, limit, core.DATA / "imports", core.UserError
                    )
                    self._upload = upload
                    if binary:
                        raw = upload.path
                    else:
                        body = json.loads(upload.path.read_text(encoding="utf-8-sig"))
                        if not isinstance(body, dict):
                            raise core.UserError("Send a JSON object.")
                    if binary and (
                        re.search("/image/[0-5]$", path) or path.endswith("/attachment")
                    ):
                        raw = raw.read_bytes()
                return getattr(self, route.handler)(match, body, raw)
            if method == "POST":
                self.close_connection = True
                return self.json({"error": "This action is not available."}, 404)
            web = core.BASE / "web"
            file = (web / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
            if not file.is_relative_to(web) or not file.is_file():
                return self.json({"error": "Page not found."}, 404)
            self._timing_route = "static"
            return self.file(file)
        except core.UserError as error:
            self.close_connection = method == "POST"
            self.json({"error": str(error)}, 400)
        except (ValueError, FileNotFoundError, KeyError, TypeError):
            self.close_connection = method == "POST"
            LOGGER.exception("%s %s rejected incomplete data", method, path)
            self.json({"error": "This item is incomplete. Check its format and try again."}, 400)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            LOGGER.info("%s %s client disconnected", method, path)
        except Exception:
            self.close_connection = method == "POST"
            LOGGER.exception("%s %s failed", method, path)
            self.json(
                {"error": "This action could not finish. Your saved files have been kept."}, 500
            )
        finally:
            if upload:
                upload.close()

    def handle_transfer_download(self, m, body, raw):
        return self.file(project_transfer.download(m[1]))

    def handle_title_plans(self, m, body, raw):
        return self.json(title_generator.listing())

    def handle_title_plan(self, m, body, raw):
        return self.json(title_generator.detail(m[1]))

    def handle_batch_list(self, m, body, raw):
        return self.json(batch_updates.listing())

    def handle_batch_detail(self, m, body, raw):
        batch = batch_updates
        bid, action, name = m.groups()
        if action and action.startswith("download/"):
            return self.file(batch.download(bid, name))
        if action == "prompt":
            return self.json({"prompt": batch.conversion_prompt(bid)})
        record = batch.detail(bid)
        for item in record["items"]:
            item["conversionError"] = REQUEST_ERRORS.get(item.get("requestId"))
        return self.json(record)

    def handle_audio_qa(self, m, body, raw):
        root = core.project_dir(m[1])
        p = core.read_json(root / "activity.json")
        qa = audio_qa
        return self.json(
            {"job": qa.public_job(m[1]), "results": qa.results(root, p, core.settings())}
        )

    def handle_audio_queue(self, m, body, raw):
        return self.json(QUEUE.public())

    def handle_studio_status(self, m, body, raw):
        return self.json(studio_status.overview(QUEUE.public()))

    def handle_state(self, m, body, raw):
        return self.json(
            {
                "projects": core.list_projects(),
                "settings": core.settings(),
                "keys": audio.key_info(),
                "keyStorage": audio.key_storage_info(),
                "categories": core.CATEGORIES,
                "layouts": LAYOUTS,
                "requests": requests_list(),
                "queue": QUEUE.public(),
                "localVoice": local_tts.availability(),
                "version": "Web 1.24",
            }
        )

    def handle_project(self, m, body, raw):
        return self.json(
            {**core.snapshot(m[1], editor_only=bool(m[2])), "job": audio.public_job(m[1])}
        )

    def handle_reviews(self, m, body, raw):
        pid, rid, name = m.groups()
        if not rid:
            return self.json(review_engine.listing(pid))
        record = review_engine.info(pid, rid)
        if name:
            if not any((a["file"] == name for a in record["attachments"])):
                raise core.UserError("Choose an attached screenshot.")
            return self.file(review_engine.folder(pid, rid) / name)
        record["error"] = record.get("error") or REQUEST_ERRORS.get(record.get("requestId"))
        return self.json(record)

    def handle_project_status(self, m, body, raw):
        pid = m[1]
        errors = []
        for rid, message in REQUEST_ERRORS.copy().items():
            try:
                info = core.request_info(rid)
                if (
                    info["brief"].get("OriginProject") == pid
                    or (info.get("imported") or {}).get("id") == pid
                ):
                    errors.append(message)
            except (OSError, ValueError):
                continue
        return self.json(
            {
                "id": pid,
                "syncToken": core.project_token(pid),
                "errors": errors,
                "settings": core.settings(),
                "desiredAudioProfile": audio_profiles.profile(core.settings()),
            }
        )

    def handle_audio_job(self, m, body, raw):
        return self.json({"job": audio.public_job(m[1]), "keys": audio.key_info()})

    def handle_request_download(self, m, body, raw):
        root = core.DATA / "requests" / m[1]
        core.request_info(m[1])
        memory = io.BytesIO()
        with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as z:
            for f in root.rglob("*"):
                if f.is_file() and (not f.is_symlink()):
                    z.write(f, f.relative_to(root))
        self.send_response(200)
        self.headers_common()
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="Activity-request.zip"')
        self.send_header("Content-Length", str(memory.tell()))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(memory.getvalue())
        return

    def review_preview(self, m, body, raw):
        import review_proposals

        project = review_proposals.candidate(m[1], m[2])
        lower = (
            urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("level", ["lower"])[0]
            != "upper"
        )
        return self.raw(
            exporter.player(project, m[3], core.project_dir(m[1]), lower=lower).encode()
        )

    def review_preview_asset(self, m, body, raw):
        import review_proposals

        pid, rid, mode, kind, name = m.groups()
        project = review_proposals.candidate(pid, rid)
        if kind == "images":
            return self.file(review_proposals.preview_image(pid, rid, name))
        root = core.project_dir(pid)
        clip = next((clip for clip in core.clips(project) if clip["Name"] == name), None)
        if not clip or core.audio_status(root, clip, core.settings()) not in (
            "Ready",
            "Original recording",
        ):
            raise core.UserError("This proposal has new narration. Generate it after approval.")
        return self.file(audio_profiles.directory(root) / name)

    def handle_preview(self, m, body, raw):
        root = core.project_dir(m[1])
        snap = core.snapshot(m[1])
        return self.raw(
            exporter.player(
                snap["project"],
                m[2],
                root,
                image_files=preview_manifest(root, len(snap["project"]["Scenes"])),
            ).encode()
        )

    def handle_preview_asset(self, m, body, raw):
        root = core.project_dir(m[1])
        if m[3] == "images":
            image = re.fullmatch("scene_([1-6])\\.(png|jpg)", m[4])
            if not image:
                return self.json({"error": "Choose a scene image."}, 404)
            if not (root / "images" / f"scene_{image[1]}.png").is_file():
                return self.json({"error": "This scene image is not available yet."}, 404)
            return self.file(cached_image(root, int(image[1])))
        if m[3] == "audio":
            p = core.read_json(root / "activity.json")
            clip = next((c for c in core.clips(p) if c["Name"] == m[4]), None)
            if not clip or core.audio_status(root, clip, core.settings()) not in (
                "Ready",
                "Original recording",
            ):
                return self.json({"error": "Generate the current recording before listening."}, 404)
        return self.file(
            (audio_profiles.directory(root) if m[3] == "audio" else root / m[3]) / m[4]
        )

    def handle_preview_image(self, m, body, raw):
        root = core.project_dir(m[1])
        if not (root / "images" / f"scene_{m[2]}.png").is_file():
            return self.json({"error": "This scene image is not available yet."}, 404)
        return self.file(cached_image(root, int(m[2])))

    def handle_project_file(self, m, body, raw):
        root = core.project_dir(m[1])
        file = (root / m[2]).resolve()
        if not file.is_relative_to(root.resolve()) or any(
            (x.startswith(".") for x in Path(m[2]).parts)
        ):
            raise core.UserError("Choose a project file.")
        if m[2].startswith("audio/") and "/" not in m[2][6:]:
            file = audio_profiles.directory(root) / m[2][6:]
        return self.file(file)

    def handle_transfer_import(self, m, body, raw):
        return self.json(project_transfer.import_projects(raw))

    def handle_rise_import(self, m, body, raw):
        return self.json(
            batch_updates.ingest_rise(
                m[1], urllib.parse.unquote(self.headers.get("X-File-Name", "Rise export.zip")), raw
            )
        )

    def handle_transfer_export(self, m, body, raw):
        return self.json(project_transfer.export_projects(body.get("projects")))

    def handle_title_generate(self, m, body, raw):
        return self.json(title_generator.generate())

    def handle_title_create(self, m, body, raw):
        return self.json(
            title_generator.create_selected(
                m[1], body.get("items"), body.get("levels", "Both"), body.get("scenes", 0)
            )
        )

    def handle_batch_create(self, m, body, raw):
        return self.json(batch_updates.create(body.get("title", "Older activities")))

    def handle_batch_action(self, m, body, raw):
        batch = batch_updates
        bid, action = m.groups()
        if action == "upload":
            return self.json(
                batch.upload(
                    bid,
                    self.headers.get("X-Source-Role"),
                    urllib.parse.unquote(self.headers.get("X-File-Name", "")),
                    raw,
                )
            )
        if action == "discover":
            return self.json(batch.discover(bid))
        if action == "pair":
            return self.json(batch.pair(bid, body.get("story"), body.get("exercise")))
        if action == "prepare":
            return self.json(batch.prepare(bid, body.get("items"), bool(body.get("runner"))))
        if action == "queue-audio":
            return self.json(
                batch.queue_audio(
                    bid, body.get("items"), QUEUE, body.get("voice"), body.get("speed")
                )
            )
        return self.json(batch.start_work(bid, body.get("items"), action, bool(body.get("draft"))))

    def handle_audio_qa_action(self, m, body, raw):
        qa = audio_qa
        pid, action = m.groups()
        if action == "start":
            return self.json(qa.start(pid))
        if action == "pause":
            return self.json(qa.pause(pid))
        names = qa.flagged(pid)
        if not names:
            raise core.UserError("There are no current flagged recordings to re-record.")
        return self.json(QUEUE.add([pid], names=names, force=True))

    def handle_keep_existing_audio(self, m, body, raw):
        return self.json(audio_profiles.keep_existing(m[1]))

    def handle_confirm_legacy_voice(self, m, body, raw):
        return self.json(audio_profiles.confirm_legacy_voice(m[1], body.get("profileId")))

    def handle_queue_add(self, m, body, raw):
        return self.json(QUEUE.add(body.get("projects")))

    def handle_queue_pause(self, m, body, raw):
        return self.json(QUEUE.pause())

    def handle_queue_resume(self, m, body, raw):
        return self.json(QUEUE.resume())

    def handle_queue_remove(self, m, body, raw):
        return self.json(QUEUE.remove(body["id"]))

    def handle_queue_move(self, m, body, raw):
        return self.json(QUEUE.move(body["id"], body["direction"]))

    def handle_runner_enqueue(self, m, body, raw):
        return self.json(runner_status.enqueue(m[1]))

    def handle_settings_update(self, m, body, raw):
        return self.json(core.save_settings(body))

    def handle_keys_save(self, m, body, raw):
        return self.json(
            {"keys": audio.set_keys(body.get("text", "")), "keyStorage": audio.key_storage_info()}
        )

    def handle_keys_change(self, m, body, raw):
        return self.json(
            {
                "keys": audio.change_key(int(body["index"]), body["action"]),
                "keyStorage": audio.key_storage_info(),
            }
        )

    def handle_zip_import(self, m, body, raw):
        return self.json(core.import_zip(raw))

    def handle_json_import(self, m, body, raw):
        return self.json(core.snapshot(core.create_project(core.parse_activity(body["text"]))))

    def handle_text_import(self, m, body, raw):
        cs = core.parse_map(body["text"])
        p = {
            "Kind": "audio",
            "Title": str(body.get("title", "Imported audio batch"))[:160],
            "Clips": cs,
        }
        return self.json(core.snapshot(core.create_project(p)))

    def handle_example(self, m, body, raw):
        p = core.parse_activity(json.dumps(core.schema_example()))
        return self.json(core.snapshot(core.create_project(p)))

    def handle_request_create(self, m, body, raw):
        request = core.prepare_request(body)
        if body.get("run") is True:
            request["runner"] = runner_status.enqueue(request["id"])
        return self.json(request)

    def handle_audit(self, m, body, raw):
        return self.json(core.folder_audit(raw))

    def handle_request_load(self, m, body, raw):
        with core.LOCK:
            return self.json(core.load_request(m[1]))

    def handle_review_action(self, m, body, raw):
        pid, rid, action = m.groups()
        if not rid:
            return self.json(review_engine.save(pid, body))
        if action in ("approve", "reject"):
            import review_proposals

            review_proposals.decide(pid, rid, body, action == "approve")
            return self.json(review_engine.info(pid, rid))
        if action == "save":
            return self.json(review_engine.save(pid, body, rid))
        if action == "attachment":
            return self.json(
                review_engine.attach(
                    pid,
                    rid,
                    raw,
                    urllib.parse.unquote(self.headers.get("X-File-Name", "Screenshot")),
                )
            )
        if action == "remove-attachment":
            return self.json(review_engine.remove_attachment(pid, rid, body["file"]))
        if action == "prepare":
            return self.json(review_engine.prepare(pid, rid))
        if action == "import":
            return self.json(review_engine.import_response(pid, rid, body["text"]))

    def handle_review_image(self, m, body, raw):
        return self.json(
            core.review_image(
                m[1],
                int(m[2]),
                body.get("approved") is True,
                body.get("revision"),
                body.get("sourceToken"),
                editor_only=body.get("editorOnly") is True,
            )
        )

    def route_project_action(self, m, body, raw):
        pid, action = m.groups()
        core.project_dir(pid)
        if action == "save":
            return self.json(
                core.save_project(
                    pid,
                    body["project"],
                    body["revision"],
                    body.get("sourceToken"),
                    editor_only=body.get("editorOnly") is True,
                )
            )
        if action.startswith("image/"):
            return self.json(core.put_image(pid, int(action.split("/")[1]), raw))
        if action == "edit/import":
            return self.json(
                core.import_edit(
                    pid,
                    body["text"],
                    body["revision"],
                    body.get("sourceToken"),
                    body.get("requestId"),
                )
            )
        if action == "edit/request":
            return self.json(core.prepare_edit(pid))
        if action == "images/request":
            return self.json(core.prepare_images(pid, body["indices"]))
        if action == "exercise/request":
            return self.json(core.prepare_exercise(pid))
        if action == "exercise/import":
            return self.json(
                core.import_exercise(pid, body["text"], body["revision"], body.get("requestId"))
            )
        if action == "video/request":
            return self.json(core.prepare_video(pid))
        if action == "video/import":
            return self.json(core.import_video(pid, body["text"]))
        if action == "video/confirm":
            return self.json(core.confirm_video(pid, body["level"], body["revision"]))
        if action == "audio/start":
            return self.json(
                {
                    "job": audio.start_job(
                        pid,
                        body.get("names"),
                        bool(body.get("force")),
                        replace_profile=bool(body.get("replaceProfile")),
                    )
                }
            )
        if action == "audio/pause":
            return self.json({"job": audio.pause_job(pid)})
        if action == "audio/zip":
            return self.json(exporter.audio_zip(pid))
        if action == "export":
            return self.json(exporter.make_export(pid, bool(body.get("draft"))))

    def heygen_templates(self, m, body, raw):
        import heygen_video

        return self.json({"templates": heygen_video.presets()})

    def heygen_jobs(self, m, body, raw):
        import heygen_video

        return self.json({"jobs": heygen_video.jobs(m[1])})

    def heygen_create(self, m, body, raw):
        import heygen_video

        return self.json(heygen_video.prepare(m[1], body))

    def heygen_resume(self, m, body, raw):
        import heygen_video

        return self.json(heygen_video.resume(m[1], m[2]))

    def heygen_download(self, m, body, raw):
        import heygen_video

        return self.file(heygen_video.video_file(m[1], m[2]))

    def health(self, m, body, raw):
        return self.json({"status": "ok", "version": "Web 1.24"})

    def backup_create(self, m, body, raw):
        return self.json(data_backup.create(QUEUE))

    def backup_download(self, m, body, raw):
        return self.file(data_backup.download(m[1]))

    def history_list(self, m, body, raw):
        return self.json(activity_history.listing(m[1]))

    def history_restore(self, m, body, raw):
        return self.json(
            activity_history.restore(m[1], m[2], body.get("revision"), body.get("sourceToken"))
        )

    def learning_check(self, m, body, raw):
        return self.json(
            learning_checks.analyze(core.read_json(core.project_dir(m[1]) / "activity.json"))
        )

    def scorm_export(self, m, body, raw):
        return self.json(
            scorm_export.make(
                m[1], body.get("version"), bool(body.get("draft")), body.get("level", "lower")
            )
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    stop = threading.Event()
    threading.Thread(target=watch_requests, args=(stop,), daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"Activity Studio Web: http://localhost:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        QUEUE.close()
        server.server_close()


if __name__ == "__main__":
    main()
