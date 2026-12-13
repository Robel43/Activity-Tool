"""Generate learner HTML fixtures in isolated temporary storage for CI audits."""

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        os.environ["ACTIVITY_DATA"] = temporary
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import core
        import exporter

        p = core.parse_activity(json.dumps(core.schema_example()))
        pid = core.create_project(p)
        result = exporter.make_export(pid, True)
        source = core.project_dir(pid) / "exports" / result["token"]
        args.output.mkdir(parents=True, exist_ok=False)
        for name, dest in [("Interactive exercise", "exercise"), ("Lower Level", "story")]:
            shutil.copytree(source / name, args.output / dest)


if __name__ == "__main__":
    main()
