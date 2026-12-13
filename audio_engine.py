"""Resumable Google WAV generation with keys saved in the local data volume."""

import base64
import io
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from email.utils import parsedate_to_datetime

import core
from core import (
    LOCK,
    UserError,
    atomic,
    audio_status,
    clips,
    digest,
    fingerprint,
    project_dir,
    read_json,
    settings,
    valid_wave,
)

MUTEX = threading.RLock()
KEYS = []
JOBS = {}
QUEUE_RESERVED = False
LAST_REQUEST_AT = 0
KEY_STORAGE_ERROR = ""


def key_file():
    return core.DATA / ".secrets/audio-keys.json"


def _values(text):
    if not isinstance(text, str):
        raise UserError("Paste one API key per line.")
    values = list(dict.fromkeys((s.strip() for s in re.split("[\r\n,;]+", text) if s.strip())))
    if len(values) > 100 or any((len(v) > 300 or re.search("\\s", v) for v in values)):
        raise UserError("Paste one API key per line, with no extra words.")
    return values


def _save_keys(values):
    global KEY_STORAGE_ERROR
    file = key_file()
    folder = file.parent
    temp = folder / (file.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        if folder.is_symlink() or file.is_symlink():
            raise OSError("Linked secret storage is not supported")
        folder.mkdir(mode=448, parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(folder, 448)
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 384)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"Version": 1, "Keys": values}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, file)
        KEY_STORAGE_ERROR = ""
    except OSError:
        raise UserError(
            "Could not save audio keys. Check that Studio can write to your data folder."
        ) from None
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def load_saved_keys():
    global KEY_STORAGE_ERROR
    with MUTEX:
        if any((j.get("running") for j in JOBS.values())):
            raise UserError("Pause audio before reloading saved keys.")
        file = key_file()
        try:
            if not file.exists():
                KEYS.clear()
                KEY_STORAGE_ERROR = ""
                return key_info()
            if file.is_symlink() or file.parent.is_symlink() or file.stat().st_size > 65536:
                raise ValueError()
            if os.name != "nt":
                os.chmod(file.parent, 448)
                os.chmod(file, 384)
            data = read_json(file)
            if (
                not isinstance(data, dict)
                or data.get("Version") != 1
                or (not isinstance(data.get("Keys"), list))
                or any(
                    (
                        not isinstance(v, str) or not v or re.search("[\\s,;]", v)
                        for v in data["Keys"]
                    )
                )
            ):
                raise ValueError()
            values = _values("\n".join(data["Keys"]))
            KEYS[:] = [{"secret": v, "status": "Ready"} for v in values]
            KEY_STORAGE_ERROR = ""
        except (OSError, ValueError, TypeError, UserError):
            KEYS.clear()
            KEY_STORAGE_ERROR = "Saved audio keys could not be read. The file was kept. Replace the key list in Settings to save it again."
        return key_info()


def key_storage_info():
    with MUTEX:
        return {
            "saved": key_file().is_file() and (not bool(KEY_STORAGE_ERROR)),
            "error": KEY_STORAGE_ERROR,
        }


def key_info():
    with MUTEX:
        return [
            {
                "index": i,
                "label": "Key " + str(i + 1),
                "suffix": k["secret"][-4:],
                "status": k["status"],
                "retryAt": k.get("retryAt"),
            }
            for i, k in enumerate(KEYS)
        ]


def set_keys(text):
    values = _values(text)
    with MUTEX:
        if any((j.get("running") for j in JOBS.values())):
            raise UserError("Pause the running audio job before replacing keys.")
        _save_keys(values)
        KEYS[:] = [{"secret": v, "status": "Ready"} for v in values]
    return key_info()


