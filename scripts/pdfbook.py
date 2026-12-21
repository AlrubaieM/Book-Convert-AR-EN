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

import abbyy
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
EASTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
FONT_ERROR = re.compile(r"Unresolved font glyph identity on page (\d+), font (\S+?), CID")
GAP = "⟦?⟧"


def log(message: str) -> None:
    print(message, flush=True)


def _font_pages(doc: pymupdf.Document, font: str) -> set[int]:
    short = font.split("+")[-1]
    return {page.number + 1 for page in doc
            if any(entry[3].split("+")[-1] == short for entry in page.get_fonts(full=True))}


def glyph_decisions(glyphs: list[dict] | None) -> dict[str, str]:
    """Per-book glyph readings (correction files' `glyphs`) as primary-reader decisions «font:gid» → text."""
    return {f"{g['font']}:{g['gid']}": ud.normalize("NFC", g["text"]) for g in glyphs or []}


def apply_glyph_readings(pages: list[dict], glyphs: list[dict] | None) -> Counter:
    """Give each glyph named in the book's correction files (font without subset tag, glyph id) its
    recorded reading; diacritics drawn on it are kept. Returns uses per «font:gid»."""
    readings = glyph_decisions(glyphs)
    uses = Counter()
    if not readings:
        return uses
    for page in pages:
        for i, line in enumerate(page["lines"]):
            rules = {}
            for g in line.get("logical_glyphs") or line.get("glyphs") or []:
                name = f"{glyphvote.glyph_font(g)}:{g.get('gid')}"
                if name in readings and glyphvote.key(g["text"]) != glyphvote.key(readings[name]):
                    rules[glyphvote.ident_of([g])] = {"text": readings[name], "name": name}
            if rules:
                before = ["repaired_from" in g for g in line.get("logical_glyphs") or line.get("glyphs") or []]
                new, used = glyphvote.apply(line, rules)
                for ident in used:
                    uses[rules[ident]["name"]] += 1
                for was, g in zip(before, new.get("logical_glyphs") or new.get("glyphs") or []):
                    if not was:
                        g.pop("repaired_from", None)  # a checked reading, not a machine repair
                page["lines"][i] = new
    return uses


def read_native(path: Path, doc: pymupdf.Document, reader: str = "auto",
                glyphs: dict[str, str] | None = None) -> tuple[list[dict], list[dict], dict]:
    """Cached wrapper: reader output depends only on the PDF bytes, the reader code, the mode and the
    book's recorded glyph readings."""
    import pickle
    from hashlib import sha256

    import importlib.metadata as meta

    code = sha256(b"read_native v2")  # bump when _read_native changes
    code.update(repr(sorted((glyphs or {}).items())).encode())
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
    result = _read_native(path, doc, reader, glyphs)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(result, protocol=pickle.HIGHEST_PROTOCOL))
    return result


def _read_native(path: Path, doc: pymupdf.Document, reader: str = "auto",
                 glyphs: dict[str, str] | None = None) -> tuple[list[dict], list[dict], dict]:
    """Return (pages, reader issues, provenance) with each page tagged by the reader that produced it."""
    count = len(doc)
    second_pages: set[int] = set(range(1, count + 1)) if reader == "second" else set()
    failed: list[dict] = []
    primary = None
    if reader != "second":
        while True:
            settings = {"pages": {n: {"force_ocr": True} for n in sorted(second_pages)}}
            try:
                primary = read_primary(path, {"settings": settings, **(glyphs or {})})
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


SYMBOL_GARBAGE = re.compile(r"[ -ɏ]|[!-/:-@\[-`{-~]")


def _garbled_line(text: str, arabic_page: bool) -> bool:
    """Unreadable glyphs, or (on a page whose OCR reads Arabic) a line of Latin-1 symbols with no Arabic
    letter and no Latin word: «6:@», «¿À|», «{/B» are a garbled map, a citation «Dalloz, 1998» is not."""
    if glyphvote.unreadable(text):
        return True
    core = re.sub(r"[\d\s.\-–—_…·]", "", text)  # dotted leaders, rules and numbers are not a garbled map
    return (arabic_page and not re.search("[؀-ۿ]", text) and not re.search("[A-Za-z]{3,}", text)
            and len(SYMBOL_GARBAGE.findall(core)) >= 3)


