"""Learn per-font glyph readings from OCR votes, and apply them to native lines.

A PDF font sometimes maps a glyph to the wrong character (or to U+FFFD). The glyph id
is still the same shape everywhere in the book, so one correct reading fixes every
occurrence. Native words are matched with OCR words by position; when they differ and a
single glyph (or an unreadable glyph together with its neighbour) explains the
difference, that glyph id receives a vote. A reading is adopted only when it wins a
clear majority of all observations of that glyph id, so OCR noise on one word cannot
change the text. Diacritics are compared out and are never altered.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import re
import unicodedata as ud

UNREADABLE = re.compile(r"�|\(cid:\d+\)|[-]")
DIGITS = str.maketrans("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9", "01234567890123456789")
CONTROLS = re.compile("[­؜​-‏‪-‮⁠⁦-⁩﻿]")
# Short vowels, tanween, shadda, sukun and Quranic marks; hamza and madda stay (they are letters' parts).
HARAKAT = re.compile("[\u064b-\u0652\u0656-\u065f\u0670\u06d6-\u06ed\u08d3-\u08ff]")
ALLOWED = re.compile(r"[ء-غف-يٱ-ۓ٠-٩۰-۹0-9A-Za-z.,،؛:؟!()\[\]«»\"'/\-–]{0,3}")


def presentation(text: str) -> str:
    return "".join(ud.normalize("NFKC", c) if (0xFB50 <= ord(c) <= 0xFDFF or 0xFE70 <= ord(c) <= 0xFEFC)
                   and not (0xFDF0 <= ord(c) <= 0xFDFD and ord(c) != 0xFDF2) else c for c in text)


def key(text: str) -> str:
    """Comparison form: no marks, no tatweel, Western digits, same quotes and commas."""
    text = presentation(CONTROLS.sub("", text)).translate(DIGITS)
    text = HARAKAT.sub("", ud.normalize("NFC", text))
    text = text.replace("ـ", "").replace("ک", "ك").replace("ی", "ي").replace("ھ", "ه")
    return ud.normalize("NFC", text.replace("“", '"').replace("”", '"').replace("«", '"').replace("»", '"'))




def glyph_font(glyph: dict) -> str:
    """Font name without the subset tag.

    Subsets of one font (MONXOY+AXtManal, MRWWOY+AXtManal) normally keep the font's glyph ids,
    and a glyph identity also includes the glyph's own text, so only glyphs with the same font,
    id and mapped text are pooled; a subset that renumbered its glyphs would map them to other
    text and stay apart.
    """
    return (glyph.get("font_identity") or glyph.get("font") or "").split("+")[-1]


def font_family(glyph: dict) -> str:
    """Font name without the subset tag (for curated profiles, which name fonts)."""
    return glyph_font(glyph).split("+")[-1]


def native_words(line: dict) -> list[list[dict]]:
    """Glyph runs between spaces, in logical order."""
    words, current = [], []
    for glyph in line.get("logical_glyphs") or line.get("glyphs") or []:
        if glyph.get("text", "") == "":
            if glyph.get("font_reading") and "repaired_from" not in glyph:
                current.append(glyph)  # a letter the ToUnicode map gave as a space: it has a candidate reading
            continue  # a glyph emptied by a pair repair belongs to its word
        if not glyph["text"].strip():
            if current:
                words.append(current)
            current = []
        else:
            current.append(glyph)
    if current:
        words.append(current)
    return words


def box(glyphs: list[dict]) -> list[float]:
    return [min(g["x0"] for g in glyphs), min(g["top"] for g in glyphs),
            max(g["x1"] for g in glyphs), max(g["bottom"] for g in glyphs)]


def ocr_for(word_box, ocr_words: list[dict]) -> list[dict]:
    """OCR words whose centre falls inside the native word box (slightly enlarged)."""
    x0, y0, x1, y1 = word_box
    pad_x, pad_y = (x1 - x0) * 0.08 + 0.5, (y1 - y0) * 0.25 + 0.5
    found = [w for w in ocr_words
             if x0 - pad_x <= (w["bbox"][0] + w["bbox"][2]) / 2 <= x1 + pad_x
             and y0 - pad_y <= (w["bbox"][1] + w["bbox"][3]) / 2 <= y1 + pad_y]
    return sorted(found, key=lambda w: -w["bbox"][2])


def unreadable(text: str) -> bool:
    return bool(UNREADABLE.search(text))


def has_marks(text: str) -> bool:
    return any(ud.category(c) == "Mn" for c in text)


def ident_of(glyphs: list[dict]) -> tuple:
    return tuple((glyph_font(g), g.get("gid"), g["text"]) for g in glyphs)


def explanations(glyphs: list[dict], target: str) -> list[tuple[tuple, str]]:
    """Ways one glyph, or two adjacent glyphs, turn the native word into ``target``."""
    keys = [key(g["text"]) for g in glyphs]
    found = []
    for i in range(len(glyphs)):
        for span in ([1, 2] if i + 1 < len(glyphs) else [1]):
            if span == 2 and not all(keys[i:i + 2]):
                # A tatweel or a lone mark (empty comparison key) can carry a reading alone; pairing it
                # with a neighbour only multiplies the options and splits the votes («عــى» → «على»).
                continue
            prefix, suffix = "".join(keys[:i]), "".join(keys[i + span:])
            if len(target) < len(prefix) + len(suffix) or not (target.startswith(prefix) and target.endswith(suffix)):
                continue
            middle = target[len(prefix):len(target) - len(suffix)]
            if middle == "".join(keys[i:i + span]) or not ALLOWED.fullmatch(middle):
                continue
            option = (ident_of(glyphs[i:i + span]), middle)
            if option not in found:
                found.append(option)
    return found


SEATS = str.maketrans("أإآٱى", "ااااي")
WORDS_ONLY = re.compile(r"[^\w]")


def same_letters(native_text: str, native: str, target: str) -> bool:
    """Do the native word and its OCR reading have the same letters, allowing for OCR's own confusions?

    Hamza seats and ى/ي are folded (OCR confuses them, see CONFUSABLE), and an OCR «ء» that stands
    for the Arabic comma after the word («بها،» read «بهاء») is dropped.
    """
    nl = [c for c in native.translate(SEATS) if c.isalpha()]
    tl = [c for c in target.translate(SEATS) if c.isalpha()]
    if native_text.rstrip().endswith(("،", "؛")) and tl[-1:] == ["ء"] and nl[-1:] != ["ء"]:
        tl = tl[:-1]
    return nl == tl


def _kinds(text: str) -> tuple[str, str, str]:
    letters = "".join(c for c in text if c.isalpha())
    digits = "".join(c for c in text if c.isdigit())
    other = "".join(c for c in text if not (c.isalnum() or c.isspace()))
    return letters, digits, other


CONFUSABLE = [set("يى"), set("ةه"), set("ةت"), set("أإآا"), set("ؤو"), set("ئي")]


def letter_change(old: str, new: str, votes: float, observations: float) -> bool:
    """May a readable glyph's text be replaced? Only for a real change of letters.

    OCR misreads punctuation and digits far more often than PDF fonts mis-map them (it reads
    the Arabic comma as «.» or «ء», «(١)» as «)1(»), so a readable glyph keeps its punctuation
    and digits; deleting a readable glyph or swapping letters OCR itself confuses (ى/ي, ة/ه,
    hamza seats) is refused too. The one exception is a lone punctuation glyph that OCR reads as
    one digit in at least 20 places and 90 % of them (a font that maps its digits to brackets).
    """
    old_l, old_d, old_o = _kinds(old)
    new_l, new_d, new_o = _kinds(new)
    if not new:
        return False
    if not old_l and not old_d and old_o and len(new) == 1 and new.isdigit():
        return votes >= 20 and votes / observations >= 0.9
    if old_o != new_o or old_d != new_d or old_l == new_l or not new_l:
        return False
    if re.search("[A-Za-z]", old_l) or re.search("[A-Za-z]", new_l):
        return False  # the Arabic OCR model reads Latin text as Arabic letters («to» → «مغ»)
    if len(old_l) == len(new_l) and all(a == b or any({a, b} <= group for group in CONFUSABLE)
                                        for a, b in zip(old_l, new_l)):
        # only OCR-confusable letters differ («دأ→دا», «طة→طت»): OCR drops hamzas and reads ة as ت far
        # more often than a font mis-maps them, so the text layer is kept
        return False
    return True


def find_pair(rules: dict, a: tuple, b: tuple):
    """The rule for two adjacent glyphs: exact ids, then any first glyph of that text, then texts only."""
    for ident in ((a, b), ((a[0], None, a[2]), b), ((a[0], None, a[2]), (b[0], None, b[2]))):
        if ident in rules:
            return ident
    return None


def reading_with_marks(old: str, new: str) -> str:
    """A learned reading never drops the glyph's own diacritics: they are carried over."""
    marks = "".join(c for c in old if ud.category(c) == "Mn")
    return new + marks if marks and not has_marks(new) else new


