"""Build a complete second-PC folder from the installed app, image and models."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {
    "release-backups",
    ".rise-runtime",
    "data",
    ".git",
    ".env",
    ".secrets",
    "__pycache__",
    "node_modules",
    "Second PC Package",
}
SECRET_NAMES = {"token", "stored_tokens", "credentials", "auth.json", "codex-cli-location.txt"}


MODEL_SCAN = """from pathlib import Path
import os,json
root=Path('/data/models').resolve()
assert (root/'kokoro/kokoro-v1_0.pth').is_file() and list((root/'kokoro/voices').glob('af_*.pt')), 'Kokoro models are missing'
assert (root/'whisper').is_dir(), 'Transcription models are missing'
paths=[]
for directory,dirs,names in os.walk(root):
 dirs[:]=[d for d in dirs if d not in ('.secrets','.locks')]
 for name in names:
  if name.casefold() in ('token','stored_tokens','credentials','auth.json'):continue
  path=Path(directory)/name
  if not path.is_file():continue
  assert path.resolve().is_relative_to(root), 'External model link'
  paths.append(path)
"""


def record_file(file, package, files):
    h = hashlib.sha256()
    with file.open("rb") as source:
        for chunk in iter(lambda: source.read(1024**2), b""):
            h.update(chunk)
    files[file.relative_to(package).as_posix()] = {
        "size": file.stat().st_size,
        "sha256": h.hexdigest(),
    }


def copy_file(source, target, package, files):
    target.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with source.open("rb") as src, target.open("wb") as dest:
        for chunk in iter(lambda: src.read(1024**2), b""):
            dest.write(chunk)
            h.update(chunk)
    files[target.relative_to(package).as_posix()] = {
        "size": target.stat().st_size,
        "sha256": h.hexdigest(),
    }


def build(destination, docker):
    destination = destination.resolve()
    if destination.exists():
        destination = destination.with_name(destination.name + "-" + time.strftime("%Y%m%d-%H%M%S"))
    if destination.is_relative_to(ROOT.resolve()):
        raise RuntimeError("Put the installer outside the application directory.")
    info = subprocess.run(
        [
            docker,
            "compose",
            "exec",
            "-T",
            "studio",
            "python",
            "-c",
            MODEL_SCAN
            + "\nprint(json.dumps({'count':len(paths),'bytes':sum(p.stat().st_size for p in paths)}))",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    model_info = json.loads(info.stdout)
    model_bytes = model_info["bytes"]
    probe = destination.parent
    while not probe.exists():
        probe = probe.parent
    image_info = subprocess.run(
        [docker, "image", "inspect", "activity-studio-studio:latest", "--format", "{{.Size}}"],
        capture_output=True,
        text=True,
        check=True,
    )
    required = model_bytes + int(image_info.stdout.strip()) + 1024**3
    if shutil.disk_usage(probe).free < required:
        raise RuntimeError(
            f"The package needs about {required/1024**3:.1f} GB free in its destination folder."
        )
    destination.mkdir(parents=True)
    files = {}
    app = destination / "app"
    print("Copying the complete app (without projects, keys or sign-ins)...", flush=True)
    for directory, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            file = Path(directory) / name
            rel = file.relative_to(ROOT)
            if (
                file.name.casefold() in SECRET_NAMES
                or file.name.startswith(".env")
                or file.suffix.lower() in (".zip", ".log", ".pyc", ".tar")
            ):
                continue
            if not file.resolve().is_relative_to(ROOT.resolve()):
                raise RuntimeError("An application file links outside the installation.")
            copy_file(file, app / rel, destination, files)
    print("Saving ordinary copies of every installed model through Docker...", flush=True)
    models_tar = destination / "runtime/models.tar"
    models_tar.parent.mkdir(parents=True)
    with models_tar.open("wb") as target:
        subprocess.run(
            [
                docker,
                "compose",
                "exec",
                "-T",
                "studio",
                "python",
                "-c",
                MODEL_SCAN
                + "\nimport tarfile,sys\nwith tarfile.open(fileobj=sys.stdout.buffer,mode='w|',dereference=True) as archive:\n for path in paths:archive.add(path,arcname=path.relative_to(root).as_posix(),recursive=False)",
            ],
            cwd=ROOT,
            stdout=target,
            check=True,
        )
    record_file(models_tar, destination, files)
    model_count = model_info["count"]
    settings = ROOT / "data/settings.json"
    if settings.is_file():
        public = {
            "model",
            "voice",
            "style",
            "delay",
            "failover",
            "engine",
            "kokoroVoice",
            "kokoroSpeed",
            "whisperModel",
            "qaThreshold",
            "autoPrepareImages",
            "autoQueueAudio",
            "autoDraftExport",
        }
        prefs = {k: v for k, v in json.loads(settings.read_text()).items() if k in public}
        target = app / "installation-defaults.json"
        target.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
        files[target.relative_to(destination).as_posix()] = {
            "size": target.stat().st_size,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        }
    runtime = destination / "runtime/activity-studio-image.tar"
    runtime.parent.mkdir(exist_ok=True)
    print("Saving the complete AI runtime. This may take several minutes...", flush=True)
    subprocess.run(
        [
            docker,
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "python",
            "activity-studio-studio:latest",
            "-c",
            "from pathlib import Path; assert Path('/app/project_transfer.py').is_file(); assert 'Web 1.22' in Path('/app/server.py').read_text()",
        ],
        check=True,
    )
    subprocess.run(
        [docker, "image", "tag", "activity-studio-studio:latest", "activity-studio-portable:1.22"],
        check=True,
    )
    subprocess.run(
        [docker, "save", "--output", str(runtime), "activity-studio-portable:1.22"], check=True
    )
    record_file(runtime, destination, files)
    wrappers = {"SETUP.cmd": "", "START.cmd": " -StartOnly"}
    for name, flag in wrappers.items():
        (destination / name).write_bytes(
            (
                '@echo off\r\ncd /d "%~dp0"\r\npowershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\\tools\\setup_second_pc.ps1"'
                + flag
                + "\r\nif errorlevel 1 pause\r\n"
            ).encode()
        )
    (destination / "READ ME.txt").write_text(
        "ACTIVITY STUDIO - SECOND PC\n\n1. Copy this entire folder to a permanent folder on the other Windows PC.\n2. Double-click SETUP.cmd. Follow Windows prerequisite and ChatGPT sign-in prompts.\n3. Use START.cmd afterwards.\n\nAll app features, the local AI runtime and installed models are included. No model downloads or Python package rebuilds are needed. Docker Desktop, host Python and the official Codex CLI are installed if missing; their first installation needs internet and may need a restart. Run SETUP.cmd again after restarting.\n\nUse Transfer activities to download .studio.zip files on one PC and import them on the other. Unfinished projects are supported. Running jobs and account credentials do not move. Settings and keys saved on each PC stay in app/data. Keep that folder.\n",
        encoding="utf-8",
    )
    (destination / "package-manifest.json").write_text(
        json.dumps({"Version": "1.22", "files": files, "modelFiles": model_count}, indent=2),
        encoding="utf-8",
    )
    result = {
        "folder": str(destination),
        "files": len(files),
        "modelFiles": model_count,
        "bytes": sum(f["size"] for f in files.values()),
    }
    report = ROOT / "data/local-ai-setup/second-pc-package.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Ready: " + str(destination), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", type=Path, default=Path.home() / "Downloads/Activity Studio Second PC"
    )
    parser.add_argument("--docker", default=os.environ.get("DOCKER_EXE", "docker"))
    args = parser.parse_args()
    try:
        build(args.output, args.docker)
    except Exception as error:
        print("Package needs attention: " + str(error), flush=True)
        raise SystemExit(1)
