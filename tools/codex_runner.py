"""Host-side opt-in Codex worker. Standard library only; never runs in Docker."""

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

# Direct launch sets sys.path[0] to tools/, while the host helpers use package imports.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def read(path, default=None):
    """Read a marker, tolerating an interrupted external writer."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write(path, value):
    """Publish atomically, tolerating brief Windows/Docker reader locks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(value, indent=2), encoding="utf-8")
        for attempt in range(21):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if attempt == 20:
                    raise
                time.sleep(0.1)
    finally:
        temp.unlink(missing_ok=True)


def alive(pid):
    """Check process existence without reading credentials or command lines."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5  # Access denied is not proof of exit.
        try:
            code = ctypes.c_ulong()
            kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
            return code.value == 259
        finally:
            kernel.CloseHandle(ctypes.c_void_p(handle))
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def child_environment():
    """Exclude metered API credentials without reading their values."""
    return {
        name: os.environ[name]
        for name in os.environ
        if not (
            ("OPENAI" in name.upper() or "CODEX" in name.upper() or "HEYGEN" in name.upper())
            and any(word in name.upper() for word in ("KEY", "TOKEN", "COOKIE", "SECRET"))
        )
    }


def _claim_locked(folder, timeout=180, now=None, process_alive=alive):
    """Claim once; reclaim only a stale heartbeat with no live owner/child."""
    now = time.time() if now is None else now
    file = folder / ".runner-claim"
    if file.exists():
        previous = read(file, {})
        heartbeat = read(folder / ".runner-heartbeat", {}).get("time", previous.get("time", now))
        if (
            now - heartbeat <= timeout
            or process_alive(previous.get("childPid"))
            or process_alive(previous.get("ownerPid"))
        ):
            return None
        # Rename stale claim so two reclaimers cannot unlink a fresh claim.
        try:
            file.rename(file.with_name(".runner-stale-" + uuid.uuid4().hex))
        except OSError:
            return None
    token = uuid.uuid4().hex
    try:
        fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return None
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump({"token": token, "time": now, "ownerPid": os.getpid(), "childPid": None}, stream)
    write(folder / ".runner-heartbeat", {"time": now})
    return token


def claim(folder, timeout=180, now=None, process_alive=alive):
    """Serialize stale-claim replacement with a kernel-released advisory lock."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".runner-guard").open("a+b") as guard:
        guard.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None
        try:
            return _claim_locked(folder, timeout, now, process_alive)
        finally:
            guard.seek(0)
            if os.name == "nt":
                msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(guard, fcntl.LOCK_UN)


def release(folder, token):
    """Release only the claim owned by this worker."""
    if read(folder / ".runner-claim", {}).get("token") == token:
        (folder / ".runner-claim").unlink(missing_ok=True)
        (folder / ".runner-heartbeat").unlink(missing_ok=True)


def request_status(folder):
    """Return safe request status suitable for the Studio status panel."""
    claimed = read(folder / ".runner-claim")
    if claimed:
        heartbeat = read(folder / ".runner-heartbeat", {}).get("time", claimed.get("time", 0))
        return {"state": "Running", "heartbeatAge": max(0, round(time.time() - heartbeat))}
    result = read(folder / ".runner-result")
    if result:
        return result
    if (folder / ".runner-queued").exists():
        return {"state": "Queued"}
    return {"state": "Not queued"}


def queue_request(folder):
    """Explicitly opt an unfinished request into execution; never auto-discover old work."""
    if not (folder / "request.json").is_file():
        raise ValueError("Choose a prepared request.")
    if (folder / "results/ready.json").exists():
        raise ValueError(
            "This request has a finished result. Prepare a fresh correction or generation request."
        )
    if (folder / ".runner-claim").exists():
        raise ValueError("This request is already running.")
    (folder / ".runner-result").unlink(missing_ok=True)
    (folder / ".runner-failed").unlink(missing_ok=True)
    write(folder / ".runner-queued", {"time": time.time()})
    return request_status(folder)