def garbled_pages(pages: list[dict], scanned: set[int], ocr: dict | None = None) -> set[int]:
    """Pages whose text layer is still mostly unreadable after the glyph repairs.

    A text layer whose fonts have no usable Unicode map (old Word «print to PDF» exports) reads as control
    codes and symbols; such a page has no native text worth keeping, so its text is the OCR of the page.
    Judged after the learned glyph readings are applied: a font with one or two unmapped glyphs that
    voting repairs (AXtManal's «�ص» for س/ش/ص/ض) is a good text layer, not a garbled one.
    Symbol lines count only where the page's OCR words are mostly Arabic letters.
    """
    garbled = set()
    for page in pages:
        lines = visible(page)
        words = ((ocr or {}).get(page["number"]) or {}).get("words") or []
        letters = "".join(c for w in words for c in w.get("text", "") if c.isalpha())
        arabic_page = bool(letters) and sum("؀" <= c <= "ۿ" for c in letters) / len(letters) >= 0.7
        chars = [c for l in lines for c in l["text"] if not c.isspace()]
        arabic_share = sum("ء" <= c <= "ي" for c in chars) / len(chars) if chars else 0
        # A page whose text is mostly Arabic letters with a few bad glyphs is a repairable text layer
        # (ocr_patch fills or marks each bad glyph); it is never thrown away, with or without OCR.
        if (page["number"] not in scanned and len(lines) >= 3 and arabic_share < 0.5
                and sum(_garbled_line(l["text"], arabic_page) for l in lines) / len(lines) >= 0.6):
            garbled.add(page["number"])
    if garbled:
        log(f"  {len(garbled)} pages have a garbled text layer (no usable Unicode map): their text is read by OCR")
    return garbled


def choose_ocr_pages(doc, pages, mode: str, must: set[int]) -> set[int]:
    count = len(pages)
    if mode == "none":
        return set()
    # auto checks every page against OCR (the OCR word cache makes later runs free); sample is the quick
    # draft mode: up to 120 pages all, else 40 evenly spaced pages plus the problem pages.
    if mode in ("all", "auto") or count <= 120:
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
      printed. This is the convention of the hand-reviewed v17 sample («44/1470», «(77/3)»). Runs
      that start and end with a digit are touched, with or without a separator (a plain number such
      as «1426» whose digits were recorded right to left); a run already in printed order is unchanged.
      A hyphen-joined range is put in reading order later (textfix.fix_layout_text).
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
        if len(run) >= 2:  # also a plain digit run: digits display left to right (a glyph reading can
            # turn glyphs the reader took for brackets into digits, which then sit in right-to-left order)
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


PAIR_BOWL = set("سشصض")


def _letters(text: str) -> str:
    """Letters only, hamza seats folded: the form in which a native word and an OCR reading are compared."""
    text = "".join(c for c in glyphvote.key(text) if c.isalpha())
    return text.translate(str.maketrans("أإآٱ", "اااا"))


def constrained_fill(word: list[dict], reading: str) -> dict[int, str] | None:
    """The letters OCR gives for the unknown glyphs of a word, if the reading fits the known letters.

    The text layer's readable glyphs are fixed and compared as letters only (punctuation, tatweel and
    hamza seats are not compared; they stay as the text layer has them). An unreadable glyph followed,
    past any tatweel, by a «ص»-shaped bowl (AXt-style fonts draw س ش ص ض that way) is one letter; a
    lone unreadable glyph is up to two letters. The OCR reading must fit the whole pattern.
    Returns {glyph index: new text} (bowl glyphs get ""), or None.
    """
    target = _letters(reading or "")
    if not target:
        return None
    pattern, slots, n = "", [], 0
    while n < len(word):
        if glyphvote.unreadable(word[n]["text"]):
            m = n + 1
            while m < len(word) and not _letters(word[m]["text"]) and not glyphvote.unreadable(word[m]["text"]):
                m += 1  # tatweel and marks between the glyph and its bowl
            bowl = m < len(word) and _letters(word[m]["text"]) in PAIR_BOWL
            slots.append((n, m if bowl else None))
            pattern += "([ء-ي])" if bowl else "([ء-ي]{0,2})"
            n = m + 1 if bowl else n + 1
        else:
            pattern += re.escape(_letters(word[n]["text"]))
            n += 1
    match = re.fullmatch(pattern, target)
    if not match:
        return None
    result = {}
    for (index, bowl), value in zip(slots, match.groups()):
        if bowl is None:
            result[index] = value
        else:  # the letter is drawn by the bowl, after any kashida: put it there, so «ف ـــ ض» reads «فـــض»
            result[index], result[bowl] = "", value
    return result