def change_key(index, action):
    with MUTEX:
        if any((j.get("running") for j in JOBS.values())):
            raise UserError("Pause the audio job before changing key order.")
        if not 0 <= index < len(KEYS):
            raise UserError("Choose an API key.")
        updated = [dict(k) for k in KEYS]
        if action == "remove":
            updated.pop(index)
        elif action == "up" and index > 0:
            updated[index - 1], updated[index] = (updated[index], updated[index - 1])
        elif action == "down" and index < len(updated) - 1:
            updated[index + 1], updated[index] = (updated[index], updated[index + 1])
        elif action == "reset":
            updated[index]["status"] = "Ready"
            updated[index].pop("retryAt", None)
        elif action not in ("up", "down"):
            raise UserError("Choose a valid key action.")
        _save_keys([k["secret"] for k in updated])
        KEYS[:] = updated
    return key_info()


def retry_plan(body, retry_after=None, now=None):
    now = now or time.time()
    signals = []
    seconds = None
    try:
        error = json.loads(body).get("error", {})
        signals.extend((str(error.get(k, "")) for k in ("message", "type", "reason")))
        for d in error.get("details", []):
            signals.append(str(d.get("reason", "")))
            if str(d.get("@type", "")).endswith("RetryInfo"):
                m = re.fullmatch("(\\d+(?:\\.\\d+)?)s", str(d.get("retryDelay", "")))
                if m:
                    seconds = max(seconds or 0, float(m[1]))
            for v in d.get("violations", []):
                signals.extend(
                    (str(v.get(k, "")) for k in ("quotaId", "quotaMetric", "description"))
                )
    except (ValueError, AttributeError):
        pass
    text = " ".join(signals)
    kind = (
        "Quota used"
        if re.search(
            "per[_ -]?(day|month)|daily (quota|limit)|quota (is )?(exhausted|used up)|insufficient (funds|credits)|quota_exceeded",
            text,
            re.I,
        )
        else (
            "Cooling down"
            if re.search(
                "per[_ -]?(minute|second)|rate[_ -]?limit|too_many_requests|short period",
                text,
                re.I,
            )
            else "Limit reached"
        )
    )
    if retry_after:
        try:
            seconds = max(seconds or 0, float(retry_after))
        except ValueError:
            try:
                seconds = max(seconds or 0, parsedate_to_datetime(retry_after).timestamp() - now)
            except (ValueError, TypeError):
                pass
    if seconds is None:
        m = re.search("retry (?:in|after)\\s+(\\d+(?:\\.\\d+)?)s", text, re.I)
        if m:
            seconds = float(m[1])
    if kind == "Limit reached" and seconds is not None and (seconds <= 300):
        kind = "Cooling down"
    return (kind, max(1, seconds) if seconds is not None else None)


class ApiError(Exception):

    def __init__(self, code, body="", retry=None):
        self.code = code
        self.body = body
        self.retry = retry


