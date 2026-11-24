"""Read an Arabic PDF into the book model used by render.py (route C, hybrid).

Order of work, page by page and line by line:
  1. native text: the primary reader; only pages that use a font it cannot resolve
     fall back to the second reader (never the whole book);
  2. curated glyph profiles (config/glyph-profiles.yaml);
  3. one OCR word pass per selected page;
  4. glyph readings learned from OCR votes, applied book-wide;
  5. impossible diacritics removed;
  6. a line that is still unreadable is replaced by the OCR words inside its box and
     marked as OCR; scanned or text-less pages are read by OCR and marked as OCR;
  7. tables, columns and image text (layout.enrich), then headings, footnotes, page
     furniture and printed folios (structure.assemble from the strict v17 route).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
import statistics
import time
import unicodedata as ud

import pymupdf

import booktools
import glyphvote
import ocrwords
import textfix
from layout import enrich
from ocr import normalize_ocr
from primaryreader import read_pdf as read_primary
from scanlayer import invisible_scan_pages
from secondreader import read_pdf as read_second
from structure import assemble, key as structure_key

from mdtext import OCR_CLOSE, OCR_OPEN

ROOT = Path(__file__).resolve().parents[1]
FONT_ERROR = re.compile(r"Unresolved font glyph identity on page (\d+), font (\S+?), CID")
GAP = "⟦?⟧"


def log(message: str) -> None:
    print(message, flush=True)


def _font_pages(doc: pymupdf.Document, font: str) -> set[int]:
    short = font.split("+")[-1]
    return {page.number + 1 for page in doc
            if any(entry[3].split("+")[-1] == short for entry in page.get_fonts(full=True))}


def read_native(path: Path, doc: pymupdf.Document, reader: str = "auto") -> tuple[list[dict], list[dict], dict]:
    """Cached wrapper: reader output depends only on the PDF bytes, the reader code and the mode."""
    import pickle
    from hashlib import sha256

    import importlib.metadata as meta

    code = sha256(b"read_native v1")  # bump when _read_native changes
    for name in ("primaryreader.py", "secondreader.py", "paintcoverage.py"):
        module = Path(__file__).parent / name
        if module.is_file():
            code.update(module.read_bytes())
    for package in ("pymupdf", "pdfplumber", "pdfminer.six", "fonttools"):
        try:
            code.update(f"{package}={meta.version(package)}".encode())
        except meta.PackageNotFoundError:
            pass
    cache = ROOT / "work" / "cache" / "readers" / f"{_sha(path)}-{reader}-{code.hexdigest()[:16]}.pickle"
    if cache.is_file():
        return pickle.loads(cache.read_bytes())
    result = _read_native(path, doc, reader)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(result, protocol=pickle.HIGHEST_PROTOCOL))
    return result


def _read_native(path: Path, doc: pymupdf.Document, reader: str = "auto") -> tuple[list[dict], list[dict], dict]:
    """Return (pages, reader issues, provenance) with each page tagged by the reader that produced it."""
    count = len(doc)
    second_pages: set[int] = set(range(1, count + 1)) if reader == "second" else set()
    failed: list[dict] = []
    primary = None
    if reader != "second":
        while True:
            settings = {"pages": {n: {"force_ocr": True} for n in sorted(second_pages)}}
            try:
                primary = read_primary(path, {"settings": settings})
                break
            except ValueError as exc:
                match = FONT_ERROR.search(str(exc))
                if not match or reader == "primary":
                    raise
                page, font = int(match[1]), match[2]
                new = (_font_pages(doc, font) | {page}) - second_pages
                if not new:
                    raise
                failed.append({"font": font.split("+")[-1], "first_page": page, "pages": len(new)})
                second_pages |= new
    second = read_second(path, {}) if second_pages else None
    pages, issues = [], []
    for number in range(1, count + 1):
        if number in second_pages:
            page = deepcopy(second["pages"][number - 1])
            page["reader"] = "second"
        else:
            page = dict(primary["pages"][number - 1])
            page["reader"] = "primary"
        pages.append(page)
    if primary is not None:
        issues += [i for i in primary.get("issues", []) if i.get("page") not in second_pages]
    if second is not None:
        issues += [i for i in second.get("issues", []) if i.get("page") in second_pages]
    provenance = {"primary_failed_fonts": failed, "second_reader_pages": sorted(second_pages)}
    return pages, issues, provenance


def visible(page: dict) -> list[dict]:
    return [line for line in page["lines"] if not line.get("hidden") and line["text"].strip()]


def choose_ocr_pages(doc, pages, mode: str, must: set[int]) -> set[int]:
    count = len(pages)
    if mode == "none":
        return set()
    if mode == "all" or count <= 120:
        return set(range(1, count + 1))
    step = count / 40
    sample = {min(count, int(i * step) + 1) for i in range(40)}
    return sample | must


def ocr_lines(words: list[dict], source: str = "ocr") -> list[dict]:
    """Group OCR words into lines (Tesseract line ids), right to left, normalised like v17 OCR."""
    grouped = defaultdict(list)
    for word in words:
        grouped[tuple(word["line"])].append(word)
    lines = []
    for ident, items in grouped.items():
        items.sort(key=lambda w: -w["bbox"][2])
        text = normalize_ocr(" ".join(w["text"] for w in items)).strip()
        if not text:
            continue
        x0 = min(w["bbox"][0] for w in items); y0 = min(w["bbox"][1] for w in items)
        x1 = max(w["bbox"][2] for w in items); y1 = max(w["bbox"][3] for w in items)
        conf = statistics.fmean(w["conf"] for w in items)
        lines.append({"text": text, "x0": x0, "x1": x1, "top": y0, "bottom": y1, "baseline": y1,
                      "size": max(y1 - y0, 1) * 0.8, "font": "OCR", "bold": False, "glyphs": [],
                      "logical_glyphs": [], "source": source, "ocr_confidence": round(conf, 1)})
    lines.sort(key=lambda line: (line["top"], -line["x1"]))
    return lines


def _line_box(line: dict) -> list[float]:
    return [line["x0"], line["top"], line["x1"], line["bottom"]]


NUMBER_GLYPH = re.compile(r"[0-9٠-٩۰-۹]")
NUMBER_SEPARATOR = set("/.-:")


def printed_order(line: dict) -> tuple[dict, dict]:
    """Two layout fixes on a native line, decided from glyph positions only.

    - Number groups whose stored order is scrambled («10/1415/2» for a group printed «1415/2/10»)
      are put in printed order: a run of digits and / . - : without spaces displays left to right in
      any bidi-aware view, so the glyphs sorted left to right give the text that looks exactly as
      printed. This is the convention of the hand-reviewed v17 sample («44/1470», «(77/3)»). Only
      runs that start and end with a digit and contain a separator are touched; a run already in
      printed order is unchanged.
    - Two items printed in separate columns but read as one line («m@qadha.org.sa/qadha_ksa») get
      a space where the gap between neighbouring glyphs is at least 4 times the type size.
    """
    glyphs = line.get("logical_glyphs") or []
    counts = {"number_groups": 0, "column_gaps": 0}
    if len(glyphs) < 3:
        return line, counts
    copy = deepcopy(line)
    glyphs = copy.get("logical_glyphs")
    n = 0
    while n < len(glyphs):
        if not NUMBER_GLYPH.fullmatch(glyphs[n]["text"] or "x"):
            n += 1
            continue
        end = n
        while end + 1 < len(glyphs) and (NUMBER_GLYPH.fullmatch(glyphs[end + 1]["text"] or "x")
                                         or glyphs[end + 1]["text"] in NUMBER_SEPARATOR):
            end += 1
        while end > n and glyphs[end]["text"] in NUMBER_SEPARATOR:
            end -= 1
        run = glyphs[n:end + 1]
        if any(g["text"] in NUMBER_SEPARATOR for g in run):
            # printed order: the glyphs left to right, which is how a digit run with / . - : displays
            texts = [g["text"] for g in sorted(run, key=lambda g: (g["x0"], g["x1"]))]
            if len(texts) == len(run) and texts != [g["text"] for g in run]:
                for glyph, text in zip(run, texts):
                    glyph["repaired_from"] = glyph.get("repaired_from", glyph["text"])
                    glyph["text"] = text
                counts["number_groups"] += 1
        n = end + 1
    size = line.get("size") or 12
    for a, b in zip(glyphs, glyphs[1:]):
        if not a["text"].strip() or not b["text"].strip() or a["text"].endswith(" "):
            continue
        gap = max(b["x0"] - a["x1"], a["x0"] - b["x1"])
        if gap >= 4 * size:
            a["text"] = a["text"] + " "
            counts["column_gaps"] += 1
    if not any(counts.values()):
        return line, counts
    copy["text"] = glyphvote.line_text(glyphs)
    return copy, counts


def ocr_patch(line: dict, words: list[dict]) -> tuple[dict, int, int, list[dict]]:
    """Replace only the unreadable words of a native line.

    Each word holding U+FFFD, (cid:N) or a private-use character becomes the OCR word(s)
    in its box, wrapped in ⟦OCR⟧…⟦/OCR⟧, or ⟦?⟧ when OCR found nothing there. The other
    native words, with their digits and diacritics, are kept.
    """
    copy = deepcopy(line)
    glyphs = copy.get("logical_glyphs") or copy.get("glyphs") or []
    n_ocr = n_gap = 0
    log_items = []
    if not glyphs:
        copy["text"] = glyphvote.UNREADABLE.sub(GAP, copy["text"])
        copy["gap"] = True
        return copy, 0, 1, [{"native": line["text"], "ocr": None}]
    for word in glyphvote.native_words(copy):
        if not any(glyphvote.unreadable(g["text"]) for g in word):
            continue
        native = "".join(g["text"] for g in word)
        if sum(c.isdigit() for c in native) >= 2:
            # Dates, case and page numbers: the text layer's digits are right and OCR digits are not.
            # Keep the native word; an unreadable glyph after «ه» is the kashida of the Hijri «هـ».
            for n, g in enumerate(word):
                if glyphvote.unreadable(g["text"]):
                    g["repaired_from"] = g["text"]
                    after_ha = n and word[n - 1]["text"].endswith("ه")
                    g["text"] = "ـ" if after_ha else glyphvote.UNREADABLE.sub(GAP, g["text"])
                    n_gap += 0 if after_ha else 1
            log_items.append({"native": native, "ocr": None, "kept_native_digits": True})
            continue
        found = glyphvote.ocr_for(glyphvote.box(word), words) if words else []
        text = normalize_ocr(" ".join(w["text"] for w in found)).strip() if found else ""
        for g in word:
            g["repaired_from"] = g["text"]  # excluded from the page's OCR agreement score
        if text:
            word[0]["text"] = f"{OCR_OPEN}{text}{OCR_CLOSE}"
            n_ocr += 1
        else:
            word[0]["text"] = glyphvote.UNREADABLE.sub(GAP, native)
            n_gap += 1
        for g in word[1:]:
            g["text"] = ""
        log_items.append({"native": native, "ocr": text or None})
    kept = any(item.get("kept_native_digits") for item in log_items)
    if not n_ocr and not n_gap and not kept:  # unreadable text outside any word (rare): mark it
        copy["text"] = glyphvote.UNREADABLE.sub(GAP, copy["text"])
        return {**copy, "gap": True}, 0, 1, [{"native": line["text"], "ocr": None}]
    copy["text"] = glyphvote.line_text(glyphs)
    copy["partial_ocr"] = n_ocr > 0
    copy["gap"] = n_gap > 0
    return copy, n_ocr, n_gap, log_items


def ocr_only_lines(words: list[dict], page: dict) -> list[dict]:
    """OCR lines in places where the text layer has nothing (vector-drawn or image text), marked as OCR.

    Kept only when confident (mean confidence ≥ 70) and made of real Arabic words, so logos and
    ornaments do not turn into text.
    """
    if not words:
        return []
    occupied = [_line_box(l) for l in page["lines"] if l["text"].strip()]

    def free(box):
        return not any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in occupied)

    result = []
    for line in ocr_lines(words):
        arabic_words = [w for w in line["text"].split() if len(re.findall("[ء-ي]", w)) >= 2]
        if line["ocr_confidence"] >= 70 and len(arabic_words) >= 2 and free(_line_box(line)):
            result.append({**line, "ocr_origin": "no-text-layer-here"})
    return result


def guess_title(pages: list[dict], metadata: dict) -> str | None:
    meta = (metadata or {}).get("title") or ""
    if re.search("[؀-ۿ]", meta) and len(meta) > 4 and not re.search(r"[_.](pdf|docx?)$|_", meta):
        return ud.normalize("NFC", meta.strip())
    sizes = Counter()
    for page in pages:
        for line in visible(page):
            sizes[round(line.get("size", 0), 1)] += len(line["text"])
    if not sizes:
        return None
    body = sizes.most_common(1)[0][0]
    for page in pages[:3]:
        lines = [l for l in visible(page) if l.get("size", 0) >= body * 1.3
                 and l["top"] > page["height"] * 0.08 and re.search("[ء-ي]", l["text"])]
        if not lines:
            continue
        biggest = max(l["size"] for l in lines)
        chosen = [l for l in lines if abs(l["size"] - biggest) < 0.6]
        chosen.sort(key=lambda l: l["top"])
        run = [chosen[0]]
        for line in chosen[1:]:
            if line["top"] - run[-1]["bottom"] < biggest * 1.2:
                run.append(line)
        text = " ".join(l["text"] for l in run).strip()
        if 4 <= len(text) <= 200:
            page["title_page"] = True  # cover lines here are not section headings (typography_cues skips it)
            return text
    return None


def _family(font: str) -> str:
    """Font family without subset prefix and weight/style suffix (RB-Bold → RB)."""
    name = font.split("+")[-1]
    return re.split(r"[-,]", name)[0].lower() if name else ""


def typography_cues(pages: list[dict]) -> dict:
    """Learn the book's own body size, footnote size and heading typefaces; mark heading-face lines.

    - footnote_size_ratio: footnote text can be 60-90 % of body size, so the ratio is taken from the
      book's lines that start with a footnote mark «(n)» in the lower page half (v17 default 0.78);
    - font_cue: a short line set in a typeface family used for less than 15 % of the text, starting
      with a division word or ending with «:», is a heading even when it is smaller than body text.
    """
    from statistics import median

    from structure import MARK, _label

    sizes, families = Counter(), Counter()
    for page in pages:
        for line in visible(page):
            sizes[round(line.get("size", 0), 1)] += len(line["text"])
            for g in line.get("glyphs", []):
                if g.get("text", "").strip():
                    families[_family(g.get("font", ""))] += 1
    body = sizes.most_common(1)[0][0] if sizes else 12
    total = sum(families.values()) or 1
    marks = [line["size"] for page in pages for line in visible(page)
             if line["top"] > page["height"] * 0.55 and MARK.match(line["text"]) and line["size"] < body * 0.95]
    ratio = min(0.9, median(marks) / body + 0.04) if len(marks) >= 3 else 0.78
    marked = 0
    for page in pages:
        for line in visible(page):
            glyphs = [g for g in line.get("glyphs", []) if g.get("text", "").strip()]
            if not glyphs or len(line["text"]) > 120 or line["size"] <= body * ratio:
                continue
            family = Counter(_family(g.get("font", "")) for g in glyphs).most_common(1)[0][0]
            if families[family] / total >= 0.15:
                continue
            if re.search(r"basmala|quran|qpc|uthman|kfgqpc", family) or "بسم الله" in line["text"]:
                continue  # Quranic and basmala faces are display text, not headings
            if line["size"] >= body * 1.25 and len(line["text"]) <= 80 and re.search("[ء-ي]{2}", line["text"]):
                line["font_cue"] = True  # display-size title in a heading face (e.g. a large centred section title)
                marked += 1
                continue
            if _label(line["text"]) or line["text"].rstrip().endswith(":"):
                line["font_cue"] = True
                marked += 1
                continue
            centred = abs((line["x0"] + line["x1"]) / 2 - page["width"] / 2) < page["width"] * 0.06
            if (centred and not page.get("title_page") and line["size"] >= body * 0.95 and len(line["text"]) <= 60
                    and line["top"] > page["height"] * 0.1 and len(re.findall("[ء-ي]", line["text"])) >= 4
                    and families[family] / total < 0.05):
                line["font_cue"] = True  # a short centred line in a title-only face («مقدمة الجمعية»)
                marked += 1
    merged = merge_heading_lines(pages)
    return {"body_size": body, "footnote_size_ratio": round(ratio, 3), "heading_face_lines": marked,
            "heading_lines_merged": merged}


def merge_heading_lines(pages: list[dict]) -> int:
    """Join a two-line title into its first line («المطلب الأول» / «الحماية القضائية»).

    The next line joins when it is set in the same typeface family, is centred on the same axis,
    starts within 1.6 line heights, is short, and is not itself a division label or a footnote.
    The joined line is hidden (its text emptied) so it is not emitted twice; the words are joined
    with a space, as paragraph lines are.
    """
    from structure import MARK, _label

    merged = 0
    for page in pages:
        if page.get("title_page"):
            continue  # the book's title page: its lines are cover lines, joined by the v17 title rule
        shown = visible(page)
        head = None
        for line, nxt in zip(shown, shown[1:]):
            line = head if head is not None and line.get("merged_into_previous") else line
            head = None
            if not line.get("font_cue") or line.get("hidden") or nxt.get("hidden") or nxt.get("font_cue") and _label(nxt["text"]):
                continue
            fam = lambda l: Counter(_family(g.get("font", "")) for g in l.get("glyphs", []) if g.get("text", "").strip())  # noqa: E731
            a, b = fam(line), fam(nxt)
            if not a or not b or a.most_common(1)[0][0] != b.most_common(1)[0][0]:
                continue
            axis = lambda l: (l["x0"] + l["x1"]) / 2  # noqa: E731
            if abs(axis(line) - axis(nxt)) > page["width"] * 0.04:
                continue
            if nxt["top"] - line["bottom"] > 1.6 * max(line["size"], nxt["size"]) or len(nxt["text"]) > 80:
                continue
            if _label(nxt["text"]) or MARK.match(nxt["text"]) or nxt["text"].rstrip().endswith((".", "؛")):
                continue
            if line["text"].rstrip().endswith(":") or re.search(r"\d\s*$", nxt["text"]) or "فهرس" in line["text"]:
                continue  # a label line, a contents entry (ends with a page number), or a contents heading
            line["text"] = line["text"].rstrip() + " " + nxt["text"].strip()
            line["x0"], line["x1"] = min(line["x0"], nxt["x0"]), max(line["x1"], nxt["x1"])
            line["bottom"] = max(line["bottom"], nxt["bottom"])
            line["merged_heading_lines"] = line.get("merged_heading_lines", 1) + 1
            nxt.update(hidden=True, merged_into_previous=True, text="")
            head = line  # a third title line may follow
            merged += 1
    return merged


def _colour(glyph: dict):
    value = glyph.get("color")
    return tuple(round(v, 2) for v in value) if isinstance(value, (list, tuple)) else value


def split_run_in_headings(pages: list[dict]) -> int:
    """Split a run-in heading from the text that follows it on the same line.

    «الفرع الثالث: إيقاف تنفيذ القرار الإداري: إن الأصل في …» prints the heading in a colour of
    its own and the body text after it. When a line starts with a division label, its first
    colour run is not the book's body colour and ends with «:», the line is split in two: the
    heading line and a body line that keeps the rest (same position, so reading order holds).
    """
    from structure import _label

    colours = Counter(_colour(g) for p in pages for l in visible(p) for g in l.get("glyphs", []) if g.get("text", "").strip())
    body_colour = colours.most_common(1)[0][0] if colours else None
    split = 0
    for page in pages:
        if page.get("tables"):
            continue  # tables refer to line positions on the page; leave such pages as they are
        out = []
        for line in page["lines"]:
            glyphs = line.get("logical_glyphs") or []
            if line.get("hidden") or not glyphs or not _label(line["text"]):
                out.append(line)
                continue
            first = _colour(glyphs[0])
            cut = next((n for n, g in enumerate(glyphs) if g.get("text", "").strip() and _colour(g) != first), None)
            head_text = glyphvote.line_text(glyphs[:cut]) if cut else ""
            if not cut or first == body_colour or not head_text.endswith(":"):
                out.append(line)
                continue
            head, rest = glyphs[:cut], glyphs[cut:]
            rest_text = glyphvote.line_text(rest)
            # a plan item («المطلب الأول: ركن القرار الإداري.») has a short title after the label; a run-in
            # heading is followed by the start of a paragraph
            if len(rest_text) < 35 or re.search(r"[.؛]\s*$", rest_text) or not re.search("[ء-ي]{2}", rest_text):
                out.append(line)
                continue
            box = lambda gs: (min(g["x0"] for g in gs), max(g["x1"] for g in gs))  # noqa: E731
            hx0, hx1 = box(head)
            rx0, rx1 = box([g for g in rest if g.get("text", "").strip()] or rest)
            out.append({**line, "text": head_text, "glyphs": [g for g in line["glyphs"] if any(g is h for h in head)],
                        "logical_glyphs": head, "x0": hx0, "x1": hx1, "run_in_heading": True})
            out.append({**line, "text": rest_text, "glyphs": [g for g in line["glyphs"] if any(g is r for r in rest)],
                        "logical_glyphs": rest, "x0": rx0, "x1": rx1, "top": line["top"] + 0.01,
                        "bold": False, "run_in_body": True})
            split += 1
        page["lines"] = out
    return split


def hide_repeated_band_text(pages: list[dict]) -> int:
    """Hide navigation text repeated in the top or bottom band of many pages («فهرس الموضوعات» tabs).

    structure.assemble removes repeated furniture only when position and style match exactly;
    a tab a pixel lower on one page, or on a page it classifies differently, stays. Text that
    appears in the same band on at least 3 pages and 30 % of all pages is hidden everywhere.
    """
    from structure import key

    bands = Counter()
    for page in pages:
        for line in visible(page):
            band = "top" if line["top"] < page["height"] * 0.1 else "bottom" if line["top"] > page["height"] * 0.9 else None
            if band and re.search("[ء-ي]{3}", line["text"]):
                bands[(band, key(line["text"]))] += 1
    repeated = {k for k, n in bands.items() if n >= max(3, 0.3 * len(pages))}
    hidden, slots = 0, []
    for page in pages:
        for line in visible(page):
            band = "top" if line["top"] < page["height"] * 0.1 else "bottom" if line["top"] > page["height"] * 0.9 else None
            if band and (band, key(line["text"])) in repeated:
                line.update(hidden=True, band_furniture=True)
                slots.append((round(line["size"], 1), line["top"]))
                hidden += 1
    # Variants of the same furniture (a footer with one word changed) sit in the same slot and size:
    # hide them too, or they would lose the repeats structure.assemble matches variants against.
    for page in pages:
        for line in visible(page):
            band = line["top"] < page["height"] * 0.1 or line["top"] > page["height"] * 0.9
            if band and any(abs(line["size"] - s) < 0.2 and abs(line["top"] - t) <= max(line["size"], 8) for s, t in slots):
                line.update(hidden=True, band_furniture=True)
                hidden += 1
    return hidden


CODED = re.compile("[ۀ-ۿݐ-ݿࢠ-ࣿ]")


def mark_glyph_coded_runs(pages: list[dict]) -> int:
    """Replace runs of glyph codes from Quranic fonts with ⟦?⟧.

    Fonts such as the KFGQPC/QCF Quran fonts map each word glyph to an arbitrary code point
    (Persian, Kurdish or Urdu letters such as «ۆ ۈ ۋ ې» that never occur in Arabic). A line with
    three or more such tokens holds a verse the text layer cannot give; the coded tokens become
    one ⟦?⟧ so the page goes to review, and a correction file can supply the verse.
    """
    marked = 0
    for page in pages:
        for n, line in enumerate(page["lines"]):
            if line.get("hidden"):
                continue
            text = line["text"]
            hits = [m.start() for m in CODED.finditer(text)]
            letters = len(re.findall(r"\w", text))
            if len(hits) < 3 or len(hits) < 0.15 * letters:
                continue
            start, end = hits[0], hits[-1] + 1
            # the coded span runs to the edges of its words; brackets, marks and note numbers stay outside it
            while start > 0 and text[start - 1] not in " ﴿(«":
                start -= 1
            while end < len(text) and text[end] not in " ﴾)»." and not text[end].isdigit():
                end += 1
            page["lines"][n] = {**line, "text": text[:start] + GAP + text[end:], "gap": True, "glyph_coded": True,
                                "glyphs": [], "logical_glyphs": [], "native_text": text}
            marked += 1
    return marked


PLAN_TITLE = re.compile(r"^(?:ال)?(?:خطه|تقسيم|هيكل|منهج تقسيم)(?: (?:ال)?(?:بحث|دراسه|رساله|كتاب))?\s*:?$")


def demote_plan_and_front_labels(pages: list[dict], body_size: float) -> dict:
    """Stop two kinds of lines from becoming headings.

    - Plan lists: after a «خطة البحث:» line, the plan names the chapters and sections to come
      («الفصل الأول: …», «الخاتمة:») often in bold. Those lines are plan items, not headings,
      until the plan ends: at a blank page, a title-face or display-size line, a line that repeats
      a plan item (the real heading), or after 4 pages.
    - Front-matter labels: a line ending in «:» on a page with no body-size text (a colophon such
      as «للنشر والتوزيع وطلبات النسخ:») is a label, not a section.
    """
    from structure import TITLED, _label, key

    plan_items = labels = 0
    for start, page in enumerate(pages):
        lines = visible(page)
        at = next((n for n, l in enumerate(lines) if PLAN_TITLE.match(key(l["text"]).strip())), None)
        if at is None:
            continue
        seen = set()
        stop = False
        for offset, other in enumerate(pages[start:start + 4]):
            region = lines[at + 1:] if offset == 0 else visible(other)
            if offset and not region:
                break  # a blank page ends the plan
            for line in region:
                k = key(line["text"]).rstrip(" :.")
                margins = (line["x0"], other["width"] - line["x1"])
                centred = abs(margins[0] - margins[1]) < 15 and line["x1"] - line["x0"] < other["width"] * 0.6
                if line.get("font_cue") or centred or line.get("size", 0) >= body_size * 1.15 or k in seen:
                    stop = True  # a real heading (title face, centred, display size, or repeating a plan item)
                    break
                if _label(line["text"]):
                    seen.add(k)
                if _label(line["text"]) or k in TITLED or line["text"].rstrip().endswith(":"):
                    if line.get("bold") or line.get("font_cue"):
                        line.update(bold=False, font_cue=False, plan_item=True)
                        plan_items += 1
            if stop:
                break
    for page in pages:
        lines = visible(page)
        body = [l for l in lines if abs(l.get("size", 0) - body_size) < 0.8 and l.get("source") != "supplied"]
        if len(body) > 1:
            continue
        for line in lines:
            if line["text"].rstrip().endswith(":") and not _label(line["text"]) and (line.get("bold") or line.get("font_cue")):
                line.update(bold=False, font_cue=False, front_label=True)
                labels += 1
    return {"plan_items_demoted": plan_items, "front_labels_demoted": labels}


def heading_overrides(pages: list[dict], overrides: list[dict]) -> tuple[dict, list[dict]]:
    """Book-specific heading decisions from a correction file, as structure.assemble decisions (text = line start).

    Each override names a page, a text the line contains, and role «body» (not a heading) or
    «heading» (force a heading; optional level 2-6 is kept as the unit level by the renderer).
    """
    decisions, report = {}, []
    for item in overrides:
        page = next((p for p in pages if p["number"] == item["page"]), None)
        # the override names the start of the line (a heading's own words), unless contains: true
        match = (lambda t: item["text"] in t) if item.get("contains") else (lambda t: t.strip().startswith(item["text"]))
        hits = [n for n, l in enumerate(page["lines"]) if not l.get("hidden") and match(l["text"])] if page else []
        for n in hits:
            line = page["lines"][n]
            if item["role"] == "body":
                line.update(bold=False, font_cue=False, heading_override="body")
                decisions[f"{item['page']}:{n}"] = {"role": "body"}
            else:
                line["heading_override"] = "heading"
                if item.get("level"):
                    line["heading_level"] = int(item["level"])
                decisions[f"{item['page']}:{n}"] = {"role": "heading", "heading": {
                    "kind": "division", "code": "h", "ordinal": False}}
        report.append({**{k: item.get(k) for k in ("page", "text", "role", "basis", "file")}, "applied": len(hits)})
    return decisions, report


def hide_contents_pages(pages: list[dict]) -> list[int]:
    """Hide the book's own printed table of contents, including pages that continue it without a header.

    A page is a contents page when at least 6 of its lines, and at least half of them, are entries
    ending in a page number. The index in structure.json replaces it (v17 removes the page that
    carries the «فهرس» header; continuation pages were missed). Running headers and folios in the
    top and bottom bands are not counted.
    """
    hidden = []
    band = lambda l, page: page["height"] * 0.1 < l["top"] < page["height"] * 0.9  # noqa: E731
    for page in pages:
        # layout.enrich splits an entry from its page number when it sees a column gutter: test the unsplit lines
        source = [l for l in page.get("unsplit_lines") or page["lines"]
                  if not l.get("hidden") and l["text"].strip() and band(l, page)]
        entries = [l for l in source if re.search("[ء-ي].*\\s\\d{1,4}\\s*$", l["text"])]
        if len(entries) >= 6 and len(entries) >= 0.5 * len(source):
            for line in visible(page):
                if band(line, page):
                    line.update(hidden=True, contents_entry=True)
            hidden.append(page["number"])
    return hidden


def parse_page_labels(ranges: list[str]) -> dict[int, str]:
    """Read structure.assemble's 'a-b = c-d' folio ranges back into {pdf page: printed label}."""
    labels = {}
    for item in ranges:
        left, right = (part.strip() for part in item.split("="))
        first, _, last = left.partition("-")
        start = int(right.partition("-")[0])
        for offset, page in enumerate(range(int(first), int(last or first) + 1)):
            labels[page] = str(start + offset)
    return labels


