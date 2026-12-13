"""Persistent sequential Activity queue; keys are stored separately from queue metadata."""

import copy
import json
import threading
import time
import uuid
from pathlib import Path

import audio_engine as audio
import core

PENDING = {"Waiting", "Running", "Paused", "Needs attention"}


class AudioQueue:

    def __init__(self, path=None, api=None):
        import audio_profiles

        self.path = Path(path or core.DATA / "audio-queue.json")
        self.api = api
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None
        self.active = None
        self.job = None
        self.message = "Add Activities to generate their audio in order."
        self.entries = []
        self.paused = False
        if self.path.exists():
            raw = self.path.read_bytes()
            try:
                data = json.loads(raw.decode("utf-8-sig"))
                rows = data["entries"]
                if data.get("version") != 1 or not isinstance(rows, list):
                    raise ValueError()
                for e in rows:
                    if (
                        not isinstance(e, dict)
                        or any(
                            (not isinstance(e.get(k), str) for k in ("id", "pid", "title", "state"))
                        )
                        or e["state"] not in PENDING | {"Complete"}
                        or any(
                            (type(e.get(k)) is not int or e[k] < 0 for k in ("total", "completed"))
                        )
                    ):
                        raise ValueError()
                for e in rows:
                    if "audioOptions" in e:
                        audio_profiles.local_overrides(e["audioOptions"])
                fields = (
                    "id",
                    "pid",
                    "title",
                    "state",
                    "total",
                    "completed",
                    "message",
                    "created",
                    "updated",
                    "names",
                    "force",
                    "pipelineVersion",
                    "audioOptions",
                )
                self.entries = [{k: e[k] for k in fields if k in e} for e in rows]
            except (ValueError, TypeError, KeyError, core.UserError):
                recovery = self.path.with_name(
                    self.path.stem + ".recovery-" + str(time.time_ns()) + ".json"
                )
                core.atomic(recovery, raw, True)
                self.paused = True
                self.message = "The saved queue could not be read. A recovery copy was kept. Re-add your Activities; their recordings are unchanged."
                self._save()
                return
            for e in self.entries:
                if e["state"] == "Running":
                    e["state"] = "Paused"
            self.paused = any((e["state"] in PENDING for e in self.entries))
            self.message = (
                (
                    "Studio restarted. Your saved keys are loaded. Resume the queue when ready."
                    if audio.key_info() or not self._needs_google()
                    else "Studio restarted. Add Google keys in Settings, then resume the saved queue."
                )
                if self.paused
                else "Add Activities to generate their audio in order."
            )
            self._save()

    def _save(self):
        fields = (
            "id",
            "pid",
            "title",
            "state",
            "total",
            "completed",
            "message",
            "created",
            "updated",
            "names",
            "force",
            "pipelineVersion",
            "audioOptions",
        )
        core.atomic(
            self.path,
            {
                "version": 1,
                "paused": self.paused,
                "message": self.message,
                "entries": [{k: e[k] for k in fields if k in e} for e in self.entries],
            },
        )

    def _needs_google(self):
        return any(
            (
                e["state"] in PENDING
                and e.get("audioOptions", {}).get("engine", core.settings().get("engine", "gemini"))
                == "gemini"
                for e in self.entries
            )
        )

    def _reserve(self):
        with audio.MUTEX:
            audio.QUEUE_RESERVED = not self.paused and any(
                (e["state"] in PENDING for e in self.entries)
            )

    def ensure_worker(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.thread = threading.Thread(target=self._work, daemon=True)
            self.thread.start()

    def public(self):
        with self.lock:
            rows = copy.deepcopy(self.entries)
            current = None
            if self.active and self.job:
                job = audio.public_job(self.active["pid"], self.job)
                current = {
                    "id": self.active["id"],
                    "pid": self.active["pid"],
                    "title": self.active["title"],
                    "job": job,
                }
                for e in rows:
                    if e["id"] == self.active["id"]:
                        e.update(
                            completed=job["completed"],
                            total=job["total"],
                            message="Completed recordings are skipped.",
                        )
            return {
                "paused": self.paused,
                "message": self.message,
                "entries": rows,
                "active": current,
                "waiting": sum((e["state"] in PENDING and e["state"] != "Running" for e in rows)),
                "pending": sum((e["state"] in PENDING for e in rows)),
            }

    def add(self, pids, names=None, force=False, pipeline_version=None, audio_options=None):
        import audio_profiles

        if audio_options is not None:
            audio_options = audio_profiles.local_overrides(audio_options)
        if (
            not isinstance(pids, list)
            or not pids
            or len(pids) > 100
            or any((not isinstance(p, str) for p in pids))
        ):
            raise core.UserError("Choose one to 100 Activities for the queue.")
        if names is not None and (
            len(pids) != 1
            or not isinstance(names, list)
            or (not names)
            or any((not isinstance(n, str) for n in names))
        ):
            raise core.UserError("Choose valid recordings from one Activity.")
        projects = []
        for pid in dict.fromkeys(pids):
            p = core.read_json(core.project_dir(pid) / "activity.json")
            count = len(core.clips(p))
            if names is not None and set(names) - {c["Name"] for c in core.clips(p)}:
                raise core.UserError("The clip list changed. Run the audio check again.")
            if not count:
                raise core.UserError("This Activity has no audio clips to queue.")
            projects.append((pid, p["Title"], count))
        with self.lock:
            existing = {e["pid"] for e in self.entries if e["state"] in PENDING}
            if names is not None and pids[0] in existing:
                raise core.UserError(
                    "This Activity is already queued. Finish or remove its existing queue entry first."
                )
            additions = [p for p in projects if p[0] not in existing]
            if sum((e["state"] in PENDING for e in self.entries)) + len(additions) > 100:
                raise core.UserError("The queue can hold up to 100 pending Activities.")
            completed = [e for e in self.entries if e["state"] == "Complete"][-30:]
            self.entries = completed + [e for e in self.entries if e["state"] != "Complete"]
            now = time.time()
            for pid, title, count in additions:
                self.entries.append(
                    {
                        "id": uuid.uuid4().hex,
                        "pid": pid,
                        "title": title,
                        "state": "Waiting",
                        "total": count,
                        "completed": 0,
                        "message": "Uses the latest saved script when it starts.",
                        "created": now,
                        "updated": now,
                        **({"names": names, "force": bool(force)} if names is not None else {}),
                        **({"pipelineVersion": pipeline_version} if pipeline_version else {}),
                        **({"audioOptions": audio_options} if audio_options else {}),
                    }
                )
            if self._needs_google() and (not audio.key_info()):
                self.paused = True
                self.message = "Add Google keys in Settings, then resume the queue."
            elif not self.paused and additions:
                self.message = "Activities will generate one after another."
            self._reserve()
            self._save()
            result = self.public()
            result["added"] = len(additions)
        self.ensure_worker()
        return result

    def pause(self):
        with self.lock:
            self.paused = True
            self.message = (
                "Queue paused. The current request finishes safely; completed clips are kept."
            )
            if self.active:
                audio.pause_job(self.active["pid"])
            self._reserve()
            self._save()
            return self.public()

    def resume(self):
        with self.lock:
            if self.active and self.job and self.job.get("running") and self.job["_pause"].is_set():
                raise core.UserError(
                    "The current recording is finishing. Resume after it has paused."
                )
            if self.active and self.job and (not self.job.get("running")):
                self.paused = True
                self._step()
            if self._needs_google() and (not audio.key_info()):
                raise core.UserError(
                    "Add your Google API keys in Settings before resuming the queue."
                )
            for e in self.entries:
                if e["state"] in ("Paused", "Needs attention"):
                    e.update(
                        state="Waiting",
                        message="Ready to resume; completed clips are skipped.",
                        updated=time.time(),
                    )
            self.paused = False
            self.message = "Activities will generate one after another."
            self._reserve()
            self._save()
            result = self.public()
        self.ensure_worker()
        return result

    def remove(self, entry_id):
        with self.lock:
            e = next((e for e in self.entries if e["id"] == entry_id), None)
            if not e:
                raise core.UserError("The queue changed. Refresh and choose the Activity again.")
            if self.active and self.active["id"] == entry_id:
                raise core.UserError(
                    "Pause the queue and wait for the current recording to finish before removing this Activity."
                )
            self.entries.remove(e)
            self._reserve()
            self._save()
            return self.public()

    def move(self, entry_id, direction):
        if direction not in ("up", "down"):
            raise core.UserError("Choose Move up or Move down.")
        with self.lock:
            slots = [
                i
                for i, e in enumerate(self.entries)
                if e["state"] in PENDING and e["state"] != "Running"
            ]
            position = next(
                (j for j, i in enumerate(slots) if self.entries[i]["id"] == entry_id), None
            )
            if position is None:
                raise core.UserError("Only waiting or paused Activities can be reordered.")
            target = position + (-1 if direction == "up" else 1)
            if 0 <= target < len(slots):
                a, b = (slots[position], slots[target])
                self.entries[a], self.entries[b] = (self.entries[b], self.entries[a])
            self._save()
            return self.public()

    def _step(self):
        with self.lock:
            if self.active:
                if self.job.get("running"):
                    return
                result = audio.public_job(self.active["pid"], self.job)
                e = self.active
                e.update(
                    state=result["state"],
                    completed=result["completed"],
                    total=result["total"],
                    message=result["message"],
                    updated=time.time(),
                )
                if result["state"] != "Complete":
                    self.paused = True
                    self.message = e["title"] + ": " + result["message"]
                self.active = None
                self.job = None
                self._reserve()
                self._save()
            if self.paused:
                return
            e = next((e for e in self.entries if e["state"] in PENDING), None)
            if not e:
                self._reserve()
                if self.entries and self.message != "All queued Activities are complete.":
                    self.message = "All queued Activities are complete."
                    self._save()
                return
            with audio.MUTEX:
                if any((j.get("running") for j in audio.JOBS.values())):
                    self.message = "Waiting for the current test recording to finish."
                    return
            try:
                p = core.read_json(core.project_dir(e["pid"]) / "activity.json")
                e["title"] = p["Title"]
                e.update(
                    state="Running",
                    message="Starting the latest saved script.",
                    updated=time.time(),
                )
                kwargs = {"_from_queue": True}
                if e.get("audioOptions"):
                    kwargs["_voice_options"] = e["audioOptions"]
                if e.get("names"):
                    kwargs.update(names=e["names"], force=bool(e.get("force")))
                if self.api is not None:
                    kwargs["api"] = self.api
                audio.start_job(e["pid"], **kwargs)
                self.active = e
                self.job = audio.JOBS[e["pid"]]
                self.message = "Generating " + e["title"] + "."
                self._save()
            except Exception as error:
                e.update(
                    state="Needs attention",
                    message=(
                        str(error)
                        if isinstance(error, core.UserError)
                        else "Could not start this Activity. Its files were kept."
                    ),
                    updated=time.time(),
                )
                self.paused = True
                self.message = e["message"]
                self._reserve()
                self._save()

    def _work(self):
        while not self.stop.wait(0.15):
            try:
                self._step()
            except Exception:
                with self.lock:
                    self.paused = True
                    self.message = "The queue paused unexpectedly. Completed clips are kept; review and resume."
                    if self.active:
                        audio.pause_job(self.active["pid"])
                    self._reserve()
                    self._save()

    def close(self):
        with self.lock:
            self.paused = True
            self.stop.set()
            if self.active:
                audio.pause_job(self.active["pid"])
            self._reserve()
            self._save()
        if self.thread:
            self.thread.join(2)
