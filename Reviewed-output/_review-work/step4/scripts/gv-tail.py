

def glyph_font(glyph: dict) -> str:
    """Full font identity including the subset tag: subsets renumber glyph ids, so they are never pooled."""
    return glyph.get("font_identity") or glyph.get("font") or ""


def font_family(glyph: dict) -> str:
    """Font name without the subset tag (for curated profiles, which name fonts)."""
    return glyph_font(glyph).split("+")[-1]


def native_words(line: dict) -> list[list[dict]]:
    """Glyph runs between spaces, in logical order."""
    words, current = [], []
    for glyph in line.get("logical_glyphs") or line.get("glyphs") or []:
        if glyph.get("text", "") == "":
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
            prefix, suffix = "".join(keys[:i]), "".join(keys[i + span:])
            if len(target) < len(prefix) + len(suffix) or not (target.startswith(prefix) and target.endswith(suffix)):
                continue
            middle = target[len(prefix):len(target) - len(suffix)]
            if middle == "".join(keys[i:i + span]) or not ALLOWED.fullmatch(middle):
                continue
            found.append((ident_of(glyphs[i:i + span]), middle))
    return found


def _kinds(text: str) -> tuple[str, str, str]:
    letters = "".join(c for c in text if c.isalpha())
    digits = "".join(c for c in text if c.isdigit())
    other = "".join(c for c in text if not (c.isalnum() or c.isspace()))
    return letters, digits, other


CONFUSABLE = [set("يى"), set("ةه"), set("أإآا"), set("ؤو"), set("ئي")]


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
    if len(old_l) == len(new_l) == 1 and any({old_l, new_l} <= group for group in CONFUSABLE):
        return False
    return True


def simulate(glyphs: list[tuple], rules: dict) -> str:
    """The word's comparison key after applying ``rules`` the way apply() does."""
    out, i = [], 0
    while i < len(glyphs):
        if i + 1 < len(glyphs):
            pair = (glyphs[i], glyphs[i + 1])
            general = ((glyphs[i][0], None, glyphs[i][2]), (glyphs[i + 1][0], None, glyphs[i + 1][2]))
            rule = rules.get(pair) or rules.get(general)
            if rule:
                out.append(rule["text"])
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
            stats["compared"] += 1
            if [c for c in native if c.isalpha()] == [c for c in target if c.isalpha()]:
                stats["matched"] += 1
            idents = ident_of(glyphs)
            self.words.append((idents, target))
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
            if not broken:
                if any(has_marks(text) for _, _, text in ident):
                    continue  # never overwrite diacritics with OCR's mark-free reading
                if not letter_change(key("".join(t for _, _, t in ident)), reading, weight, total):
                    continue
            need_votes, need_share = (min_votes, share) if broken else (strict_votes, strict_share)
            if weight >= need_votes and weight / total >= need_share:
                adopted[ident] = {"text": reading, "votes": round(weight, 2), "observations": round(total, 2),
                                  "examples": self.examples[ident]}
        return adopted

    def _score(self, rules: dict, words: list) -> int:
        return sum(simulate(idents, rules) == target for idents, target in words)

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
            if self._score(trial, words) >= self._score(adopted, words) + 3:
                adopted = trial
        return adopted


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
            general = tuple((f, None, t) for f, _, t in pair)
            hit = pair if pair in rules else general if general in rules else None
            if hit:
                nxt = glyphs[i + 1]
                g["repaired_from"], nxt["repaired_from"] = g["text"], nxt["text"]
                g["text"], nxt["text"] = rules[hit]["text"], ""
                used.append(hit)
                i += 2
                continue
        single = ident_of([g])
        if single in rules:
            g["repaired_from"], g["text"] = g["text"], rules[single]["text"]
            used.append(single)
        i += 1
    if not used:
        return line, []
    copy["text"] = line_text(glyphs)
    copy["repaired"] = True
    return copy, used
