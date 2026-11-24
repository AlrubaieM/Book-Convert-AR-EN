"""Line-to-line matching of PDF text-layer lines vs md lines (same page +/- 1),
using bag-of-letters word signatures that tolerate the text layer's reversed ligature pairs."""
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
TR = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ء": ""})


def sigs(text: str, keep_digits=False):
    t = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", text)
    t = re.sub(r"[^\u0621-\u064A\s]", "", t)  # drop junk prefixes, digits, punctuation
    out = []
    for w in t.split():
        w = w.translate(TR)
        if len(w) >= 2:
            out.append("".join(sorted(w)))
    return out


md_lines_by_page = {}
for pg in s["pages"]:
    a, b = pg["markdown_lines"]
    L = []
    for l in md[a - 1:b]:
        m = span_re.search(l.rstrip("\r"))
        if m:
            L.append(set(sigs(html.unescape(m.group(1)))))
    md_lines_by_page[pg["pdf_page"]] = L

flagged = []
total = 0
total_words = 0
miss_words = 0
for p in d:
    n = p.number + 1
    cands = []
    for k in (n - 1, n, n + 1):
        cands += md_lines_by_page.get(k, [])
    for b in p.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(sp["text"] for sp in ln["spans"]).strip()
            if not t or "مجلة ديوان المظالم" in t or "جمادى" in t:
                continue
            ws = sigs(t)
            if not ws:
                continue
            total += 1
            total_words += len(t.split())
            wset = set(ws)
            best = 0.0
            for c in cands:
                if not c:
                    continue
                inter = len(wset & c)
                score = inter / len(wset)
                best = max(best, score)
            if best < 0.5:
                flagged.append((n, ln["bbox"][1], len(ws), best, t))
                miss_words += len(t.split())

rep = [f"lines={total} words~{total_words}; flagged (best line overlap <50%)={len(flagged)} words~{miss_words}"]
for n, y, k, best, t in flagged:
    rep.append(f"p{n:02d} y={y:6.1f} w={k:2d} best={best:.2f} | {t[:110]}")
(OUT / "linematch2.txt").write_text("\n".join(rep), encoding="utf-8")
print(rep[0])