def simulate(glyphs: list[tuple], rules: dict) -> str:
    """The word's comparison key after applying ``rules`` the way apply() does."""
    out, i = [], 0
    while i < len(glyphs):
        if i + 1 < len(glyphs):
            hit = find_pair(rules, glyphs[i], glyphs[i + 1])
            if hit:
                out.append(rules[hit]["text"])
                i += 2
                continue
        rule = rules.get((glyphs[i],))
        out.append(rule["text"] if rule else glyphs[i][2])
        i += 1
    return key("".join(out))


class GlyphVotes:
    def __init__(self):
        self.ok = Counter()
        self.votes = defaultdict(Counter)
        self.examples = defaultdict(list)
        self.words: list[tuple[tuple, str]] = []  # (glyph identities, OCR target) for validation
        self.font_readings: dict[tuple, str] = {}  # (ident,) → the embedded font cmap's reading (candidate)

    def observe(self, line: dict, ocr_words: list[dict], page: int) -> dict:
        """Record votes for one line; return its word-level agreement counts.

        ``matched`` counts letters only (OCR punctuation and digits are unreliable) and skips
        words that contain machine-repaired glyphs, so repairs learned from this OCR cannot
        raise the page's own agreement score.
        """
        stats = {"words": 0, "matched": 0, "compared": 0, "repaired_words": 0}
        for glyphs in native_words(line):
            if any(g.get("gid") is None for g in glyphs):
                continue
            stats["words"] += 1
            if any("repaired_from" in g for g in glyphs):
                stats["repaired_words"] += 1
                continue
            ocr = ocr_for(box(glyphs), ocr_words)
            if not ocr:
                continue
            native = key("".join(g["text"] for g in glyphs))
            target = key("".join(w["text"] for w in ocr))
            if not re.search(r"\w", native):
                continue
            if re.search("[ء-ي]", native):  # Latin words, dates and numbers: the Arabic OCR model cannot judge them
                stats["compared"] += 1
                if same_letters("".join(g["text"] for g in glyphs), native, target):
                    stats["matched"] += 1
            idents = ident_of(glyphs)
            self.words.append((idents, target))
            for g, ident in zip(glyphs, idents):
                if g.get("font_reading"):
                    self.font_readings[(ident,)] = g["font_reading"]
            if native == target:
                for ident in idents:
                    self.ok[(ident,)] += 1
                for pair in zip(idents, idents[1:]):
                    self.ok[pair] += 1
                continue
            options = explanations(glyphs, target)
            if not options or len(options) > 4:
                continue
            weight = 1 / len(options)
            for ident, middle in options:
                self.votes[ident][middle] += weight
                if len(self.examples[ident]) < 5:
                    self.examples[ident].append({"page": page, "native": "".join(g["text"] for g in glyphs),
                                                 "ocr": "".join(w["text"] for w in ocr)})
        return stats

    def _candidates(self, min_votes, share, strict_votes, strict_share) -> dict:
        adopted = {}
        for ident, counter in self.votes.items():
            reading, weight = max(counter.items(), key=lambda item: (item[1], item[0]))
            total = sum(counter.values()) + self.ok.get(ident, 0)
            broken = any(unreadable(text) for _, _, text in ident)
            if broken and len(ident) == 1 and not reading:
                continue  # deleting a lone unreadable glyph could glue two words; ocr_patch marks it instead
            if not broken:
                if len(ident) > 1 and any(has_marks(text) for _, _, text in ident):
                    continue  # a pair cannot say where the diacritics belong
                if not letter_change(key("".join(t for _, _, t in ident)), reading, weight, total):
                    continue
            need_votes, need_share = (min_votes, share) if broken else (strict_votes, strict_share)
            if weight >= need_votes and weight / total >= need_share:
                adopted[ident] = {"text": reading, "votes": round(weight, 2), "observations": round(total, 2),
                                  "examples": self.examples[ident]}
        return adopted

    def _score(self, rules: dict, words: list) -> float:
        """Exact matches count 1; near matches count by similarity, so partial fixes are credited."""
        from difflib import SequenceMatcher

        total = 0.0
        for idents, target in words:
            # Letters and digits only: OCR drops or misreads punctuation (the Arabic comma as «ء» or
            # nothing), so a font reading that turns «ن» back into «،» must not lose on punctuation.
            # A glyph left unreadable (U+FFFD, private use) still counts as a mismatch.
            got = WORDS_ONLY.sub("", UNREADABLE.sub("X", simulate(idents, rules)))
            want = WORDS_ONLY.sub("", target)
            total += 1.0 if got == want else 0.9 * SequenceMatcher(None, got, want, autojunk=False).ratio()
        return total

    def rules(self, *, min_votes: float = 3, share: float = 0.6, strict_votes: float = 5,
              strict_share: float = 0.75) -> dict[tuple, dict]:
        """Adopted readings: identity tuple -> {'text', 'votes', 'observations', 'examples'}.

        Candidates must pass the vote thresholds; then every rule must earn its place: it is
        dropped when the observed words match OCR at least as often without it (applied in the
        same order as apply()). A pair reading found for two or more glyph-id pairs of the same
        font is generalised to every pair with the same glyph texts in that font, if that also
        improves the match.
        """
        adopted = self._candidates(min_votes, share, strict_votes, strict_share)
        # A broken ToUnicode map (Word exports) with a sound embedded cmap: the cmap's reading is a
        # candidate for every such glyph, kept below only where this book's OCR words agree with it.
        for ident, reading in self.font_readings.items():
            if ident not in adopted:
                adopted[ident] = {"text": reading, "votes": 0, "observations": round(self.ok.get(ident, 0), 2),
                                  "examples": self.examples[ident], "basis": "embedded-font-cmap"}
        by_glyph = defaultdict(list)
        for n, (idents, _) in enumerate(self.words):
            for g in set(idents):
                by_glyph[g].append(n)

        def affected(ident):
            hits = set()
            for g in ident:
                if g[1] is None:
                    hits.update(n for n, (ids, _) in enumerate(self.words) if any((x[0], x[2]) == (g[0], g[2]) for x in ids))
                else:
                    hits.update(by_glyph.get(g, []))
            return [self.words[n] for n in sorted(hits)]

        for _ in range(3):
            changed = False
            for ident in sorted(adopted, key=lambda i: (adopted[i]["votes"], str(i))):
                words = affected(ident)
                without = {k: v for k, v in adopted.items() if k != ident}
                if self._score(without, words) >= self._score(adopted, words):
                    del adopted[ident]
                    changed = True
            if not changed:
                break
        groups = defaultdict(list)
        for ident, rule in adopted.items():
            if len(ident) == 2 and all(g[1] is not None for g in ident) and not any(unreadable(g[2]) for g in ident):
                groups[(ident[0][0], ident[0][2], ident[1][0], ident[1][2], rule["text"])].append(ident)
        for (f1, t1, f2, t2, text), members in groups.items():
            if len({m[0][1:2] + m[1][1:2] for m in members}) < 2:
                continue
            general = ((f1, None, t1), (f2, None, t2))
            trial = {**adopted, general: {"text": text, "votes": sum(adopted[m]["votes"] for m in members),
                                          "observations": sum(adopted[m]["observations"] for m in members),
                                          "examples": adopted[members[0]]["examples"], "generalised_from": len(members)}}
            words = affected(general)
            if self._score(trial, words) >= self._score(adopted, words) + 1.0:
                adopted = trial
        return self._font_defects(adopted, affected)

    def _font_defects(self, adopted: dict, affected) -> dict:
        """Extend two proven font defects to every glyph id of the same font family.

        - a hamza letter followed by a stray alef («أا», «إا», «آا»): once learned for one hamza
          letter in a font, the other hamza letters of that font family get the same reading;
        - a lam-alef ligature that the font maps to «ل» (learned as «ل» → «لا»): after a hamza
          letter it is the hamza ligature («أ» + ligature → «لأ»).
        Each extension is kept only if the observed words match OCR at least as well with it.
        """
        fonts = {g[0] for idents, _ in self.words for g in idents}
        trial = dict(adopted)
        stray = {ident[0][0] for ident, rule in adopted.items()
                 if len(ident) == 2 and ident[1][2] == "ا" and ident[0][2] in "أإآ" and rule["text"] == ident[0][2]}
        for base in stray:
            for font in (f for f in fonts if f.startswith(base) or base.startswith(f)):
                for hamza in "أإآ":
                    ident = ((font, None, hamza), (font, None, "ا"))
                    trial.setdefault(ident, {"text": hamza, "votes": 0, "observations": 0, "examples": [],
                                             "font_defect": "stray alef after hamza"})
        ligatures = [ident[0] for ident, rule in adopted.items()
                     if len(ident) == 1 and ident[0][2] == "ل" and rule["text"] == "لا"]
        for font, gid, text in ligatures:
            for hamza in "أإآ":
                ident = ((font, None, hamza), (font, gid, text))
                trial.setdefault(ident, {"text": "ل" + hamza, "votes": 0, "observations": 0, "examples": [],
                                         "font_defect": "lam-alef-hamza ligature"})
        for ident in [i for i in trial if i not in adopted]:
            words = affected(ident)
            without = {k: v for k, v in trial.items() if k != ident}
            if words and self._score(trial, words) < self._score(without, words):
                del trial[ident]
        return trial