def printed_labels(doc: pymupdf.Document, detected: dict[int, str]) -> tuple[list, list]:
    count = len(doc)
    pdf_labels = {page.number + 1: page.get_label() for page in doc}
    meaningful_pdf = any(v and v != str(k) for k, v in pdf_labels.items())
    labels, sources = [None] * count, [None] * count
    offsets = Counter(int(v) - k for k, v in detected.items() if v.isdigit())
    offset, support = offsets.most_common(1)[0] if offsets else (None, 0)
    first_detected = min(detected) if detected else None
    for number in range(1, count + 1):
        if number in detected:
            labels[number - 1], sources[number - 1] = detected[number], "printed-folio"
        elif pdf_labels.get(number) and (meaningful_pdf or not detected):
            labels[number - 1], sources[number - 1] = pdf_labels[number], "pdf-page-labels"
        elif support >= 3 and len(offsets) <= 2 and first_detected and number >= first_detected:
            labels[number - 1], sources[number - 1] = str(number + offset), "inferred-offset"
    return labels, sources


def convert_pdf(source: Path, *, work_dir: Path, ocr_mode: str = "auto", reader: str = "auto",
                title_ar: str | None = None, corrections: list[dict] | None = None,
                supplied: list[dict] | None = None, headings: list[dict] | None = None) -> dict:
    """``corrections``: book-specific final text fixes (textfix.load_corrections), applied last."""
    started = time.time()
    tools = booktools.ocr_ready() if ocr_mode != "none" else None
    profile = textfix.load_profile(ROOT / "config" / "glyph-profiles.yaml")
    cache = ROOT / "work" / "cache" / "ocr-words"
    with pymupdf.open(source) as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc):
            raise ValueError("Expected a readable, unencrypted, non-empty PDF")
        metadata = dict(doc.metadata or {})
        outline = doc.get_toc()
        log(f"Reading {len(doc)} pages with the native readers…")
        pages, reader_issues, provenance = read_native(source, doc, reader)
        if provenance["second_reader_pages"]:
            log(f"  second reader used on {len(provenance['second_reader_pages'])} pages "
                f"(fonts: {', '.join(sorted({f['font'] for f in provenance['primary_failed_fonts']})) or 'requested'})")
        scanned = invisible_scan_pages(doc)
        heavy = re.compile(r"(?i)bold|black|heavy|demi|semibold|extrabold|ultra")
        for page in pages:
            for line in page["lines"]:
                glyphs = [g for g in line.get("glyphs", []) if g.get("text", "").strip()]
                if not line.get("bold") and glyphs and sum(bool(heavy.search(g.get("font", ""))) for g in glyphs) / len(glyphs) >= 0.85:
                    line["bold"] = True
                    line["bold_cue"] = "font-name"
        repairs = Counter()
        profile_hits = Counter()
        mark_fixes = Counter()
        # 2. curated profile
        for page in pages:
            for i, line in enumerate(page["lines"]):
                if line.get("hidden"):
                    continue
                new, used = textfix.apply_profile(line, profile)
                if used:
                    page["lines"][i] = new
                    profile_hits.update(used)
        # 3. OCR word pass
        unreadable_pages = {p["number"] for p in pages if any(glyphvote.unreadable(l["text"]) for l in visible(p))}
        empty_pages = {p["number"] for p in pages if not visible(p)}
        must = unreadable_pages | empty_pages | scanned
        selected = choose_ocr_pages(doc, pages, ocr_mode, must) if tools else set()
        ocr = {}
        if selected:
            log(f"OCR word pass on {len(selected)} pages ({tools['model_set']} models)…")
        for number in sorted(selected):
            identity = f"{_sha(source)}:{number}"
            ocr[number] = ocrwords.read_words(doc[number - 1], tools, cache, identity=identity)
        # 4. learn and apply glyph readings
        votes = glyphvote.GlyphVotes()
        for page in pages:
            words = ocr.get(page["number"], {}).get("words")
            if words and page["number"] not in scanned:
                for line in visible(page):
                    votes.observe(line, words, page["number"])
        rules = votes.rules()
        for page in pages:
            for i, line in enumerate(page["lines"]):
                if line.get("hidden"):
                    continue
                new, used = glyphvote.apply(line, rules)
                if used:
                    page["lines"][i] = new
                    repairs.update(used)
        layout_fixes = Counter()
        for page in pages:
            for i, line in enumerate(page["lines"]):
                if line.get("hidden"):
                    continue
                new, counts = printed_order(line)
                if any(counts.values()):
                    page["lines"][i] = new
                    layout_fixes.update(counts)
        # 5. unreadable words → OCR words (marked) or ⟦?⟧; impossible diacritics; text only OCR sees
        stats, word_log, mark_log = {}, [], []
        for page in pages:
            number = page["number"]
            words = ocr.get(number, {}).get("words") or []
            check = glyphvote.GlyphVotes()
            agree = Counter()
            inserted = gaps = added = 0
            if number in scanned or number in empty_pages:
                if words:
                    lines = ocr_lines(words)
                    if number not in scanned:  # a text-less page: keep only confident lines of real words
                        lines = [l for l in lines if l["ocr_confidence"] >= 60
                                 and re.search("[ء-ي]{2}", l["text"])]
                    page["lines"] = lines
                    page["ocr_page"] = bool(lines)
                elif number in scanned:
                    # No OCR here: keep the PDF's own (invisible) OCR layer, marked as OCR text.
                    page["lines"] = [{**l, "hidden": False, "source": "ocr", "ocr_origin": "pdf-text-layer"}
                                     for l in page["lines"] if l["text"].strip()]
                page["ocr_missing"] = not words and (tools is None or bool(ocr.get(number, {}).get("error"))
                                                     or number not in ocr)
            else:
                for i, line in enumerate(page["lines"]):
                    if line.get("hidden") or not line["text"].strip():
                        continue
                    if glyphvote.unreadable(line["text"]):
                        line, n_ocr, n_gap, items = ocr_patch(line, words)
                        inserted += n_ocr
                        gaps += n_gap
                        word_log.extend({"pdf_page": number, **item} for item in items)
                    text, fixes, changes = textfix.fix_marks(line["text"])
                    if fixes:
                        mark_fixes.update(fixes)
                        mark_log.extend({"pdf_page": number, "before": a, "after": b} for a, b in changes)
                        line = {**line, "text": text, "repaired": True}
                    page["lines"][i] = line
                    if words:
                        agree.update(check.observe(line, words, number))
                extra = ocr_only_lines(words, page)
                for line in extra:  # in reading position, not after the page's footnotes
                    at = next((n for n, l in enumerate(page["lines"]) if not l.get("hidden") and l["top"] > line["top"]),
                              len(page["lines"]))
                    page["lines"].insert(at, line)
                added = len(extra)
                stats_words = sum(len(glyphvote.native_words(l)) or len(l["text"].split()) for l in visible(page))
                page["likely_missing_text"] = len(words) >= 12 and len(words) > 2.5 * max(stats_words, 1)
            page["ocr_words_inserted"], page["gaps"], page["ocr_lines_added"] = inserted, gaps, added
            stats[number] = {"compared": agree["compared"], "matched": agree["matched"],
                             "repaired_words": agree["repaired_words"], "ocr_error": ocr.get(number, {}).get("error")}
        coded_lines = mark_glyph_coded_runs(pages)
        if coded_lines:
            for page in pages:
                page["gaps"] = sum(l["text"].count(GAP) for l in visible(page))
        # 6. book-specific transcriptions of drawn-only text (the find/replace corrections run later, once
        #    no step rebuilds line text from glyphs any more)
        body_size = Counter(round(l.get("size", 0), 1) for p in pages for l in visible(p)).most_common(1)
        supplied_report = textfix.apply_supplied(pages, supplied or [], body_size[0][0] if body_size else 12)
        transcribed = {item["page"] for item in supplied_report if item["applied"]}
        for item in supplied_report:
            if not item["applied"]:
                log(f"  transcription not placed (page or anchor text not found): page {item['page']} in {item['file']}")
        for page in pages:
            if page["number"] in transcribed:
                page["likely_missing_text"] = False  # the drawn text is now transcribed
        # 7. tables, columns, image text; then structure
        log("Finding tables, columns and image text…")
        enriched = enrich(source, {"pages": pages, "issues": []}, tools, work_dir / "image-ocr",
                          skip_ocr_pages=set(scanned) | transcribed | {p["number"] for p in pages if p.get("ocr_page")},
                          ocr_psm=6)
        for before, after in zip(pages, enriched["pages"], strict=True):
            for key_name in ("reader", "ocr_words_inserted", "gaps", "ocr_lines_added", "ocr_missing",
                             "likely_missing_text", "ocr_page"):
                after[key_name] = before.get(key_name)
            shown = visible(after)
            sources = {line.get("source", "native") for line in shown}
            partial = any(line.get("partial_ocr") for line in shown)
            after["text_source"] = ("empty" if not shown else "ocr" if sources == {"ocr"} else
                                    "transcribed" if sources == {"supplied"} else
                                    "mixed" if sources & {"ocr", "supplied"} or partial else
                                    "native-repaired" if any(l.get("repaired") for l in shown) else "native")
        detected_title = guess_title(enriched["pages"], metadata)
        title = title_ar or detected_title
        log("Finding headings, footnotes and page furniture…")
        contents_pages = hide_contents_pages(enriched["pages"])
        band_hidden = hide_repeated_band_text(enriched["pages"])
        run_in = split_run_in_headings(enriched["pages"])
        # final, book-specific corrections: after every automatic repair and every step that rebuilds a
        # line's text from its glyphs (layout column splits, run-in heading splits)
        correction_report = textfix.apply_corrections(enriched["pages"], corrections or [])
        for item in correction_report:
            if not item["applied"]:
                log(f"  correction not applied (text not found): {item['find']!r} in {item['file']}")
        if correction_report:
            for page in enriched["pages"]:  # gaps that a correction resolved no longer count
                page["gaps"] = sum(l["text"].count(GAP) for l in visible(page))
                shown = visible(page)
                if any(l.get("partial_transcribed") for l in shown) and page.get("text_source") in ("native", "native-repaired"):
                    page["text_source"] = "mixed"
        cues = typography_cues(enriched["pages"])
        cues.update(contents_pages=contents_pages, band_furniture_hidden=band_hidden, run_in_headings_split=run_in)
        cues.update(demote_plan_and_front_labels(enriched["pages"], cues["body_size"]))
        decisions, heading_report = heading_overrides(enriched["pages"], headings or [])
        for item in heading_report:
            if not item["applied"]:
                log(f"  heading override not applied (text not found): page {item['page']} {item['text']!r}")
        # Only a title read from the pages drives the v17 title/cover detection: a supplied title can match a
        # later section title (e.g. «تعريف الحماية القضائية للمتضرر…» on p.17) and pull every earlier page
        # into the cover.
        config = {"title_ar": detected_title or "", "source_files": [], "articles_require_strong": True,
                  "footnote_size_ratio": cues["footnote_size_ratio"], "heading_font_cue": True,
                  "list_continuation": True}
        assembled = assemble(config, enriched["pages"], decisions)
        for unit in assembled["units"]:  # levels fixed by a correction file
            first = (unit.get("heading_lines") or [None])[0]
            line = enriched["pages"][unit["page"] - 1]["lines"][first] if first is not None else {}
            if line.get("heading_level"):
                unit["level"] = line["heading_level"]
        detected = parse_page_labels(assembled.get("page_labels", []))
        labels, label_sources = printed_labels(doc, detected)
        page_count = len(doc)
    return {
        "kind": "pdf",
        "title_ar": title,
        "metadata": {k: v for k, v in metadata.items() if v},
        "outline": [{"level": level, "title": text, "pdf_page": page} for level, text, page in outline
                    if 1 <= page <= page_count],
        "pages": enriched["pages"],
        "page_count": page_count,
        "assembled": assembled,
        "printed_labels": labels,
        "printed_label_sources": label_sources,
        "ocr_stats": stats,
        "ocr_pages": sorted(selected),
        "ocr_model_set": tools["model_set"] if tools else None,
        "scanned_pages": sorted(scanned),
        "provenance": provenance,
        "reader_issues": Counter(i.get("kind", "?") for i in reader_issues + enriched.get("issues", [])),
        "learned_rules": rules,
        "learned_uses": repairs,
        "profile_uses": profile_hits,
        "mark_fixes": mark_fixes,
        "mark_log": mark_log,
        "corrections": correction_report,
        "supplied": supplied_report,
        "heading_overrides": heading_report,
        "glyph_coded_lines": coded_lines,
        "layout_fixes": layout_fixes,
        "ocr_word_log": word_log,
        "ocr_unavailable": tools is None and ocr_mode != "none",
        "typography": cues,
        "seconds": round(time.time() - started, 1),
    }


_SHA_CACHE: dict[Path, str] = {}


def _sha(path: Path) -> str:
    from hashlib import sha256

    if path not in _SHA_CACHE:
        _SHA_CACHE[path] = sha256(path.read_bytes()).hexdigest()
    return _SHA_CACHE[path]


def row_lookup(model: dict) -> dict[tuple[int, int], dict]:
    return {(page["number"], index): line for page in model["pages"] for index, line in enumerate(page["lines"])}


__all__ = ["convert_pdf", "row_lookup", "GAP", "structure_key"]
