"""Start the existing Docker Desktop when the user launches Studio's installer."""

import os
import subprocess
import time
from pathlib import Path


def main():
    docker = os.environ.get("DOCKER_EXE", "docker")

    def ready():
        try:
            return (
                subprocess.run(
                    [docker, "info", "--format", "{{.ServerVersion}}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                ).returncode
                == 0
            )
        except (OSError, subprocess.TimeoutExpired):
            return False

    if ready():
        return
    locations = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/DockerDesktop/Docker Desktop.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Docker/Docker/Docker Desktop.exe",
    ]
    desktop = next((p for p in locations if p.is_file()), None)
    if desktop is None:
        raise RuntimeError("Start Docker Desktop, then run Install UI 1.cmd again.")
    print(
        "Starting the existing Docker Desktop. No models or dependencies are downloaded.",
        flush=True,
    )
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    subprocess.Popen(
        [str(desktop)],
        startupinfo=startup,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        if ready():
            return
        time.sleep(3)
    raise RuntimeError(
        "Docker Desktop is not ready. Open it to check its status, then run the installer again."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(str(error), flush=True)
        raise SystemExit(1)