def vote_fill(fills: list) -> tuple[bool, dict | None]:
    """(verified, fill) from the fills of several OCR readings (None = the reading does not fit).

    Verified when one fill is given by at least two readings and no other fill is given as often;
    otherwise the first fitting fill, unverified.
    """
    counts = Counter(tuple(sorted(f.items())) for f in fills if f is not None)
    if not counts:
        return False, None
    ranked = counts.most_common()
    if ranked[0][1] >= 2 and (len(ranked) == 1 or ranked[1][1] < ranked[0][1]):
        return True, dict(ranked[0][0])
    return False, next(f for f in fills if f is not None)


def ocr_patch(line: dict, words: list[dict], words2: list[dict] | None = None,
              reread=None) -> tuple[dict, int, int, list[dict]]:
    """Replace only the unreadable glyphs of a native line.

    For each word holding U+FFFD, (cid:N) or a private-use character, the readable glyphs are kept
    and OCR only fills the unknown ones (constrained_fill). When the two OCR models (``words`` from
    ara, ``words2`` from script/Arabic) give the same fill, the word is taken as verified; when only
    one fits, the word is wrapped in ⟦OCR⟧…⟦/OCR⟧; when neither fits, only the unknown glyph becomes
    ⟦?⟧. Words with digits keep their native digits (no OCR).
    When the two page readings do not agree, ``reread(box)`` (if given) reads the word's own crop
    again with both models; the fill is verified when at least two readings give it and no other
    fill is given as often.
    """
    copy = deepcopy(line)
    glyphs = copy.get("logical_glyphs") or copy.get("glyphs") or []
    n_ocr = n_gap = verified = 0
    log_items = []
    if not glyphs:
        copy["text"] = glyphvote.UNREADABLE.sub(GAP, copy["text"])
        copy["gap"] = True
        return copy, 0, 1, [{"native": line["text"], "ocr": None}]
    for word in glyphvote.native_words(copy):
        if not any(glyphvote.unreadable(g["text"]) for g in word):
            continue
        native = "".join(g["text"] for g in word)
        if sum(c.isdigit() for c in glyphvote.UNREADABLE.sub("", native)) >= 2:  # «(cid:259)» holds no digits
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
        readings = []
        for source in (words, words2 or []):
            found = glyphvote.ocr_for(glyphvote.box(word), source) if source else []
            if source and not found:  # OCR split the word differently: take words that overlap it
                found = ocrwords.words_in_box(source, glyphvote.box(word), min_overlap=0.3)
            readings.append(normalize_ocr(" ".join(w["text"] for w in found)).strip() if found else "")
        fills = [constrained_fill(word, reading) for reading in readings]
        crop_readings = []
        if reread is not None and not (fills[0] is not None and fills[0] == fills[1]):
            crop_readings = [normalize_ocr(r).strip() for r in reread(glyphvote.box(word))]
            for reading in crop_readings:  # a crop may still catch a mark of a neighbour: try each token too
                fits = [constrained_fill(word, r) for r in [reading, *reading.split()]]
                fills.append(next((f for f in fits if f is not None), None))
        for g in word:
            g["repaired_from"] = g["text"]  # excluded from the page's OCR agreement score
        agreed, fill = vote_fill(fills)
        if fill is not None:
            # OCR only supplies the unknown glyphs; every letter the text layer gives is kept
            text = "".join(fill.get(n, g["repaired_from"]) for n, g in enumerate(word))
            if agreed:
                word[0]["text"] = text
                verified += 1
            else:
                word[0]["text"] = f"{OCR_OPEN}{text}{OCR_CLOSE}"
                n_ocr += 1
        else:
            word[0]["text"] = glyphvote.UNREADABLE.sub(GAP, native)  # only the unknown glyph is marked
            n_gap += 1
            text = None
        for g in word[1:]:
            g["text"] = ""
        item = {"native": native, "ocr": readings[0] or None, "ocr_second_model": readings[1] or None,
                "result": text, "both_models_agree": agreed}
        if crop_readings:
            item["word_crop_readings"] = crop_readings
        log_items.append(item)
    kept = any(item.get("kept_native_digits") for item in log_items)
    if not n_ocr and not n_gap and not kept and not verified:  # unreadable text outside any word (rare)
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
            "heading_lines_merged": merged, "paragraph_gap_ratio": paragraph_gap_ratio(pages, body)}


