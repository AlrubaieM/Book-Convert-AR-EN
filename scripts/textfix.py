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
    if [ud.normalize("NFC", g["text"]) for g in word[:len(seq)]] != [ud.normalize("NFC", t) for t in seq]:
        return False
    rest = "".join(g["text"] for g in word[len(seq):])
    if len(LETTERS.findall(rest)) < rule.get("min_letters_after", 1):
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


def load_corrections(folder: Path, source_sha256: str) -> list[dict]:
    """Book-specific final corrections (config/corrections/*.yaml) bound to the source SHA-256."""
    found = []
    for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if data.get("source_sha256") == source_sha256:
            found += [{**item, "file": path.name} for item in data.get("corrections", [])]
    return found


def apply_corrections(pages: list[dict], corrections: list[dict]) -> list[dict]:
    """Replace exact text in final page lines; return a report with how often each correction applied.

    A correction names `find` and `replace` (and optionally `page`); it runs after every automatic
    repair, so it can fix what no rule can (a letter missing from the text layer). It never touches
    text marked as OCR, and a correction that finds nothing is reported, not ignored.
    """
    report = []
    for item in corrections:
        count = 0
        for page in pages:
            if item.get("page") and page["number"] != item["page"]:
                continue
            for i, line in enumerate(page["lines"]):
                if line.get("hidden") or line.get("source") == "ocr" or item["find"] not in line["text"]:
                    continue
                count += line["text"].count(item["find"])
                page["lines"][i] = {**line, "text": line["text"].replace(item["find"], item["replace"]),
                                    "repaired": True, "corrected": True}
        report.append({"find": item["find"], "replace": item["replace"], "page": item.get("page"),
                       "basis": item.get("basis"), "file": item["file"], "applied": count})
    return report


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
