"""Verify the existing Studio data and start its normal host-side Codex worker."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.codex_runner import alive, child_environment, command_prefix, read, write


def publish(phase, **details):
    """Write non-secret setup progress for verification."""
    write(ROOT / "data/local-ai-setup/host-status.json", {"phase": phase, **details})


def verify_app(port, backup):
    """Verify counts, local model availability and opaque key-file integrity."""
    state = None
    for _ in range(90):
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/state", timeout=10
            ) as response:
                state = json.load(response)
            break
        except (OSError, ValueError):
            time.sleep(2)
    if state is None:
        raise RuntimeError("Studio did not become available. Existing data has not been replaced.")
    summary = {
        "activities": len(state["projects"]),
        "loadedAudioKeys": len(state["keys"]),
        "localVoiceAvailable": bool(state.get("localVoice", {}).get("available")),
        "audioQueuePaused": state.get("queue", {}).get("paused"),
    }
    if backup:
        original = backup / "data/.secrets/audio-keys.json"
        current = ROOT / "data/.secrets/audio-keys.json"
        summary["savedAudioKeyFileUnchanged"] = (
            hashlib.sha256(original.read_bytes()).digest()
            == hashlib.sha256(current.read_bytes()).digest()
        )
        if not summary["savedAudioKeyFileUnchanged"]:
            raise RuntimeError(
                "The saved key file changed. A preserved backup exists; no keys were overwritten by this setup."
            )
    publish("application-verified", **summary)
    if summary["activities"] < 8 or summary["loadedAudioKeys"] < 16:
        raise RuntimeError(
            "Studio returned fewer Activities or keys than expected. Keep the data backup and check the mounted folder."
        )
    if not summary["localVoiceAvailable"]:
        raise RuntimeError(
            "Local voice packages/models are not ready. Review the build/download logs. Existing Gemini audio remains available."
        )
    print(
        "Verified: existing Activities and audio keys are available; local voice models are installed."
    )


def verify_models():
    """Transcribe an audition sample locally, without touching Activity recordings."""
    publish("checking-real-local-models")
    docker = os.environ.get("DOCKER_EXE", "docker")
    code = """
import json
from pathlib import Path
import core
from tools.voice_audition import SAMPLES
from audio_qa import transcribe,compare
folder=core.DATA/'voice-audition'
preferred=folder/'details-af_heart-0.95.wav'
file=preferred if preferred.exists() else next(folder.glob('details-*.wav'))
raw=file.read_bytes()
assert core.valid_wave(raw), 'The audition WAV is not valid PCM16 mono audio.'
heard=transcribe(raw,'small.en')
assert heard.strip(), 'The local transcriber returned no text.'
result={'voiceSample':file.name,'validKokoroWav':True,'whisperTranscriptionRan':True,'comparison':compare(SAMPLES['details'],heard,names=['Amelia'])}
(core.DATA/'local-ai-setup/model-selftest.json').write_text(json.dumps(result,indent=2))
print('Local Kokoro WAV and Whisper transcription verified. Text comparison is advisory.')
"""
    result = subprocess.run(
        [docker, "compose", "exec", "-T", "studio", "python", "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    (ROOT / "data/local-ai-setup/model-selftest.log").write_text(
        result.stdout + result.stderr, encoding="utf-8"
    )
    if result.returncode:
        raise RuntimeError(
            "Local model verification needs attention. Review data/local-ai-setup/model-selftest.log."
        )
    print(result.stdout.strip())


def configure_codex_path():
    """Find the desktop CLI after app updates, including outside Codex terminals."""
    executable = None
    location_file = ROOT / "tools/codex-cli-location.txt"
    try:
        saved = Path(location_file.read_text(encoding="utf-8").strip())
        if saved.name.lower() == "codex.exe" and saved.is_file():
            executable = str(saved)
    except OSError:
        pass
    executable = executable or shutil.which("codex")
    if not executable:
        apps = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
        try:
            candidates = list(apps.glob("OpenAI.Codex_*/app/resources/codex.exe"))
        except OSError:
            candidates = []
        candidates.sort(
            key=lambda p: tuple(int(n) for n in re.findall(r"\d+", p.parents[2].name)), reverse=True
        )
        executable = next((str(p) for p in candidates if p.is_file()), None)
    if not executable and os.name == "nt":
        # Windows may deny listing WindowsApps while allowing an installed app's
        # exact executable. Ask the package registry instead of listing it.
        powershell = (
            Path(os.environ.get("SystemRoot", r"C:\Windows"))
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        try:
            result = subprocess.run(
                [
                    str(powershell),
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "Get-AppxPackage -Name OpenAI.Codex | Select-Object -ExpandProperty InstallLocation",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for line in result.stdout.splitlines():
                candidate = Path(line.strip()) / "app/resources/codex.exe"
                if line.strip() and candidate.is_file():
                    executable = str(candidate)
                    break
        except (OSError, subprocess.TimeoutExpired):
            pass
    if executable:
        os.environ["PATH"] = str(Path(executable).parent) + os.pathsep + os.environ.get("PATH", "")
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")


def start_runner(port):
    """Use normal ChatGPT CLI sign-in; never inspect authentication files."""
    configure_codex_path()
    command = command_prefix()
    env = child_environment()
    check = subprocess.run(command + ["login", "status"], env=env, capture_output=True, text=True)
    if check.returncode != 0 or "chatgpt" not in (check.stdout + check.stderr).lower():
        publish("waiting-for-chatgpt-sign-in")
        print("Complete the normal ChatGPT sign-in in your browser. No API key is needed.")
        result = subprocess.run(command + ["-c", 'forced_login_method="chatgpt"', "login"], env=env)
        if result.returncode:
            raise RuntimeError(
                "ChatGPT sign-in was not completed. Studio data is safe; run Start Codex Runner.cmd again."
            )
        check = subprocess.run(
            command + ["login", "status"], env=env, capture_output=True, text=True
        )
        if check.returncode or "chatgpt" not in (check.stdout + check.stderr).lower():
            raise RuntimeError(
                "The CLI did not confirm ChatGPT sign-in. API-key authentication is not used."
            )
    claim = read(ROOT / "data/.runner-instance/.runner-claim", {})
    if alive(claim.get("ownerPid")):
        publish("runner-already-running", runnerPid=claim["ownerPid"])
        print("The Codex runner is already running.")
        return
    (ROOT / "data/.runner-stop").unlink(missing_ok=True)
    log_dir = ROOT / "data/local-ai-setup"
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "host-runner.log").open("ab") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                str(ROOT / "tools/codex_runner.py"),
                "--data",
                str(ROOT / "data"),
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    for _ in range(30):
        claim = read(ROOT / "data/.runner-instance/.runner-claim", {})
        if claim.get("ownerPid") == process.pid and alive(process.pid):
            publish("complete", runnerPid=process.pid, authentication="ChatGPT")
            print("Codex runner started. Only requests explicitly sent to the runner will run.")
            return
        if process.poll() is not None:
            break
        time.sleep(1)
    raise RuntimeError(
        "The runner did not stay active. Review data/local-ai-setup/host-runner.log."
    )


def main():
    """Run verification/setup without modifying any existing Activity or audio key."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--runner-only", action="store_true")
    args = parser.parse_args()
    try:
        if not args.runner_only:
            verify_app(args.port, args.backup)
            verify_models()
        start_runner(args.port)
    except Exception as error:
        publish("needs-attention", reason=str(error))
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
