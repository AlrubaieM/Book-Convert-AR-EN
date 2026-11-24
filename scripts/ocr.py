"""Independent local image reading. OCR output always requires visual review."""

from collections import defaultdict
import csv
from difflib import SequenceMatcher
from io import StringIO
from pathlib import Path
import re
import subprocess
import unicodedata as ud

from PIL import Image, ImageOps
import pymupdf
import regex


MODELS = ("ara", "script/Arabic")


def normalize_ocr(text: str) -> str:
    """Apply presentation-form, mark-removal and unambiguous look-alike rules."""
    text = "".join(ud.normalize("NFKC", c) if (0xFB50 <= ord(c) <= 0xFDFF
                   or 0xFE70 <= ord(c) <= 0xFEFC)
                   and not (0xFDF0 <= ord(c) <= 0xFDFC and ord(c) != 0xFDF2)
                   else c for c in text)
    text = "".join(c for c in text if not ud.category(c).startswith("M"))
    text = text.replace("ک", "ك").replace("ھ", "ه")
    text = re.sub("ی(?=[\u0621-\u063a\u0641-\u064a\u0671ی])", "ي", text)
    text=text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹','01234567890123456789'))
    text=re.sub('[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]','',text)
    text=re.sub(r'([ء-غف-ي])(?:ـ(?: +(?=ـ))?)+(?=[ء-غف-ي])',r'\1',text)
    return ud.normalize("NFC", text)


def _letters(text):
    return "".join(c for c in normalize_ocr(text) if ud.category(c).startswith("L"))


def uncertainty_items(words: list[dict], readers: dict[str, str]) -> list[dict]:
    """Keep each suspect occurrence, including otherwise agreed sensitive text."""
    issues = []
    for word in words:
        text = word["text"]
        context = {k: word[k] for k in ("model", "bbox", "line") if k in word}
        for pattern, kind in ((r"\d+", "ocr-digit"), (r"[,،]", "ocr-comma"),
                              (r"ء(?=\W|$)", "ocr-final-hamza")):
            for match in re.finditer(pattern, text):
                issues.append({"kind": kind, "text": match.group(), "word": text,
                               "offset": match.start(), "status": "open", **context})
        if word["confidence"] < 80:
            issues.append({"kind": "ocr-low-confidence", "text": text,
                           "confidence": word["confidence"], "status": "open", **context})
        # Final Persian yeh and other unfamiliar Arabic letters need a visual decision.
        unfamiliar = any(ud.category(c) == "Lo" and regex.fullmatch(r"\p{Script=Arabic}", c)
                         and not (0x0621 <= ord(c) <= 0x063A or 0x0641 <= ord(c) <= 0x064A
                                  or ord(c) == 0x0671 or 0xFDF0 <= ord(c) <= 0xFDFC)
                         for c in text)
        if unfamiliar or re.search("ى(?=[\u0621-\u063a\u0641-\u064a\u0671ی])", text):
            issues.append({"kind": "ocr-look-alike", "text": text, "status": "open", **context})
    a, b = (normalize_ocr(readers.get(model, "")) for model in MODELS)
    # Compare full tokens too: a letters-only key must not conceal missing punctuation/digits.
    left, right = a.split(), b.split()
    for tag, i, j, k, l in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if tag != "equal":
            issues.append({"kind": "ocr-disagreement", "ara": " ".join(left[i:j]),
                           "script/Arabic": " ".join(right[k:l]),
                           "ara_word_range": [i, j], "script_word_range": [k, l],
                           "letters_agree": _letters(" ".join(left[i:j])) == _letters(" ".join(right[k:l])),
                           "status": "open"})
    return issues


def _read_tsv(raw, model, origin, border, dpi):
    words, grouped = [], defaultdict(list)
    for row in csv.DictReader(StringIO(raw), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] != "5" or not row.get("text", "").strip():
            continue
        x, y, w, h = (int(row[key]) for key in ("left", "top", "width", "height"))
        scale = 72 / dpi
        box = [origin[0] + (x - border) * scale, origin[1] + (y - border) * scale,
               origin[0] + (x + w - border) * scale, origin[1] + (y + h - border) * scale]
        key = tuple(int(row[k]) for k in ("block_num", "par_num", "line_num"))
        word = {"model": model, "text": normalize_ocr(row["text"]),
                "confidence": float(row["conf"]), "bbox": box, "line": list(key)}
        words.append(word)
        grouped[key].append(word)
    lines = [{"model": model, "id": list(key), "text": " ".join(w["text"] for w in items),
              "bbox": [min(w["bbox"][0] for w in items), min(w["bbox"][1] for w in items),
                       max(w["bbox"][2] for w in items), max(w["bbox"][3] for w in items)]}
             for key, items in grouped.items()]
    return words, lines