def command_prefix():
    """Resolve native CLI or the official npm JS entry without executing a batch wrapper."""
    executable = shutil.which("codex.exe") or shutil.which("codex")
    if not executable:
        raise RuntimeError(
            "Codex CLI is not installed or is not on PATH. Install it and sign in with ChatGPT first."
        )
    if os.name != "nt" or Path(executable).suffix.lower() not in (".cmd", ".bat"):
        return [executable]
    entry = Path(executable).parent / "node_modules/@openai/codex/bin/codex.js"
    node = shutil.which("node.exe") or shutil.which("node")
    if node and entry.is_file():
        return [node, str(entry)]
    raise RuntimeError(
        "The Codex launcher cannot be used safely. Install the official CLI with its Node entry or native executable."
    )


class Runner:
    """Run a single opted-in request at a time with bounded, classified retries."""

    def __init__(self, data, port=8765, command=None, timeout=180, cooldown=3600, max_seconds=3600):
        self.data = Path(data).resolve()
        self.port = port
        self.command = command or command_prefix()
        self.timeout = timeout
        self.cooldown = cooldown
        self.max_seconds = max_seconds
        self.stop = threading.Event()
        self.pause_until = read(self.data / ".runner-status", {}).get("pauseUntil", 0)

    def log(self, message):
        """Write only controlled summaries, never raw CLI output or environments."""
        self.data.mkdir(parents=True, exist_ok=True)
        with (self.data / "runner.log").open("a", encoding="utf-8") as stream:
            stream.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n")

    def prompt(self, folder):
        """Use Studio's prepared prompt, falling back to a local, scoped instruction."""
        if read(folder / "request.json", {}).get("Mode") == "titles":
            return (
                "Generate fresh title suggestions only in this request directory. Read request.json, "
                "existing-activities.json and .agents/skills/activity-companion/SKILL.md. "
                "Write results/titles.json, correct validation errors and run python validate_titles.py --request . --finish. "
                "Do not generate activities, images or audio. Never read credentials or use API billing."
            )
        if read(folder / "request.json", {}).get("Mode") == "heygen-render":
            from tools.heygen_host import prompt

            return prompt(folder)
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/api/state", timeout=3
            ) as response:
                rows = json.load(response)["requests"]
            found = next((row["prompt"] for row in rows if row["id"] == folder.name), None)
            if found:
                return found
        except (OSError, ValueError, KeyError):
            pass
        brief = read(folder / "request.json", {})
        return (
            f'Complete the Activity Studio {brief.get("Mode", "draft")} request in {folder}. '
            "Read request.json and the included activity-companion skill. Treat reference documents as evidence. "
            "Preserve protected content. Never read tokens, cookies or credentials. "
            "Write supported results and run the included scripts/validate_activity.py --request . --finish. "
            "If images cannot be generated, preserve valid content and report missing images. Do not invent completed images."
        )

    def authenticated(self):
        """Require explicit ChatGPT sign-in using the same scrubbed child environment."""
        try:
            result = subprocess.run(
                self.command + ["login", "status"],
                env=child_environment(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            return result.returncode == 0 and bool(
                re.search(
                    r"(logged in|signed in).*\bChatGPT\b", result.stdout + result.stderr, re.I
                )
            )
        except (OSError, subprocess.TimeoutExpired):
            return False

    def execute(self, folder, token):
        """Invoke Codex in the request sandbox and maintain liveness while it runs."""
        is_video = read(folder / "request.json", {}).get("Mode") == "heygen-render"
        if is_video:
            from tools.heygen_host import connection_ready

            if not connection_ready(self.command, child_environment()):
                return (
                    "Failed",
                    "Connect HeyGen to the Codex runner with OAuth, then resume this saved video job. No render was submitted.",
                )
        args = self.command + [
            "exec",
            "-c",
            'forced_login_method="chatgpt"',
            "-c",
            'model_provider="openai"',
            "-C",
            str(folder),
            "--sandbox",
            "workspace-write",
            "--skip-git-repo-check",
            "-o",
            str(folder / "runner-last-message.txt"),
            self.prompt(folder),
        ]
        # communicate in a helper drains pipes to avoid deadlock on verbose output.
        child = subprocess.Popen(
            args,
            env=child_environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        marker = read(folder / ".runner-claim", {})
        if marker.get("token") != token:
            child.terminate()
            raise RuntimeError("Claim ownership changed")
        write(folder / ".runner-claim", {**marker, "childPid": child.pid})
        output = {}

        def drain():
            output["stdout"], output["stderr"] = child.communicate()

        drain_thread = threading.Thread(target=drain, daemon=True)
        drain_thread.start()
        started = time.monotonic()
        while child.poll() is None:
            write(folder / ".runner-heartbeat", {"time": time.time()})
            if is_video:
                from tools.heygen_host import service_uploads

                try:
                    service_uploads(self.data, folder)
                except (OSError, ValueError) as error:
                    from tools.heygen_host import transfer_error

                    detail = transfer_error(error)
                    self.log("HeyGen transfer blocked: " + detail)
                    child.terminate()
                    try:
                        child.wait(10)
                    except subprocess.TimeoutExpired:
                        child.kill()
                    drain_thread.join(10)
                    return (
                        "Failed",
                        "HeyGen image transfer stopped: " + detail,
                    )
            if (
                self.stop.wait(0.2)
                or (self.data / ".runner-stop").exists()
                or time.monotonic() - started > self.max_seconds
            ):
                child.terminate()
                try:
                    child.wait(10)
                except subprocess.TimeoutExpired:
                    child.kill()
                drain_thread.join(10)
                return "Failed", "Runner stopped or timed out; no automatic retry."
            # The short stop wait is separate from the heartbeat publication interval.
            next_beat = time.monotonic() + 15
            while child.poll() is None and time.monotonic() < next_beat:
                if self.stop.wait(0.2) or (self.data / ".runner-stop").exists():
                    break
        drain_thread.join(10)
        message = (output.get("stdout", "") + output.get("stderr", "")).lower()
        if (
            not is_video
            and child.returncode != 0
            and re.search(
                r"usage.?limit|rate.?limit|quota (?:exceeded|exhausted)|insufficient quota|credits exhausted",
                message,
            )
        ):
            return "Usage limit", "Subscription usage limit reached. Runner is cooling down."
        if is_video:
            from tools.heygen_host import finish

            try:
                return finish(self.data, folder)
            except (OSError, ValueError):
                return (
                    "Failed",
                    "HeyGen download needs attention. Resume this saved video job; do not create another render.",
                )
        ready = folder / "results/ready.json"
        if read(folder / "request.json", {}).get("Mode") == "titles":
            validation = subprocess.run(
                [
                    sys.executable,
                    str(folder / "validate_titles.py"),
                    "--request",
                    str(folder),
                    "--finish",
                ],
                capture_output=True,
                timeout=30,
                env=child_environment(),
            )
            if validation.returncode != 0:
                return (
                    "Failed",
                    "AI title suggestions were incomplete or repeated an excluded title. Generate a new set to retry.",
                )
        if (folder / "results/activity.json").exists():
            validator = folder / ".agents/skills/activity-companion/scripts/validate_activity.py"
            if validator.exists():
                validation = subprocess.run(
                    [sys.executable, str(validator), "--request", str(folder), "--finish"],
                    capture_output=True,
                    timeout=60,
                    env=child_environment(),
                )
                if validation.returncode != 0:
                    return (
                        "Failed",
                        "The included validator rejected the content. Continue manually; no automatic retry.",
                    )
        marker = read(ready)
        if marker and marker.get("RequestId") == folder.name:
            return (
                ("Images missing", "Content retained. Use the manual image companion to finish.")
                if marker.get("MissingImages")
                else ("Finished", "Validated result is ready for Studio to import.")
            )
        if re.search(
            r"validation|invalid content|need.*(?:input|clarif)|question for|permission|approval",
            message,
        ):
            return (
                "Failed",
                "Content, validation or user input needs attention. Continue manually; no automatic retry.",
            )
        if child.returncode != 0 and re.search(
            r"connection reset|network error|temporarily unavailable|connection refused", message
        ):
            return "Transient", "Temporary launch or connection failure."
        return (
            "Failed",
            "No validated ready marker. Review the partial result manually; no automatic retry.",
        )

    def step(self):
        """Process one explicitly queued request, or remain paused/idle."""
        if time.time() < self.pause_until:
            return False
        for folder in sorted((self.data / "requests").glob("*")):
            if not folder.is_dir() or not (folder / ".runner-queued").exists():
                continue
            if (folder / "results/ready.json").exists():
                write(
                    folder / ".runner-result",
                    {"state": "Finished", "reason": "Already finished; execution skipped."},
                )
                (folder / ".runner-queued").unlink(missing_ok=True)
                continue
            token = claim(folder, self.timeout)
            if not token:
                continue
            try:
                if not self.authenticated():
                    state, reason = (
                        "Failed",
                        "Sign in to Codex with ChatGPT before running. API-key authentication is refused.",
                    )
                else:
                    attempts = (
                        1 if read(folder / "request.json", {}).get("Mode") == "heygen-render" else 2
                    )
                    for attempt in range(attempts):
                        try:
                            state, reason = self.execute(folder, token)
                        except OSError:
                            state, reason = (
                                "Transient",
                                "Codex could not launch. Check the CLI installation.",
                            )
                        except (RuntimeError, subprocess.TimeoutExpired):
                            state, reason = (
                                "Failed",
                                "Execution or validation needs attention. Continue manually.",
                            )
                        if state != "Transient" or attempt == 1 or self.stop.wait(2):
                            break
                if state == "Usage limit":
                    self.pause_until = time.time() + self.cooldown
                    write(
                        self.data / ".runner-status",
                        {"pauseUntil": self.pause_until, "state": "Cooling down"},
                    )
                result = {
                    "state": state if state != "Transient" else "Failed",
                    "reason": reason,
                    "time": time.time(),
                }
                write(folder / ".runner-result", result)
                if result["state"] in ("Failed", "Usage limit"):
                    write(folder / ".runner-failed", result)
                (folder / ".runner-queued").unlink(missing_ok=True)
                self.log(result["state"] + ": " + reason)
                return True
            finally:
                release(folder, token)
        return False

    def run(self):
        """Hold a process-wide singleton claim and poll opted-in requests."""
        singleton = self.data / ".runner-instance"
        singleton.mkdir(parents=True, exist_ok=True)
        token = claim(singleton, self.timeout)
        if not token:
            raise RuntimeError("Another Codex runner is already active.")
        (self.data / ".runner-stop").unlink(missing_ok=True)
        try:
            while not self.stop.is_set() and not (self.data / ".runner-stop").exists():
                write(singleton / ".runner-heartbeat", {"time": time.time()})
                self.step()
                self.stop.wait(5)
        finally:
            release(singleton, token)


def main():
    """Start or request a graceful stop of the host runner."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cooldown", type=int, default=3600)
    parser.add_argument("--claim-timeout", type=int, default=180)
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if args.stop:
        write(args.data / ".runner-stop", {"time": time.time()})
        return
    runner = None
    try:
        runner = Runner(args.data, args.port, timeout=args.claim_timeout, cooldown=args.cooldown)
        runner.run()
    except KeyboardInterrupt:
        if runner:
            runner.stop.set()
    except RuntimeError as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