def line_text(glyphs: list[dict]) -> str:
    text = "".join(g["text"] for g in glyphs)
    return ud.normalize("NFC", re.sub(r"[ \t]+", " ", CONTROLS.sub("", presentation(text)))).strip()


def apply(line: dict, rules: dict[tuple, dict]) -> tuple[dict, list[tuple]]:
    """Return a copy of ``line`` with adopted readings applied, and the identities used.

    Glyph dicts are shared between ``glyphs`` and ``logical_glyphs``; the copy keeps that
    sharing, so table cells built later from ``glyphs`` see the same repaired text.
    """
    if not rules or not (line.get("logical_glyphs") or line.get("glyphs")):
        return line, []
    copy = deepcopy(line)
    glyphs = copy.get("logical_glyphs") or copy.get("glyphs")
    used, i = [], 0
    while i < len(glyphs):
        g = glyphs[i]
        if i + 1 < len(glyphs):
            pair = ident_of(glyphs[i:i + 2])
            hit = find_pair(rules, pair[0], pair[1])
            if hit:
                nxt = glyphs[i + 1]
                g["repaired_from"], nxt["repaired_from"] = g["text"], nxt["text"]
                g["text"], nxt["text"] = rules[hit]["text"], ""
                used.append(hit)
                i += 2
                continue
        single = ident_of([g])
        bare = ((single[0][0], single[0][1], "".join(c for c in g["text"] if ud.category(c) != "Mn")),)
        hit = single if single in rules else bare if bare in rules and bare != single else None
        if hit:  # «لً» uses the rule learned for «ل»; its own diacritics are carried over
            g["repaired_from"], g["text"] = g["text"], reading_with_marks(g["text"], rules[hit]["text"])
            used.append(hit)
        i += 1
    if not used:
        return line, []
    copy["text"] = line_text(glyphs)
    copy["repaired"] = True
    return copy, used
