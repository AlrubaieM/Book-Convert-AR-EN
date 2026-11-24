"""One Tesseract pass per page that returns word boxes in PDF page coordinates.

Used to check native text (agreement score), to learn glyph maps by vote, and to
replace single unreadable lines. Results are cached by page content, model and
settings, so a re-run does not OCR the same page again.
"""

from __future__ import annotations

import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import subprocess
import unicodedata as ud

from PIL import Image, ImageOps
import pymupdf

DPI = 300
BORDER = 12
CACHE_VERSION = 2


def _cache_key(identity: str, settings: dict, model: str, psm: int, clip) -> str:
    blob = json.dumps([CACHE_VERSION, identity, settings.get("tools", {}).get("tesseract", {}).get("path"),
                       settings.get("tessdata"), model, psm, DPI, list(clip) if clip else None], sort_keys=True)
    return sha256(blob.encode()).hexdigest()


def read_words(page: pymupdf.Page, settings: dict, cache_dir: Path | None = None, *, identity: str | None = None,
               model: str = "ara", psm: int = 3, clip=None, timeout: int = 300) -> dict:
    """Return {'words': [{text, conf, bbox, line}], 'ink': float, 'error': str|None}.

    ``identity`` (source SHA-256 plus page number) enables the on-disk cache.
    """
    region = (pymupdf.Rect(clip) & page.rect) if clip is not None else page.rect
    cached = None
    if cache_dir is not None and identity:
        key = _cache_key(identity + (f":rot{page.rotation}" if page.rotation else ""), settings, model, psm,
                         list(region) if clip is not None else None)
        cached = cache_dir / f"{key}.json"
    if cached is not None and cached.is_file():
        return json.loads(cached.read_text(encoding="utf-8"))
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False, clip=region)
    image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    ink = sum(image.histogram()[:225]) / max(pix.width * pix.height, 1)
    result = {"words": [], "ink": ink, "error": None, "model": model, "psm": psm}
    if ink == 0:
        return result
    executable = settings["tools"]["tesseract"]["path"]
    padded = ImageOps.expand(image, border=BORDER, fill=255)
    buffer = StringIO()
    try:
        png = BytesIO()
        padded.save(png, format="PNG", dpi=(DPI, DPI))
        process = subprocess.run(
            [executable, "stdin", "stdout", "--tessdata-dir", settings["tessdata"], "-l", model, "--oem", "1",
             "--psm", str(psm), "--dpi", str(DPI), "-c", "preserve_interword_spaces=1", "tsv"],
            input=png.getvalue(), capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        result["error"] = f"Tesseract timed out after {timeout} s"
        return result
    except OSError as exc:
        result["error"] = f"Tesseract could not start: {exc}"
        return result
    if process.returncode:
        result["error"] = "Tesseract failed: " + process.stderr.decode("utf-8", "replace")[-300:]
        return result
    buffer.write(process.stdout.decode("utf-8", "replace"))
    scale = 72 / DPI
    for row in csv.DictReader(StringIO(buffer.getvalue()), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        bbox = pymupdf.Rect(region.x0 + (x - BORDER) * scale, region.y0 + (y - BORDER) * scale,
                            region.x0 + (x + w - BORDER) * scale, region.y0 + (y + h - BORDER) * scale)
        if page.rotation:
            # The render is in rotated (display) space; the readers' glyph boxes are unrotated.
            bbox = (bbox * page.derotation_matrix).normalize()
        result["words"].append({
            "text": ud.normalize("NFC", row["text"].strip()),
            "conf": float(row["conf"]),
            "bbox": [bbox.x0, bbox.y0, bbox.x1, bbox.y1],
            "line": [int(row[k]) for k in ("block_num", "par_num", "line_num")],
        })
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8", newline="\n")
    return result


def words_in_box(words: list[dict], box, *, min_overlap: float = 0.5) -> list[dict]:
    """OCR words whose area lies mostly inside ``box``, in right-to-left reading order."""
    x0, y0, x1, y1 = box
    chosen = []
    for word in words:
        a0, b0, a1, b1 = word["bbox"]
        area = max(a1 - a0, 0.01) * max(b1 - b0, 0.01)
        inter = max(0.0, min(x1, a1) - max(x0, a0)) * max(0.0, min(y1, b1) - max(y0, b0))
        if inter / area >= min_overlap:
            chosen.append(word)
    return sorted(chosen, key=lambda w: (w["line"], -w["bbox"][2]))
