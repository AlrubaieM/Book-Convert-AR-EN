"""Heuristic: which PDF text-layer lines have no counterpart in the md page section."""
import html
import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
OUT = Path(__file__).parent
md = next(bundle.glob("*.md")).read_bytes().decode("utf-8").split("\n")
s = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
d = pymupdf.open(str(bundle / "_support" / "source.pdf"))
span_re = re.compile(r'<span dir="auto">(.*)</span>\s*$')

AR = re.compile(r"[\u0621-\u064A]+")


def norm_word(w: str) -> str:
    w = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", w)
    w = w.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    return w


def words(text: str):
    # text layer quirks: 'يف' is the ligature for 'في'; drop junk prefixes
    out = []
    for w in AR.findall(text):
        w = norm_word(w)
        if w == "يف":
            w = "في"
        if len(w) >= 3:
            out.append(w)
    return out


def md_page_words(n):
    a, b = s["pages"][n - 1]["markdown_lines"]
    ws = set()
    for l in md[a - 1:b]:
        m = span_re.search(l.rstrip("\r"))
        if m:
            for w in words(html.unescape(m.group(1))):
                ws.add(w)
    return ws


def letters_skeleton(w):
    # compare on a skeleton tolerant to the text-layer's broken glyph maps
    return re.sub(r"[اويى]", "", w)


report = []
total_lines = 0
missing_lines = 0
missing_words = 0
total_words = 0
for p in d:
    n = p.number + 1
    mw = md_page_words(n)
    mskel = {letters_skeleton(w) for w in mw}
    blocks = p.get_text("dict")["blocks"]
    for b in blocks:
        for ln in b.get("lines", []):
            t = "".join(sp["text"] for sp in ln["spans"])
            if not t.strip():
                continue
            if "مجلة ديوان المظالم" in t or "جمادى" in t or "السنة" in t and "العدد" in t:
                continue
            ws = words(t)
            if len(ws) == 0:
                continue
            total_lines += 1
            total_words += len(ws)
            hit = sum(1 for w in ws if w in mw or letters_skeleton(w) in mskel)
            frac = hit / len(ws)
            if frac < 0.34:
                missing_lines += 1
                missing_words += len(ws)
                report.append(f"p{n:02d} y={ln['bbox'][1]:6.1f} words={len(ws):2d} hit={hit:2d} | {t.strip()[:110]}")

report.insert(0, f"lines considered={total_lines} words={total_words}; lines with <34% md word hits={missing_lines} (words {missing_words})")
(OUT / "linematch.txt").write_text("\n".join(report), encoding="utf-8")
print(report[0])
