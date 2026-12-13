"""Small delivery images; original project assets remain untouched."""

import hashlib
import io
import os
import threading
import uuid
from pathlib import Path

from PIL import Image, ImageOps

MAX_EDGE = 1280
JPEG_QUALITY = 82
POLICY = f"balanced-{MAX_EDGE}-{JPEG_QUALITY}-v1"
_LOCK = threading.RLock()


def optimize(raw):
    with Image.open(io.BytesIO(raw)) as source:
        original_format = source.format
        orientation = source.getexif().get(274, 1)
        image = ImageOps.exif_transpose(source)
        image.load()
        original_size = image.size
        image.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
        if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
            rgba = image.convert("RGBA")
            transparent = rgba.getchannel("A").getextrema()[0] < 255
            rgb = Image.new("RGB", image.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
        else:
            transparent = False
            rgb = image.convert("RGB")
        jpeg = io.BytesIO()
        rgb.save(jpeg, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True, subsampling=2)
        choices = [] if transparent else [(".jpg", jpeg.getvalue())]
        if original_format == "PNG" or transparent:
            png = io.BytesIO()
            image.save(png, "PNG", optimize=True)
            choices.append((".png", png.getvalue()))
        if (
            original_size == image.size
            and orientation == 1
            and (original_format in ("PNG", "JPEG"))
        ):
            choices.append((".png" if original_format == "PNG" else ".jpg", raw))
        suffix, data = min(choices, key=lambda item: len(item[1]))
        return {
            "suffix": suffix,
            "data": data,
            "width": image.width,
            "height": image.height,
            "originalBytes": len(raw),
            "optimizedBytes": len(data),
        }


def image_path(root, number):
    folder = Path(root) / "images"
    return next(
        (
            folder / f"scene_{number}{ext}"
            for ext in (".jpg", ".png")
            if (folder / f"scene_{number}{ext}").is_file()
        ),
        folder / f"scene_{number}.png",
    )


def cached_image(root, number):
    source = Path(root) / "images" / f"scene_{number}.png"
    raw = source.read_bytes()
    key = hashlib.sha256(raw + POLICY.encode()).hexdigest()[:24]
    folder = Path(root) / ".image-cache"
    with _LOCK:
        for suffix in (".jpg", ".png"):
            file = folder / f"scene_{number}-{key}{suffix}"
            if file.is_file():
                return file
        result = optimize(raw)
        folder.mkdir(exist_ok=True)
        file = folder / f"scene_{number}-{key}{result['suffix']}"
        temp = file.with_name(file.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            temp.write_bytes(result["data"])
            os.replace(temp, file)
        finally:
            temp.unlink(missing_ok=True)
        return file


def preview_manifest(root, count):
    return [
        (
            f"scene_{n}" + cached_image(root, n).suffix
            if (Path(root) / "images" / f"scene_{n}.png").is_file()
            else f"scene_{n}.png"
        )
        for n in range(1, count + 1)
    ]


def optimize_export(root, project):
    """Only modifies the frozen export copy, never the saved Activity."""
    report = {
        "count": 0,
        "originalBytes": 0,
        "optimizedBytes": 0,
        "savedPercent": 0,
        "maxEdge": MAX_EDGE,
    }
    for n, scene in enumerate(project["Scenes"], 1):
        source = image_path(root, n)
        if not source.is_file():
            continue
        result = optimize(source.read_bytes())
        dest = source.with_suffix(result["suffix"])
        dest.write_bytes(result["data"])
        if source != dest:
            source.unlink()
        scene["ImageFile"] = dest.name
        report["count"] += 1
        report["originalBytes"] += result["originalBytes"]
        report["optimizedBytes"] += result["optimizedBytes"]
    if report["originalBytes"]:
        report["savedPercent"] = round(
            (1 - report["optimizedBytes"] / report["originalBytes"]) * 100, 1
        )
    return report