def _unread_bands(image, words, region, model, dpi):
    """Agreement cannot account for ink which both recognizers silently omit."""
    occupied = []
    for y in range(image.height):
        histogram = image.crop((0, y, image.width, y + 1)).histogram()
        if sum(histogram[:225]) >= 4:
            occupied.append(y)
    bands = []
    for y in occupied:
        if bands and y - bands[-1][1] <= 4:
            bands[-1][1] = y
        else:
            bands.append([y, y])
    issues = []
    for top, bottom in bands:
        y0, y1 = region.y0 + top * 72 / dpi, region.y0 + (bottom + 1) * 72 / dpi
        if not any(w["bbox"][1] - 2 <= y1 and w["bbox"][3] + 2 >= y0 for w in words):
            issues.append({"kind": "ocr-unread-ink-band", "model": model,
                           "bbox": [region.x0, y0, region.x1, y1], "status": "open"})
    return issues


def ocr_page(page: pymupdf.Page, output_dir: Path, preflight: dict, clip=None, *, psm=6) -> dict:
    """Render a page/region and run the installed independent Arabic models.

    Bboxes use the rendered page coordinate frame (page rotation included).
    The caller supplies a distinct output_dir for each region of a page.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    region = pymupdf.Rect(clip) & page.rect if clip is not None else page.rect
    if region.is_empty or region.is_infinite:
        raise ValueError("OCR clip must intersect the page")
    dpi, border = 300, 12
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False, clip=region)
    image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    histogram = image.histogram()
    ink_fraction = sum(histogram[:225]) / (pix.width * pix.height)
    render = output_dir / f"page-{page.number + 1:04d}.png"
    ImageOps.expand(image, border=border, fill=255).save(render, dpi=(dpi, dpi))
    result = {"text": "", "readers": {}, "words": [], "lines": [], "issues": [],
              "render": str(render), "blank": ink_fraction == 0,
              "ink_fraction": ink_fraction, "dpi": dpi, "clip": list(region)}
    if result["blank"]:
        return result
    executable = Path(preflight.get("tools", {}).get("tesseract", {}).get("path", ""))
    tessdata = Path(preflight.get("tessdata", ""))
    if not executable.is_file() or not tessdata.is_dir():
        raise RuntimeError("OCR needs preflight tools.tesseract.path and tessdata")
    for model in MODELS:
        if not (tessdata / (model + ".traineddata")).is_file():
            raise RuntimeError(f"Required installed OCR model missing: {model}")
        output = output_dir / f"page-{page.number + 1:04d}-{model.replace('/', '-') }"
        command = [str(executable), str(render), str(output), "--tessdata-dir", str(tessdata),
                   "-l", model, "--oem", "1", "--psm", str(psm), "--dpi", str(dpi),
                   "-c", "preserve_interword_spaces=1", "txt", "tsv"]
        try:
            process = subprocess.run(command, capture_output=True, timeout=180, check=False)
        except subprocess.TimeoutExpired:
            # A slow page must not abort the whole book: record it and continue without this model.
            result["readers"][model] = ""
            result["issues"].append({"kind": "ocr-timeout", "model": model, "seconds": 180, "status": "open"})
            continue
        if process.returncode:
            raise RuntimeError(f"Tesseract {model} failed: {process.stderr.decode('utf-8', errors='replace')}")
        raw_text=output.with_suffix(".txt").read_text(encoding="utf-8")
        text = normalize_ocr(raw_text).strip()
        counts=result.setdefault('normalization_counts',{'marks_removed':0,'digits_folded':0})
        counts['marks_removed']+=sum(ud.category(c).startswith('M') for c in raw_text)
        counts['digits_folded']+=sum('\u0660'<=c<='\u0669' or '\u06f0'<=c<='\u06f9' for c in raw_text)
        words, lines = _read_tsv(output.with_suffix(".tsv").read_text(encoding="utf-8"),
                                 model, region.tl, border, dpi)
        result["readers"][model] = text
        result["words"].extend(words)
        result["lines"].extend(lines)
        result["issues"].extend(_unread_bands(image, words, region, model, dpi))
        if not text:
            result["issues"].append({"kind": "ocr-missing-text", "model": model,
                                      "ink_fraction": ink_fraction, "status": "open"})
    result["text"] = result["readers"]["ara"]
    result["issues"].extend(uncertainty_items(result["words"], result["readers"]))
    for item in result["issues"]:
        item.update({"page": page.number + 1, "render": str(render)})
    return result