def google_request(clip, opts, key):
    part = {"text": clip["Text"]}
    if opts["style"].strip():
        part["speechMetadata"] = {"style": opts["style"]}
    payload = {
        "contents": [{"role": "user", "parts": [part]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": opts["voice"]}}},
        },
    }
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + opts["model"]
        + ":generateContent",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            body = json.load(response)
    except urllib.error.HTTPError as e:
        raise ApiError(
            e.code, e.read(65536).decode("utf-8", errors="replace"), e.headers.get("Retry-After")
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ApiError(0)
    try:
        parts = body["candidates"][0]["content"]["parts"]
        chunks = []
        mime = None
        for p in parts:
            data = p.get("inlineData")
            if data:
                if mime and mime != data["mimeType"]:
                    raise UserError("Google returned mixed audio formats. Retry this clip.")
                mime = data["mimeType"]
                chunks.append(base64.b64decode(data["data"], validate=True))
        raw = b"".join(chunks)
        if raw.startswith(b"RIFF"):
            if not valid_wave(raw):
                raise UserError("Google returned an incomplete WAV. Retry this clip.")
            return raw
        if (
            not mime
            or not re.match("^audio/(L16|pcm|raw)(;|$)", mime, re.I)
            or (not raw)
            or len(raw) % 2
        ):
            raise UserError(
                "Google returned no readable audio. Try one clip first or check the model name."
            )
        rate = re.search("rate=(\\d+)", mime)
        rate = int(rate[1]) if rate else 24000
        channels = re.search("channels=(\\d+)", mime)
        if not 8000 <= rate <= 192000 or (channels and channels[1] != "1"):
            raise UserError("This audio format is not supported.")
        output = io.BytesIO()
        with wave.open(output, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(raw)
        return output.getvalue()
    except (KeyError, IndexError, TypeError, ValueError):
        raise UserError(
            "Google did not return audio. Check the speech model and try a single clip."
        )


def public_job(pid, job=None):
    with MUTEX:
        j = job if job is not None else JOBS.get(pid)
        if not j:
            return None
        result = {k: v for k, v in j.items() if not k.startswith("_")}
        result["elapsed"] = (
            round(time.time() - j["started"], 1) if j["running"] else j.get("elapsed", 0)
        )
        result["remaining"] = result["total"] - result["completed"]
        result["waitRemaining"] = max(0, round(result.get("waitUntil", 0) - time.time()))
        return result


def start_job(
    pid,
    names=None,
    force=False,
    api=google_request,
    _from_queue=False,
    replace_profile=False,
    _voice_options=None,
):
    import audio_profiles

    root = project_dir(pid)
    p = read_json(root / "activity.json")
    available = clips(p)
    from audio_profiles import prepare

    opts = settings()
    if _voice_options is not None:
        fixed = audio_profiles.local_overrides(_voice_options)
        opts.update(fixed)
        opts["_voiceOptions"] = fixed
    if replace_profile:
        names = None
    if names is not None:
        if not isinstance(names, list) or any((not isinstance(n, str) for n in names)):
            raise UserError("Select audio clips from this project.")
        wanted = set(names)
        if wanted - set((c["Name"] for c in available)):
            raise UserError("One of the selected clips does not belong to this project.")
        for c in available:
            if c["Name"] in wanted and c.get("Parts"):
                wanted.update((p["Name"] for p in c["Parts"]))
        available = [c for c in available if c["Name"] in wanted]
    if not available:
        raise UserError("Select at least one clip.")
    with MUTEX:
        if QUEUE_RESERVED and (not _from_queue):
            raise UserError("Pause the audio queue before starting a separate test recording.")
        if any((j["running"] for j in JOBS.values())):
            raise UserError("Pause the current audio job before starting another.")
        if opts.get("engine", "gemini") == "gemini" and (not KEYS):
            raise UserError("Add your Google API keys in Settings first.")
        if opts.get("engine") == "kokoro" and api is google_request:
            from local_tts import availability, kokoro_request

            if not availability()["available"]:
                raise UserError(availability()["message"])
            api = kokoro_request
        opts = prepare(root, p, opts, replace_profile)
        if opts.get("_replacement"):
            available = clips(p)
        JOBS[pid] = {
            "running": True,
            "state": "Starting",
            "message": "Preparing your audio…",
            "completed": 0,
            "total": len(available),
            "currentClip": "",
            "started": time.time(),
            "eta": None,
            "waitUntil": 0,
            "logs": [],
            "_pause": threading.Event(),
            "_source": digest(json.dumps(clips(p), sort_keys=True, ensure_ascii=False).encode()),
        }
        j = JOBS[pid]
    thread = threading.Thread(target=run_job, args=(pid, available, opts, force, api), daemon=True)
    j["_thread"] = thread
    thread.start()
    return public_job(pid)


def pause_job(pid):
    with MUTEX:
        if pid in JOBS and JOBS[pid]["running"]:
            JOBS[pid]["_pause"].set()
            JOBS[pid][
                "message"
            ] = "Pausing after the current request. Completed clips will be kept."
    return public_job(pid)


def run_job(pid, available, opts, force, api):
    import audio_profiles

    global LAST_REQUEST_AT
    root = project_dir(pid)
    j = JOBS[pid]
    stop = j["_pause"]
    generated = 0
    seconds = 0
    last_call = 0
    known = {}

    def source_signature(p):
        return digest(json.dumps(clips(p), sort_keys=True, ensure_ascii=False).encode())

    from audio_profiles import activate, clip_fingerprint, directory, profile

    audio_dir = directory(root, opts)
    original_source = j["_source"]
    original_profile = profile(opts)

    def ensure_current():
        if source_signature(read_json(root / "activity.json")) != original_source:
            raise UserError(
                "This Activity audio script changed while it was running. Review the changes and resume; completed clips are kept."
            )
        current = settings()
        if opts.get("_voiceOptions"):
            current.update(opts["_voiceOptions"])
        if profile(current) != original_profile:
            raise UserError(
                "Audio preferences changed. Review them and resume the queue; completed clips are kept."
            )

    def update(**kw):
        with MUTEX:
            j.update(kw)

    def log(text):
        with MUTEX:
            j["logs"] = (j["logs"] + [text])[-60:]

    def wait(duration, message):
        update(state="Waiting", message=message, waitUntil=time.time() + duration)
        interrupted = stop.wait(duration)
        update(waitUntil=0)
        return not interrupted

    try:
        for clip in available:
            if stop.is_set():
                break
            ensure_current()
            if clip.get("Parts"):
                from wave_bundle import assemble

                with LOCK:
                    assemble(root, read_json(root / "activity.json"), opts)
                if audio_status(root, clip, opts) != "Ready":
                    raise UserError(
                        "Make the question and choice recordings before combining this question."
                    )
                update(completed=j["completed"] + 1)
                log("Combined " + clip["Name"])
                continue
            if not force and audio_status(root, clip, opts) in ("Ready", "Original recording"):
                update(completed=j["completed"] + 1)
                continue
            update(currentClip=clip["Name"], message="Making " + clip["Name"], state="Generating")
            retries = {}
            tried = set()
            wave_data = None
            if opts.get("engine") == "kokoro" and (not stop.is_set()):
                start = time.time()
                wave_data = api(clip, opts, None)
                seconds += time.time() - start
                generated += 1
            while wave_data is None and (not stop.is_set()):
                with MUTEX:
                    now = time.time()
                    for k in KEYS:
                        if k["status"] == "Cooling down" and k.get("retryAt", 0) <= now:
                            k["status"] = "Ready"
                    index = next(
                        (
                            i
                            for i, k in enumerate(KEYS)
                            if i not in tried and k["status"] == "Ready"
                        ),
                        None,
                    )
                    future = [
                        k.get("retryAt", 0)
                        for i, k in enumerate(KEYS)
                        if i not in tried and k["status"] == "Cooling down"
                    ]
                if index is None:
                    if future and 0 < min(future) - time.time() <= 300:
                        if not wait(
                            min(future) - time.time(),
                            "Google asked for a short wait. Your audio will resume automatically.",
                        ):
                            break
                        continue
                    raise UserError(
                        "The available keys have reached a limit or need attention. Your completed clips are saved. Try again when Google restores access."
                    )
                delay = max(last_call, LAST_REQUEST_AT) + opts["delay"] - time.time()
                if delay > 0 and (
                    not wait(delay, "Spacing requests to give Google time between clips.")
                ):
                    break
                if stop.is_set():
                    break
                update(
                    state="Generating",
                    message="Making " + clip["Name"] + " with Key " + str(index + 1),
                    waitUntil=0,
                )
                start = time.time()
                last_call = start
                LAST_REQUEST_AT = start
                try:
                    wave_data = api(clip, opts, KEYS[index]["secret"])
                    seconds += time.time() - start
                    generated += 1
                    break
                except ApiError as error:
                    retries[index] = retries.get(index, 0) + 1
                    if error.code == 429:
                        kind, retry = retry_plan(error.body, error.retry)
                        with MUTEX:
                            KEYS[index]["status"] = kind
                            if retry:
                                KEYS[index]["retryAt"] = time.time() + retry
                        log("Key " + str(index + 1) + ": " + kind + ".")
                        if kind == "Cooling down" and retries[index] <= 3:
                            duration = retry or min(60, 10 * retries[index])
                            KEYS[index]["retryAt"] = time.time() + duration
                            if duration > 300:
                                raise UserError(
                                    "Google requested a longer wait. Resume later; completed clips are saved."
                                )
                            if not wait(
                                duration,
                                "Google is cooling down. Your audio will continue after this countdown.",
                            ):
                                break
                            KEYS[index]["status"] = "Ready"
                            continue
                        tried.add(index)
                        if not opts["failover"]:
                            raise UserError(
                                "This key reached a limit. Completed clips are saved; resume later or choose another key."
                            )
                    elif error.code in (401, 403):
                        KEYS[index]["status"] = "Check key"
                        tried.add(index)
                        log("Key " + str(index + 1) + ": check access.")
                        if not opts["failover"]:
                            raise UserError(
                                "Google could not use this key. Check its access and model availability."
                            )
                    elif error.code >= 500 and retries[index] <= 2:
                        if not wait(
                            10 * retries[index], "Google is busy. Retrying this clip shortly."
                        ):
                            break
                    elif error.code == 0:
                        raise UserError(
                            "Could not reach Google. Check your internet connection, then resume. Completed clips are saved."
                        )
                    else:
                        raise UserError(
                            "Google could not make this recording. Check the speech model, voice and key access, then test a single clip."
                        )
            if wave_data is None:
                break
            if not valid_wave(wave_data):
                raise UserError("This recording was incomplete. Resume to retry the current clip.")
            sha = digest(wave_data)
            if sha in known and known[sha] != clip["Text"]:
                raise UserError(
                    "Google returned identical audio for different text. The duplicate was not saved. Test the current clip before resuming."
                )
            known[sha] = clip["Text"]
            file = audio_dir / clip["Name"]
            with LOCK:
                ensure_current()
                if file.exists():
                    atomic(
                        audio_dir / ".history" / (str(time.time_ns()) + "-" + clip["Name"]),
                        file.read_bytes(),
                        True,
                    )
                atomic(file, wave_data, True)
                atomic(
                    file.parent / ".progress" / (clip["Name"] + ".json"),
                    {
                        "Version": 5,
                        "Fingerprint": clip_fingerprint(clip, opts),
                        "Profile": audio_profiles.identity(audio_profiles.profile(opts)),
                        "AudioHash": sha,
                        "CreatedUtc": time.time(),
                    },
                )
            update(
                completed=j["completed"] + 1,
                eta=round(
                    (
                        seconds / generated
                        + (opts["delay"] if opts.get("engine", "gemini") == "gemini" else 0)
                    )
                    * (j["total"] - j["completed"] - 1)
                ),
            )
            log("Saved " + clip["Name"])
        done = j["completed"] == j["total"]
        if done:
            activate(root, read_json(root / "activity.json"), opts)
        update(
            state="Complete" if done else "Paused",
            eta=0 if done else j.get("eta"),
            message=(
                "Your audio is ready to review and export."
                if done
                else "Paused. Completed clips are saved. You can resume this Activity audio when ready."
            ),
        )
    except Exception as error:
        message = (
            str(error)
            if isinstance(error, UserError)
            else "The audio job stopped unexpectedly. Completed clips were kept; check settings and resume."
        )
        update(state="Needs attention", message=message)
        log(message)
    finally:
        update(running=False, elapsed=round(time.time() - j["started"], 1), waitUntil=0)
