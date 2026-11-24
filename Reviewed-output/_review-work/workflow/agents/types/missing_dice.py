"""Estimate printed body lines with no counterpart in the md, using the PDF's own
(visually-ordered, glyph-garbled) text layer. Words are compared by an anagram
signature (sorted folded Arabic letters), which survives the layer's local
letter swaps (امل/الم, مب/بم, يف/في) and stray digits/symbols."""
import html
import re
from collections import Counter
from pathlib import Path

import pymupdf

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Types of Administrative Decisions and Criteria for Distinguishing Them")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\types")

md_text = next(BUNDLE.glob("*.md")).read_bytes().decode("utf-8")
lines = md_text.split("\r\n")
anchors = {}
for i, ln in enumerate(lines):
    m = re.match(r'<a id="pdf-page-(\d+)"></a>', ln)
    if m:
        anchors[int(m.group(1))] = i
order = sorted(anchors)


def md_page_lines(p):
    s = anchors[p]
    nxt = [q for q in order if q > p]
    e = anchors[nxt[0]] if nxt else len(lines)
    out = []
    for l in lines[s:e]:
        for sp in re.findall(r'<span dir="auto">(.*?)</span>', l):
            out.append(html.unescape(re.sub(r"<[^>]+>", "", sp)))
    return out


FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ء": ""})


def sigs(s):
    out = Counter()
    for w in s.split():
        w = "".join(c for c in w.translate(FOLD) if "\u0621" <= c <= "\u064A")
        if len(w) >= 2:
            out["".join(sorted(w))] += 1
    return out


def dice(a, b):
    if not a or not b:
        return 0.0
    return 2 * sum((a & b).values()) / (sum(a.values()) + sum(b.values()))


def recall(a, b):
    # share of text-layer words (a) found in md line (b)
    if not a:
        return 0.0
    return sum((a & b).values()) / sum(a.values())


doc = pymupdf.open(BUNDLE / "_support" / "source.pdf")
rows = []
tot = miss_n = 0
words_missing = 0
words_total = 0
for p in order:
    page = doc[p - 1]
    tl = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(sp["text"] for sp in ln["spans"]).strip()
            if t:
                tl.append(t)
    body = [t for t in tl if "مجلة ديوان المظالم" not in t and "السنة" not in t]
    mdl = md_page_lines(p)
    mds = [sigs(x) for x in mdl]
    pairs = [mds[i] + mds[i + 1] for i in range(len(mds) - 1)]
    for t in body:
        s = sigs(t)
        n = sum(s.values())
        if n < 1:
            continue
        tot += 1
        words_total += n
        best_r = max((dice(s, m) for m in mds + pairs), default=0)
        rows.append((p, round(best_r, 2), n, t))
        if best_r < 0.3:
            miss_n += 1
            words_missing += n

with open(OUT / "missing_dice.txt", "w", encoding="utf-8") as f:
    f.write(f"text-layer body lines (>=2 words): {tot}; lines with word-recall<0.25 in any md line/pair: {miss_n}\n")
    f.write(f"words in those lines: {words_missing} of {words_total}\n")
    hist = Counter(int(r[1] * 10) for r in rows)
    f.write("recall histogram (decile: count): " + str(sorted(hist.items())) + "\n\n")
    for p, r, n, t in rows:
        if r < 0.45:
            f.write(f"p{p} recall={r} words={n} | {t}\n")
print("ok")

