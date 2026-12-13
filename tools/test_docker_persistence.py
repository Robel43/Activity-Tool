"""CI-only isolated Docker health/mode/restart test using a synthetic key."""

import json
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def docker(*args):
    return subprocess.check_output(["docker", *args], cwd=ROOT, text=True).strip()


def main():
    token = uuid.uuid4().hex[:12]
    container = "studio-ci-" + token
    volume = "studio-ci-data-" + token
    image = "activity-studio-ci:" + token
    created = False
    try:
        subprocess.run(["docker", "build", "-t", image, "."], cwd=ROOT, check=True)
        docker("volume", "create", volume)
        docker(
            "run",
            "--detach",
            "--name",
            container,
            "--read-only",
            "--tmpfs",
            "/tmp:mode=1777",
            "-p",
            "127.0.0.1::8765",
            "--volume",
            volume + ":/data",
            image,
        )
        created = True
        port = docker("port", container, "8765/tcp").rsplit(":", 1)[-1]
        base = "http://127.0.0.1:" + port

        def ready():
            deadline = time.monotonic() + 100
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(base + "/healthz", timeout=3) as response:
                        if json.load(response)["status"] == "ok":
                            return
                except OSError:
                    pass
                time.sleep(1)
            print(docker("logs", "--tail", "80", container))
            print(docker("inspect", "--format", "{{json .State}}", container))
            raise RuntimeError("Container did not become healthy at " + base)

        ready()
        raw = json.dumps({"text": "synthetic-ci-key-1234"}).encode()
        request = urllib.request.Request(
            base + "/api/keys",
            data=raw,
            headers={"Content-Type": "application/json", "X-Requested-With": "ActivityStudio"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            assert len(json.load(response)["keys"]) == 1
        docker("restart", container)
        # Docker may allocate a different host port for an ephemeral binding
        # when a container restarts. The data volume is the invariant here.
        port = docker("port", container, "8765/tcp").rsplit(":", 1)[-1]
        base = "http://127.0.0.1:" + port
        ready()
        with urllib.request.urlopen(base + "/api/state", timeout=15) as response:
            state = json.load(response)
            assert len(state["keys"]) == 1 and state["keys"][0]["suffix"] == "1234"
        docker(
            "exec",
            container,
            "python",
            "-c",
            "from pathlib import Path; p=Path('/data/.secrets/audio-keys.json'); assert p.stat().st_mode & 0o777 == 0o600; assert p.parent.stat().st_mode & 0o777 == 0o700",
        )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if docker("inspect", "--format", "{{.State.Health.Status}}", container) == "healthy":
                break
            time.sleep(2)
        else:
            raise RuntimeError("Docker HEALTHCHECK did not become healthy")
        from code_only_update import MODEL_SCAN, build_image

        docker(
            "exec",
            container,
            "python",
            "-c",
            "from pathlib import Path; p=Path('/data/models/update-fixture'); "
            "p.mkdir(parents=True); (p/'blob').write_bytes(b'model'); "
            "(p/'snapshot').symlink_to('blob'); (p/'missing').symlink_to('absent')",
        )
        model_before = json.loads(docker("exec", container, "python", "-c", MODEL_SCAN))

        candidate = build_image("docker", ROOT, image, token)
        dependency_check = "import importlib.metadata as m; print(m.version('Pillow'))"
        before = docker(
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "python",
            image,
            "-c",
            dependency_check,
        )
        after = docker(
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "python",
            candidate,
            "-c",
            dependency_check,
        )
        assert before == after, "The code-only update changed an installed dependency"
        docker("rm", "--force", container)
        created = False
        docker(
            "run",
            "--detach",
            "--name",
            container,
            "--read-only",
            "--tmpfs",
            "/tmp:mode=1777",
            "-p",
            "127.0.0.1::8765",
            "--volume",
            volume + ":/data",
            candidate,
        )
        created = True
        port = docker("port", container, "8765/tcp").rsplit(":", 1)[-1]
        base = "http://127.0.0.1:" + port
        ready()
        with urllib.request.urlopen(base + "/api/state", timeout=15) as response:
            assert json.load(response)["keys"][0]["suffix"] == "1234"
        model_after = json.loads(docker("exec", container, "python", "-c", MODEL_SCAN))
        assert model_before == model_after, "The model cache changed during the code-only update"
        assert model_after["update-fixture/missing"] == ["link", "absent"]
        print("Docker-native model checks preserved regular files and Linux cache links.")
        print(
            "Code-only overlay preserved the installed dependency and saved key without an AI rebuild."
        )
        print("Docker health check, secret modes and synthetic-key restart persistence passed.")
    finally:
        if created:
            subprocess.run(["docker", "rm", "--force", container], check=False)
        subprocess.run(["docker", "volume", "rm", volume], check=False)


if __name__ == "__main__":
    main()