def paragraph_gap_ratio(pages: list[dict], body: float) -> float:
    """The line distance, as a multiple of the normal line distance, above which a new paragraph starts.

    v17 uses 1.5. Many books space paragraphs only 1.2-1.4 lines apart (Types: 19.2 pt within a
    paragraph, 24.9-26.7 pt between paragraphs). When the book's body-line distances show that
    second, wider group (at least 4 % of them between 1.18 and 1.7 times the usual distance), the
    threshold is put between the two groups; otherwise 1.5 is kept.
    """
    from statistics import median

    gaps = []
    for page in pages:
        lines = [l for l in visible(page) if abs(l.get("size", 0) - body) < 0.8
                 and page["height"] * 0.08 < l["top"] < page["height"] * 0.9]
        lines.sort(key=lambda l: l["top"])
        gaps += [b["top"] - a["top"] for a, b in zip(lines, lines[1:]) if 0 < b["top"] - a["top"] < body * 3]
    if len(gaps) < 20:
        return 1.5
    usual = median(gaps)
    wide = [g for g in gaps if 1.18 * usual <= g <= 1.7 * usual]
    tight = [g for g in gaps if g <= 1.12 * usual]
    if len(wide) >= 0.04 * len(gaps) and len(tight) >= 0.5 * len(gaps):
        return round(min(1.5, max(1.15, (max(tight) / usual + min(wide) / usual) / 2)), 3)
    return 1.5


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


def line_matcher(item: dict):
    """Test for the line an override names: its start (or any part with contains: true), kashida ignored."""
    wanted = item["text"].replace("ـ", "").strip()
    if item.get("contains"):
        return lambda text: wanted in text.replace("ـ", "")
    return lambda text: text.replace("ـ", "").strip().startswith(wanted)


def fix_table_cells(assembled: dict, corrections: list[dict]) -> list[int]:
    """Table cells are rebuilt from their glyphs when the structure is assembled, after the line
    corrections ran: give each cell the same layout fix (number ranges) and the book's corrections.
    Returns, per correction, how often it applied inside tables."""
    rules = [(item, textfix.correction_pattern(item)) for item in corrections]
    counts = [0] * len(rules)

    def fixed(text: str, page: int | None, count: bool = True) -> str:
        text = "\n".join(textfix.fix_layout_text(part) for part in text.split("\n"))
        for i, (item, pattern) in enumerate(rules):
            if pattern is None or (item.get("page") and item["page"] != page):
                continue
            replacement = item["replace"]
            if item.get("transcribed"):
                replacement = f"⟦TRANSCRIBED⟧{replacement}⟦/TRANSCRIBED⟧"
            if item.get("regex"):
                text, n = pattern.subn(lambda m, r=replacement: m.expand(r), text)
            else:
                text, n = pattern.subn(lambda _m, r=replacement: r, text)
            if count:
                counts[i] += n
        return text

    for unit in assembled.get("units", []):
        for block in unit.get("blocks", []):
            if block.get("kind") != "table":
                continue
            page = block.get("page")
            cells = block.get("cells") or []
            for r, row in enumerate(block.get("rows") or []):
                for c, text in enumerate(row):
                    if text:
                        row[c] = fixed(text, page)
                    cell = cells[r][c] if r < len(cells) and c < len(cells[r]) else None
                    if isinstance(cell, dict):
                        if cell.get("text"):
                            cell["text"] = row[c] if text else fixed(cell["text"], page)
                        if cell.get("markup_text"):
                            cell["markup_text"] = fixed(cell["markup_text"], page, count=False)
    return counts


