"""Curated glyph profiles and impossible-diacritic repairs for native PDF lines.

Both kinds of repair are counted so structure.json can list what was changed.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from pathlib import Path
import re
import unicodedata as ud

import yaml

from glyphvote import font_family, line_text

PRIVATE_USE = re.compile("[-]")
TANWEEN = "ًٌٍ"
MARKS = "ً-ْٰ"
WORD = re.compile("[ء-يً-ْٰـ]+")
LETTERS = re.compile("[ء-غف-ي]")
DOUBLED = re.compile("([" + MARKS + r"])\1+")
LA = ("لا", "ولا", "فلا", "إلا", "وإلا", "ألا")  # particles that never take tanween


def load_profile(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules = [{**rule, "pattern": re.compile(rule["font"])} for rule in data.get("rules", [])]
    for rule in rules:
        if "sequence" in rule and len(rule["sequence"]) != len(rule["text"]):
            raise ValueError(f"glyph profile sequence and text differ in length: {rule['sequence']}")
    return rules


def _matches(rule: dict, glyph: dict) -> bool:
    if not rule["pattern"].search(font_family(glyph)):
        return False
    if rule.get("gid") is not None and glyph.get("gid") != rule["gid"]:
        return False
    if "from" in rule:
        return ud.normalize("NFC", glyph.get("text", "")) == ud.normalize("NFC", rule["from"])
    char = rule.get("char")
    if char == "any":
        return bool(glyph.get("text", "").strip())
    if char == "any-private-use":
        return bool(PRIVATE_USE.search(glyph.get("text", "")))
    return bool(char) and char in glyph.get("text", "")


def _sequence_hits(word: list[dict], rule: dict) -> bool:
    """A sequence rule matches the start of a word: same font family, same glyph texts, then letters."""
    seq = rule["sequence"]
    if len(word) <= len(seq) - 1 or not all(rule["pattern"].search(font_family(g)) for g in word[:len(seq)]):
        return False
    if rule.get("whole_word") and len(word) != len(seq):
        return False
    if [ud.normalize("NFC", g["text"]) for g in word[:len(seq)]] != [ud.normalize("NFC", t) for t in seq]:
        return False
    rest = "".join(g["text"] for g in word[len(seq):])
    if len(LETTERS.findall(rest)) < rule.get("min_letters_after", 0 if rule.get("whole_word") else 1):
        return False
    return not (rule.get("not_followed_by") and re.match(rule["not_followed_by"], rest))


def apply_profile(line: dict, rules: list[dict]) -> tuple[dict, Counter]:
    """Apply curated single-glyph rules and word-start glyph-sequence rules."""
    from glyphvote import native_words

    used = Counter()
    glyphs = line.get("logical_glyphs") or line.get("glyphs") or []
    singles = [r for r in rules if "sequence" not in r]
    sequences = [r for r in rules if "sequence" in r]
    hits = [(i, rule) for i, g in enumerate(glyphs) for rule in singles if _matches(rule, g)]
    seq_hits = [(n, rule) for n, word in enumerate(native_words(line)) for rule in sequences
                if _sequence_hits(word, rule)] if sequences else []
    if not hits and not seq_hits:
        return line, used
    copy = deepcopy(line)
    glyphs = copy.get("logical_glyphs") or copy.get("glyphs")
    for i, rule in hits:
        glyph = glyphs[i]
        glyph["repaired_from"] = glyph["text"]
        glyph["text"] = rule["text"]
        used[(rule["font"], rule.get("gid"), rule.get("from", rule.get("char")), rule["text"])] += 1
    words = native_words(copy)
    for n, rule in seq_hits:
        for glyph, text in zip(words[n], rule["text"]):
            glyph["repaired_from"] = glyph["text"]
            glyph["text"] = text
        used[(rule["font"], None, "".join(rule["sequence"]), "".join(rule["text"]))] += 1
    copy["text"] = line_text(glyphs)
    copy["repaired"] = True
    return copy, used


def load_book_data(folder: Path, source_sha256: str, only: str | None = None) -> dict:
    """Everything a book's correction files (config/corrections/*.yaml) give for this exact source.

    Keys: corrections (find/replace), supplied (transcriptions of text that is only drawn, e.g. a
    calligraphic title page), headings, paragraphs (break|join at a line), glyphs (the reading of one
    font glyph that has no Unicode mapping, checked on the page images: {font, gid, text, basis}; given
    to the PDF reader, so a mark is attached to its letter), checked_pages (pages whose text a person
    compared with the page image: {page, basis}), title_ar, authors. Files whose
    source_sha256 differs are ignored.
    """
    result = {"corrections": [], "supplied": [], "headings": [], "paragraphs": [], "glyphs": [], "title_ar": None,
              "authors": [], "checked_pages": []}
    for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        if only and path.name != only:
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if data.get("source_sha256") != source_sha256:
            continue
        result["corrections"] += [{**item, "file": path.name} for item in data.get("corrections", [])]
        for item in data.get("supplied", []):
            if not isinstance(item.get("lines"), list) or not item.get("page") or not item.get("basis"):
                raise ValueError(f"{path.name}: each supplied entry needs page, lines and basis")
            result["supplied"].append({**item, "file": path.name})
        for item in data.get("headings", []):
            if item.get("role") not in ("body", "heading") or not item.get("page") or not item.get("text"):
                raise ValueError(f"{path.name}: each headings entry needs page, text and role body|heading")
            result["headings"].append({**item, "file": path.name})
        for item in data.get("paragraphs", []):
            if item.get("action") not in ("break", "join") or not item.get("page") or not item.get("text"):
                raise ValueError(f"{path.name}: each paragraphs entry needs page, text and action break|join")
            result["paragraphs"].append({**item, "file": path.name})
        for item in data.get("glyphs", []):
            if not item.get("font") or not isinstance(item.get("gid"), int) or not isinstance(item.get("text"), str) or not item.get("basis"):
                raise ValueError(f"{path.name}: each glyphs entry needs font, gid (a number), text and basis")
            result["glyphs"].append({**item, "file": path.name})
        for item in data.get("checked_pages", []):
            if not isinstance(item.get("page"), int) or not item.get("basis"):
                raise ValueError(f"{path.name}: each checked_pages entry needs page (a number) and basis")
            result["checked_pages"].append({**item, "file": path.name})
        result["title_ar"] = data.get("title_ar") or result["title_ar"]
        result["authors"] += [a for a in data.get("authors", []) if a not in result["authors"]]
    return result


def load_corrections(folder: Path, source_sha256: str) -> list[dict]:
    """Book-specific final corrections (config/corrections/*.yaml) bound to the source SHA-256."""
    return load_book_data(folder, source_sha256)["corrections"]


def apply_supplied(pages: list[dict], supplied: list[dict], body_size: float) -> list[dict]:
    """Add transcribed lines for text that exists only as drawing (marked ⟦TRANSCRIBED⟧ in the Markdown).

    replace_page: the page's text layer is replaced (it held only fragments such as a lone «105»);
    before: the lines go just above the first line containing that text; otherwise at the page end.
    """
    report = []
    for item in supplied:
        page = next((p for p in pages if p["number"] == item["page"]), None)
        if page is None:
            report.append({**_brief(item), "applied": 0})
            continue
        # Slightly off the body size, so these synthetic lines never shift the body-text calibration
        # (column edges, paragraph gaps) that structure.assemble learns from real body lines.
        size, step = round(body_size + 1.0, 1), body_size * 2.5
        anchor_at = None
        if item.get("replace_page"):
            for line in page["lines"]:
                line.update(hidden=True, replaced_by_transcription=True, text="")
            top = page["height"] * 0.15
            # many lines (a table of contents) must still fit between the header and footer bands, or the
            # last ones land below the page and are read as footnotes or furniture
            step = min(step, page["height"] * 0.72 / max(len(item["lines"]), 1))
        elif item.get("before"):
            anchor_at = next((n for n, l in enumerate(page["lines"]) if item["before"] in l["text"]), None)
            if anchor_at is None:
                report.append({**_brief(item), "applied": 0})
                continue
            top = page["lines"][anchor_at]["top"] - step * len(item["lines"])
        else:
            top = max([l["bottom"] for l in page["lines"] if not l.get("hidden")] or [page["height"] * 0.15]) + step
        new = []
        for n, text in enumerate(item["lines"]):
            y = top + n * step
            width = min(page["width"] * 0.8, len(text) * size * 0.45)
            new.append({"text": ud.normalize("NFC", text), "x0": (page["width"] - width) / 2,
                        "x1": (page["width"] + width) / 2, "top": y, "bottom": y + size, "baseline": y + size,
                        "size": size, "font": "TRANSCRIBED", "bold": False, "glyphs": [], "logical_glyphs": [],
                        "source": "supplied", "basis": item["basis"]})
        at = anchor_at if anchor_at is not None else len(page["lines"])
        page["lines"][at:at] = new
        report.append({**_brief(item), "applied": len(new)})
    return report


def _brief(item: dict) -> dict:
    return {"page": item["page"], "lines": item["lines"], "basis": item["basis"], "file": item["file"],
            "mode": "replace-page" if item.get("replace_page") else "before" if item.get("before") else "end"}


WORD_EDGE_BEFORE = r"(?<![\wؐ-ًؚ-ٰٟۖ-ۭ])"
WORD_EDGE_AFTER = r"(?![\wؐ-ًؚ-ٰٟۖ-ۭ])"


def correction_pattern(item: dict) -> re.Pattern | None:
    """The pattern of one correction: `regex: true` takes `find` as a regular expression (`replace`
    may use \\1); otherwise `find` is literal text, found also when stretched by tatweel («بالرفـــض»
    by «بالرفض»), and `whole_word: true` matches it only as a whole word («با» but not «الباب»)."""
    if item.get("regex"):
        return re.compile(item["find"])
    letters = item["find"].replace("ـ", "")
    if not letters:
        return None
    body = "ـ*".join(re.escape(c) for c in letters)
    return re.compile(WORD_EDGE_BEFORE + body + WORD_EDGE_AFTER if item.get("whole_word") else body)


def apply_corrections(pages: list[dict], corrections: list[dict]) -> list[dict]:
    """Replace exact text in final page lines; return a report with how often each correction applied.

    A correction names `find` and `replace` (and optionally `page`); it runs after every automatic
    repair, so it can fix what no rule can (a letter missing from the text layer). It never touches
    text marked as OCR, and a correction that finds nothing is reported, not ignored.
    """
    report = []
    for item in corrections:
        count = 0
        pattern = correction_pattern(item)
        for page in pages:
            if item.get("page") and page["number"] != item["page"]:
                continue
            for i, line in enumerate(page["lines"]):
                if line.get("hidden") or line.get("source") == "ocr" or not pattern or not pattern.search(line["text"]):
                    continue
                replacement = item["replace"]
                if item.get("transcribed"):  # read from the page image, not from the text layer: marked as such
                    replacement = f"⟦TRANSCRIBED⟧{replacement}⟦/TRANSCRIBED⟧"
                if item.get("regex"):
                    text, n = pattern.subn(lambda m, r=replacement: m.expand(r), line["text"])
                else:
                    text, n = pattern.subn(lambda _m, r=replacement: r, line["text"])
                count += n
                if n and not text.strip() and item.get("drop_line"):  # `drop_line: true`: the emptied line goes
                    page["lines"][i] = {**line, "text": "", "hidden": True, "repaired": True, "corrected": True}
                    continue
                page["lines"][i] = {**line, "text": text, "repaired": True, "corrected": True,
                                    "partial_transcribed": bool(item.get("transcribed")) or line.get("partial_transcribed", False),
                                    "gap": "⟦?⟧" in text}
        report.append({"find": item["find"], "replace": item["replace"], "page": item.get("page"),
                       "transcribed": bool(item.get("transcribed")), "basis": item.get("basis"),
                       "file": item["file"], "applied": count})
    return report


def _balanced(text: str) -> bool | None:
    """True if the round brackets nest properly, False if not, None if there are none."""
    depth, seen = 0, False
    for char in text:
        if char in "()":
            seen = True
            depth += 1 if char == "(" else -1
            if depth < 0:
                return False
    return depth == 0 if seen else None


HYPHEN_NUMBERS = re.compile(r"(?<![\d/:])(?<!\d\.)\d{1,4}(?:[ \t]?[-–][ \t]?\d{1,4})+(?![\d/:]|\.\d)")


def _reading_order(match: re.Match) -> str:
    numbers = re.findall(r"\d+", match.group(0))
    values = [int(n) for n in numbers]
    if all(a > b for a, b in zip(values, values[1:])):  # «62-60», «41-40-39»: laid out right to left
        parts = re.split(r"(\d+)", match.group(0))
        it = iter(reversed(numbers))
        return "".join(next(it) if p.isdigit() else p for p in parts)
    return match.group(0)


def fix_layout_text(text: str) -> str:
    """Two text-layer faults of right-to-left lines, fixed on the line text.

    - U+FFEF is no character at all: fonts that map the final «ى» after a non-joining letter to it
      give «الدعو￯» for «الدعوى»; it becomes «ى».
    - Arabic-Indic numbers joined by a hyphen do not form one left-to-right run (a hyphen joins only
      Western digits), so a range printed «ص٦٠-٦٢» is laid out «٦٢-٦٠» and the text layer, read left to
      right, gives «62-60». A hyphen-joined sequence that runs strictly downward is a range or list laid
      out right to left: it is put back in reading order («60-62», «39-40-41»). Rising sequences and
      sequences joined by / . : (which do display left to right) are left as they are. This holds for a
    line of Arabic text and for a line of numbers alone; a line with Latin letters is left as it is.
    """
    if "￯" in text:
        text = text.replace("￯", "ى")
    # a line of numbers alone (the wrapped end of an Arabic footnote «.139-138», a table cell) is laid out
    # the same way; a line with Latin letters is left-to-right text and is left alone
    if ("-" in text or "–" in text) and (re.search("[ء-ي]", text) or not re.search("[A-Za-z]", text)):
        text = HYPHEN_NUMBERS.sub(_reading_order, text)
    return text


def fix_brackets(text: str) -> str:
    """Mirror round brackets that the PDF's text layer stored the wrong way round in Arabic text
    («)الفصل الأول(» → «(الفصل الأول)»): only when the line's brackets do not nest as written but
    nest exactly once swapped, and the line holds Arabic letters."""
    if "(" not in text or ")" not in text or _balanced(text) is not False or not re.search("[ء-ي]", text):
        return text
    swapped = text.translate(str.maketrans("()", ")("))
    if _balanced(swapped):
        return swapped
    # A line that also holds a pair printed the right way round («)عقود المشاركة( … (68845)»): turn only
    # the single pairs that open with «)» after a space or at the line start and close with «(»,
    # holding Arabic text that neither starts nor ends with a space («(الخطأ)و(الضرر)» has none).
    return MIRRORED_PAIR.sub(lambda m: "(" + m.group(1) + ")", text)


MIRRORED_PAIR = re.compile(r"(?:(?<=\s)|^)\)(?=\S)([^()\n]{0,80}?[ء-ي0-9][^()\n]{0,80}?)(?<=\S)\(")


def fix_marks(text: str) -> tuple[str, Counter, list]:
    """Remove or move diacritics that Arabic orthography never allows.

    Returns the new text, counts by kind, and (before, after) word pairs for the review file.
    - the same mark twice in a row («أولًًا» → «أولًا»);
    - tanween on the particle «لا» («لًا نبي» → «لا نبي»);
    - tanween with exactly one letter after it (not alef/alef maqsura) is a mark extracted one
      position early: it is moved after that letter («كتاًب» → «كتابً»);
    - tanween with two or more letters after it in the same word is deleted («حالًات» → «حالات»);
      tanween fath before a final alef or alef maqsura is its normal seat and is kept.
    """
    counts, changes = Counter(), []

    def word(match):
        original = match.group(0)
        w = DOUBLED.sub(r"\1", original)
        if w != original:
            counts["doubled-mark"] += 1
        base = "".join(LETTERS.findall(w))
        out, carry = [], ""
        for i, char in enumerate(w):
            if char in TANWEEN:
                rest = "".join(LETTERS.findall(w[i + 1:]))
                if base in LA:
                    counts["tanween-on-la"] += 1
                    continue
                if rest == "" or (char == "ً" and rest in ("ا", "ى")):
                    out.append(char)
                elif len(rest) == 1:
                    counts["tanween-moved"] += 1
                    carry = char
                else:
                    counts["tanween-inside-word"] += 1
                continue
            out.append(char)
        if carry:
            out.append(carry)
        result = "".join(out)
        if result != original:
            changes.append((original, result))
        return result

    return WORD.sub(word, text), counts, changes
