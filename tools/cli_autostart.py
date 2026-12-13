"""Start the existing signed-in host CLI runner and enable per-user sign-in startup."""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from host_setup import start_runner


def install(port):
    if os.name != "nt":
        raise RuntimeError("Runner sign-in startup is supported by this Windows installer.")
    startup = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
    startup.mkdir(parents=True, exist_ok=True)
    command = f'"{sys.executable}" "{Path(__file__).resolve()}" --run --port {port}'
    # A VBS launcher hides only this background worker's console at sign-in.
    text = (
        'Set shell = CreateObject("WScript.Shell")\r\nshell.Run "'
        + command.replace('"', '""')
        + '", 0, False\r\n'
    )
    (startup / "Activity Studio Codex Runner.vbs").write_text(text, encoding="utf-16")
    print("Codex runner will start automatically when you sign in to Windows.", flush=True)
    start_runner(port)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.run:
            start_runner(args.port)
        else:
            install(args.port)
    except Exception as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