def heading_overrides(pages: list[dict], overrides: list[dict]) -> tuple[dict, list[dict]]:
    """Book-specific heading decisions from a correction file, as structure.assemble decisions (text = line start).

    Each override names a page, a text the line contains, and role «body» (not a heading) or
    «heading» (force a heading; optional level 2-6 is kept as the unit level by the renderer).
    """
    decisions, report = {}, []
    for item in overrides:
        page = next((p for p in pages if p["number"] == item["page"]), None)
        # the override names the start of the line (a heading's own words), unless contains: true
        match = line_matcher(item)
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


def paragraph_overrides(pages: list[dict], overrides: list[dict], decisions: dict) -> list[dict]:
    """Book-specific paragraph decisions from a correction file, merged into structure.assemble decisions.

    Each override names a page, the start of a line (or any text in it with contains: true) and
    action «break» (the line starts a new paragraph) or «join» (the line continues the paragraph
    above). Returns a report with how many lines each override matched.
    """
    report = []
    for item in overrides:
        page = next((p for p in pages if p["number"] == item["page"]), None)
        match = line_matcher(item)
        hits = [n for n, l in enumerate(page["lines"]) if not l.get("hidden") and match(l["text"])] if page else []
        for n in hits:
            decisions.setdefault(f"{item['page']}:{n}", {})["action"] = item["action"]
        report.append({**{k: item.get(k) for k in ("page", "text", "action", "basis", "file")}, "applied": len(hits)})
    return report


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
        # lines a person typed from the page image are kept unless the page says it is the contents (a
        # transcribed statistics table also ends its rows in numbers)
        typed = source and all(l.get("source") == "supplied" for l in source)
        if typed and not any(re.search("فهرس|المحتويات", l["text"]) for l in source):
            continue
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
                supplied: list[dict] | None = None, headings: list[dict] | None = None,
                paragraphs: list[dict] | None = None, glyphs: list[dict] | None = None,
                checked_pages: list[dict] | None = None) -> dict:
    """``corrections``: book-specific final text fixes (textfix.load_corrections), applied last."""
    started = time.time()
    tools = booktools.ocr_ready() if ocr_mode != "none" else None
    profile = textfix.load_profile(ROOT / "config" / "glyph-profiles.yaml")
    cache = ROOT / "work" / "cache" / "ocr-words"
    with pymupdf.open(source) as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc):
            raise ValueError("Expected a readable, unencrypted, non-empty PDF")
        # Western digits only, also in the PDF's own dates («D:٢٠٢٤…» in some Word exports)
        metadata = {k: v.translate(EASTERN_DIGITS) if isinstance(v, str) else v for k, v in (doc.metadata or {}).items()}
        outline = doc.get_toc()
        log(f"Reading {len(doc)} pages with the native readers…")
        pages, reader_issues, provenance = read_native(source, doc, reader, glyph_decisions(glyphs))
        if glyphs:
            log(f"  {len(glyphs)} recorded glyph readings (config/corrections) given to the reader")
        if provenance["second_reader_pages"]:
            log(f"  second reader used on {len(provenance['second_reader_pages'])} pages "
                f"(fonts: {', '.join(sorted({f['font'] for f in provenance['primary_failed_fonts']})) or 'requested'})")
        scanned = invisible_scan_pages(doc)
        heavy = re.compile(r"(?i)bold|black|heavy|demi|semibold|extrabold|ultra")
        for page in pages:
            for line in page["lines"]:
                inked = [g for g in line.get("glyphs", []) if g.get("text", "").strip()]
                if not line.get("bold") and inked and sum(bool(heavy.search(g.get("font", ""))) for g in inked) / len(inked) >= 0.85:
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
        # 2b. the book's recorded glyph readings, on pages the second reader read (the primary reader
        # already applied them while reading, where a mark could still be attached to its letter)
        glyph_uses = apply_glyph_readings(pages, glyphs)
        if glyph_uses:
            log(f"  recorded glyph readings applied after reading: {sum(glyph_uses.values())} glyphs")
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
        page_repairs = defaultdict(Counter)
        for page in pages:
            for i, line in enumerate(page["lines"]):
                if line.get("hidden"):
                    continue
                new, used = glyphvote.apply(line, rules)
                if used:
                    page["lines"][i] = new
                    page_repairs[page["number"]].update(used)
        garbled = garbled_pages(pages, scanned, ocr)
        if tools and tools.get("abbyy"):
            # with FineReader at hand, a page whose text layer is mostly unreadable glyphs (a contents table in
            # a symbol font) is read by OCR too, rather than kept as rows of ⟦?⟧
            for page in pages:
                if page["number"] in scanned or page["number"] in garbled:
                    continue
                text = " ".join(l["text"] for l in visible(page))
                bad = len(glyphvote.UNREADABLE.findall(text))
                if bad >= 20 and bad > 0.3 * (bad + len(re.findall("[ء-ي]", text))):
                    garbled.add(page["number"])
        scanned = set(scanned) | garbled
        # 4b. pages whose text comes from OCR: ABBYY FineReader reads them when it is installed
        # (a text-less page only when Tesseract saw words on it: blank pages are not sent)
        fine_pages = sorted(n for n in scanned | {e for e in empty_pages if (ocr.get(e) or {}).get("words")}
                            if n in selected) if tools and tools.get("abbyy") else []
        fine_text = abbyy.read_pages(source, _sha(source), fine_pages, tools["abbyy"], ROOT / "work" / "cache" / "abbyy",
                                     log=log) if fine_pages else {}
        fine_error = fine_text.pop("error", None)
        native_sizes = Counter(round(l.get("size", 0) * 2) / 2 for p in pages if p["number"] not in scanned
                               for l in visible(p) if l.get("size"))
        body_guess = native_sizes.most_common(1)[0][0] if native_sizes else 12.0
        if fine_pages:
            log(f"  ABBYY FineReader text used for {sum(1 for n in fine_pages if fine_text.get(n))} of {len(fine_pages)} "
                "OCR page(s)")
        for number, used in page_repairs.items():  # report only repairs kept in the text (not on OCR'd pages)
            if number not in scanned:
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

        def word_reader(pdf_page, number):
            def reread(box):  # the word alone, a little padded, as one word (psm 8) with both models
                x0, y0, x1, y1 = box
                pad = max(y1 - y0, 4) * 0.35  # room for dots and marks above and below, not for neighbours
                clip = (x0 - 0.8, y0 - pad, x1 + 0.8, y1 + pad)
                found = []
                for model in ("ara", "script/Arabic"):
                    result = ocrwords.read_words(pdf_page, tools, cache, identity=f"{_sha(source)}:{number}",
                                                 model=model, psm=8, clip=clip, timeout=60)
                    found.append(" ".join(w["text"] for w in result.get("words") or []))
                return found
            return reread
        for page in pages:
            number = page["number"]
            words = ocr.get(number, {}).get("words") or []
            check = glyphvote.GlyphVotes()
            agree = Counter()
            inserted = gaps = added = 0
            words2 = None  # the second OCR model, read only for pages with unreadable non-number words
            if number in scanned or number in empty_pages:
                if fine_text.get(number):  # an empty FineReader page falls through to Tesseract
                    lines = abbyy.page_lines(fine_text[number], doc[number - 1].rect, normalize_ocr, body_guess)
                    if number not in scanned:  # a text-less page: keep only lines of real words
                        lines = [l for l in lines if re.search("[ء-ي]{2}", l["text"])]
                    page["lines"] = lines
                    page["ocr_page"] = bool(lines)
                    page["ocr_engine"] = "abbyy"
                elif words:
                    lines = ocr_lines(words)
                    if number not in scanned:  # a text-less page: keep only confident lines of real words
                        lines = [l for l in lines if l["ocr_confidence"] >= 60
                                 and re.search("[ء-ي]{2}", l["text"])]
                    page["lines"] = lines
                    page["ocr_page"] = bool(lines)
                elif number in garbled:
                    # No OCR here, and the text layer is unreadable: keep nothing rather than call it OCR text.
                    page["lines"] = []
                elif number in scanned:
                    # No OCR here: keep the PDF's own (invisible) OCR layer, marked as OCR text.
                    page["lines"] = [{**l, "hidden": False, "source": "ocr", "ocr_origin": "pdf-text-layer"}
                                     for l in page["lines"] if l["text"].strip()]
                page["ocr_missing"] = not fine_text.get(number) and not words and (
                    tools is None or bool(ocr.get(number, {}).get("error")) or number not in ocr)
            else:
                for i, line in enumerate(page["lines"]):
                    if line.get("hidden") or not line["text"].strip():
                        continue
                    if glyphvote.unreadable(line["text"]):
                        if words2 is None and tools and any(
                                glyphvote.unreadable(g["text"]) and not re.search(r"\d", "".join(x["text"] for x in w))
                                for w in glyphvote.native_words(line) for g in w):
                            words2 = ocrwords.read_words(doc[number - 1], tools, cache, identity=f"{_sha(source)}:{number}",
                                                         model="script/Arabic").get("words") or []
                        line, n_ocr, n_gap, items = ocr_patch(line, words, words2,
                                                              reread=word_reader(doc[number - 1], number) if tools else None)
                        inserted += n_ocr
                        gaps += n_gap
                        word_log.extend({"pdf_page": number, **item} for item in items)
                    text, fixes, changes = textfix.fix_marks(line["text"])
                    for kind, fix in (("mirrored-brackets", textfix.fix_brackets),
                                      ("reading-order", textfix.fix_layout_text)):
                        fixed = fix(text)
                        if fixed != text:
                            fixes[kind] += 1
                            changes.append((text, fixed))
                            text = fixed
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
                             "likely_missing_text", "ocr_page", "ocr_engine"):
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
        for page in enriched["pages"]:  # a running header that was hidden as furniture is not page text: its gaps do not count
            page["gaps"] = sum(l["text"].count(GAP) for l in visible(page))
        # final, book-specific corrections: after every automatic repair and every step that rebuilds a
        # line's text from its glyphs (layout column splits, run-in heading splits)
        checked = {item["page"] for item in checked_pages or []}
        for page in enriched["pages"]:  # a person compared these pages with the image: OCR words are confirmed
            if page["number"] not in checked:
                continue
            page["checked"] = True
            for i, line in enumerate(page["lines"]):
                if line.get("source") == "ocr" or line.get("partial_ocr") or OCR_OPEN in line["text"]:
                    page["lines"][i] = {**line, "text": line["text"].replace(OCR_OPEN, "").replace(OCR_CLOSE, ""),
                                        "source": "checked" if line.get("source") == "ocr" else line.get("source"),
                                        "partial_ocr": False}
        correction_report = textfix.apply_corrections(enriched["pages"], corrections or [])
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
        paragraph_report = paragraph_overrides(enriched["pages"], paragraphs or [], decisions)
        for item in paragraph_report:
            if not item["applied"]:
                log(f"  paragraph override not applied (text not found): page {item['page']} {item['text']!r}")
        # Only a title read from the pages drives the v17 title/cover detection: a supplied title can match a
        # later section title (e.g. «تعريف الحماية القضائية للمتضرر…» on p.17) and pull every earlier page
        # into the cover.
        config = {"title_ar": detected_title or "", "source_files": [], "articles_require_strong": True,
                  "footnote_size_ratio": cues["footnote_size_ratio"], "heading_font_cue": True,
                  "list_continuation": True, "sentence_continuation": True, "paragraph_gap_ratio": cues["paragraph_gap_ratio"]}
        assembled = assemble(config, enriched["pages"], decisions)
        for item, cells in zip(correction_report, fix_table_cells(assembled, corrections or [])):
            item["applied"] += cells
            item["applied_in_tables"] = cells
        for item in correction_report:
            if not item["applied"]:
                log(f"  correction not applied (text not found): {item['find']!r} in {item['file']}")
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
        "ocr_engine_pages": {"abbyy": sorted(n for n in fine_pages if fine_text.get(n))} if tools and tools.get("abbyy") else {},
        "ocr_engine_errors": [fine_error] if fine_error else [],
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
        "glyph_readings": [{k: g.get(k) for k in ("font", "gid", "text", "basis", "file")} for g in glyphs or []],
        "heading_overrides": heading_report,
        "paragraph_overrides": paragraph_report,
        "paragraph_candidates": [{k: i.get(k) for k in ("kind", "page", "line", "text")} for i in assembled["issues"]
                                 if i["kind"] in ("paragraph-boundary", "short-line-paragraph-break")],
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
