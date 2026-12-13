"""Update installed app code while retaining the existing Docker AI runtime."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def docker_executable():
    if os.environ.get("DOCKER_EXE"):
        return os.environ["DOCKER_EXE"]
    found = shutil.which("docker")
    if found:
        return found
    for base, suffix in (
        ("LOCALAPPDATA", "Programs/DockerDesktop/resources/bin/docker.exe"),
        ("PROGRAMFILES", "Docker/Docker/resources/bin/docker.exe"),
    ):
        candidate = Path(os.environ.get(base, "")) / suffix
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("Open Docker Desktop and make its docker command available first.")


def command(docker, root, *args, capture=False):
    print("Docker: " + " ".join(args[:4]), flush=True)
    result = subprocess.run(
        [docker, *args],
        cwd=root,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else None


def installed_image(docker, root):
    containers = command(docker, root, "compose", "ps", "--all", "--quiet", "studio", capture=True)
    if containers:
        return command(
            docker,
            root,
            "inspect",
            "--format",
            "{{.Image}}",
            containers.splitlines()[0],
            capture=True,
        )
    return command(
        docker,
        root,
        "image",
        "inspect",
        "activity-studio-studio:latest",
        "--format",
        "{{.Id}}",
        capture=True,
    )


def local_runtime_check(docker, root, image):
    script = (
        "import importlib.util\n"
        "required = ('kokoro', 'faster_whisper', 'torch', 'PIL', 'reportlab', 'docx')\n"
        "missing = [name for name in required if importlib.util.find_spec(name) is None]\n"
        "assert not missing, 'Existing runtime is missing: ' + ', '.join(missing)\n"
        "print('Existing local AI dependencies verified; no installation needed.')\n"
    )
    command(
        docker,
        root,
        "run",
        "--rm",
        "--read-only",
        "--network",
        "none",
        "--entrypoint",
        "python",
        image,
        "-c",
        script,
    )


def overlay(base):
    if not re.fullmatch(r"activity-studio-update-base:[a-zA-Z0-9_.-]+", base):
        raise ValueError("Choose a safe local base-image tag.")
    health = json.dumps(
        [
            "python",
            "-c",
            "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=3).close()",
        ]
    )
    return (
        f"FROM {base}\n"
        "USER root\n"
        "WORKDIR /app\n"
        "COPY --chown=studio:studio *.py ./\n"
        "COPY --chown=studio:studio web ./web\n"
        "COPY --chown=studio:studio templates ./templates\n"
        "COPY --chown=studio:studio companion ./companion\n"
        "COPY --chown=studio:studio tools ./tools\n"
        "RUN rm -f /app/rise_publish.py /app/web/rise-publishing.js "
        "&& if [ ! -s /app/web/vendor/axe.min.js ]; then python tools/fetch_axe.py; fi\n"
        "USER studio\n"
        f"HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD {health}\n"
    )


def build_image(docker, root, source_image, stamp):
    base = "activity-studio-update-base:" + stamp
    candidate = "activity-studio-code-update:" + stamp
    command(docker, root, "image", "tag", source_image, base)
    with tempfile.TemporaryDirectory(prefix="studio-code-update-") as temporary:
        dockerfile = Path(temporary) / "Dockerfile"
        dockerfile.write_text(overlay(base), encoding="utf-8")
        command(
            docker,
            root,
            "build",
            "--pull=false",
            "--file",
            str(dockerfile),
            "--tag",
            candidate,
            str(root),
        )
    return candidate


MODEL_SCAN = """
import json
import os
import stat
from pathlib import Path

root = Path('/data/models')
records = {}
for directory, folders, files in os.walk(root, followlinks=False):
    for name in folders + files:
        path = Path(directory) / name
        info = path.lstat()
        key = path.relative_to(root).as_posix()
        if stat.S_ISLNK(info.st_mode):
            records[key] = ['link', os.readlink(path)]
        elif stat.S_ISREG(info.st_mode):
            records[key] = ['file', info.st_size, info.st_mtime_ns]
print(json.dumps(records, sort_keys=True))
"""


def model_records(docker, root):
    # Hugging Face caches can contain Linux links/reparse files that Windows
    # cannot stat (WinError 1920). Inspect the mounted cache in its native view.
    container = command(docker, root, "compose", "ps", "--quiet", "studio", capture=True)
    if not container:
        raise RuntimeError("Start the existing Studio container before checking its models.")
    records = json.loads(
        command(
            docker,
            root,
            "exec",
            container.splitlines()[0],
            "python",
            "-c",
            MODEL_SCAN,
            capture=True,
        )
    )
    if not isinstance(records, dict):
        raise RuntimeError("Docker returned an invalid model-cache record.")
    print(f"Recorded {len(records)} model-cache entries through Docker.", flush=True)
    return records


def verifier(root, port):
    spec = importlib.util.spec_from_file_location(
        "studio_update_preservation", root / "tools/verify_transfer_install.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = root
    module.DATA = root / "data"
    module.FOLDER = root / "data/local-ai-setup/code-update"
    module.BASE = f"http://127.0.0.1:{port}"
    return module


def update(root, docker, port=8765):
    root = Path(root).resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    if not (root / "compose.yaml").is_file() or not (root / "data/projects").is_dir():
        raise RuntimeError(
            "Run this from your existing Studio installation, keeping its data folder."
        )
    os.environ["ACTIVITY_HOST_DATA"] = str(root / "data")
    command(docker, root, "info", "--format", "{{.ServerVersion}}")
    image = installed_image(docker, root)
    local_runtime_check(docker, root, image)
    checks = verifier(root, port)
    state = checks.wait_for_studio()
    queue = state.get("queue", {})
    if queue.get("pending") and not queue.get("paused"):
        raise RuntimeError("Pause the audio queue before updating.")
    from tools.codex_runner import alive, read

    if any(
        alive(read(file, {}).get("ownerPid"))
        for file in (root / "data/requests").glob("*/.runner-claim")
    ):
        raise RuntimeError("Let the current Codex request finish before updating.")
    checks.capture()
    models = model_records(docker, root)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup = "activity-studio-before-code-update:" + stamp
    command(docker, root, "image", "tag", image, backup)
    candidate = build_image(docker, root, image, stamp)
    server = (root / "server.py").read_text(encoding="utf-8-sig")
    match = re.search(r"['\"]version['\"]\s*:\s*['\"](Web [0-9.]+)['\"]", server)
    if not match:
        raise RuntimeError(
            "The installed source has no recognizable version. The old container is kept."
        )
    switched = False
    try:
        command(docker, root, "image", "tag", candidate, "activity-studio-studio:latest")
        switched = True
        command(docker, root, "compose", "up", "-d", "--no-build", "studio")
        checks.verify(match[1])
        if model_records(docker, root) != models:
            raise RuntimeError(
                "Model files changed during the update; review background work before continuing."
            )
    except Exception:
        if switched:
            print(
                "Restoring the previous Docker image; data files are not rolled back.", flush=True
            )
            command(docker, root, "image", "tag", backup, "activity-studio-studio:latest")
            command(docker, root, "compose", "up", "-d", "--no-build", "studio")
        raise
    print("Code update complete. Existing AI runtime, models, activities and keys were kept.")
    print("Reload Studio with Ctrl+F5. Use Start Studio.cmd for normal starts.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--docker", default=None)
    parser.add_argument("--port", type=int, default=int(os.environ.get("STUDIO_PORT", "8765")))
    args = parser.parse_args()
    try:
        update(args.root, args.docker or docker_executable(), args.port)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print("Code update stopped: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
