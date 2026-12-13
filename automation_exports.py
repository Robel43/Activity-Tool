"""Recoverable, title-named automatic draft exports with durable receipts."""

import re
import zipfile
from pathlib import Path


def generate(pid, version):
    """Reuse one reserved export token across crashes and repeated calls."""
    import core
    import exporter

    if not re.fullmatch("[A-Fa-f0-9]{64}", version):
        raise core.UserError("The automatic export version is invalid.")
    root = core.project_dir(pid)
    receipt = root / "exports/.automatic" / (version.lower() + ".json")
    with core.LOCK:
        if receipt.exists():
            saved = core.read_json(receipt)
        else:
            title = core.read_json(root / "activity.json")["Title"]
            token = exporter.export_name(root, title)
            (root / "exports" / token).mkdir(parents=True, exist_ok=True)
            saved = {"token": token, "version": version}
            core.atomic(receipt, saved)
        archive = root / "exports" / (saved["token"] + ".zip")
        if archive.exists():
            try:
                with zipfile.ZipFile(archive) as z:
                    if z.testzip() is None and z.read("CHECKS.txt").decode("utf-8").startswith(
                        "DRAFT"
                    ):
                        from urllib.parse import quote

                        token = saved["token"]
                        result = saved.get("result") or {
                            "token": token,
                            "draft": True,
                            "url": f"/files/{pid}/exports/{quote(token, safe='')}.zip",
                            "folder": f"/files/{pid}/exports/{quote(token, safe='')}/",
                            "files": [
                                n
                                for n in z.namelist()
                                if n.endswith(("index.html", "Worksheet.pdf", "Activity.docx"))
                            ],
                        }
                        core.atomic(receipt, {**saved, "result": result})
                        return result
            except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                pass
    result = exporter.make_export(pid, draft=True, _reserved_token=saved["token"])
    with core.LOCK:
        core.atomic(receipt, {**saved, "result": result})
    return result
