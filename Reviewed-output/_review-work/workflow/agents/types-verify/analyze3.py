import html
import json
import re
from collections import Counter
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
OUT = Path(__file__).parent
raw = next(bundle.glob("*.md")).read_bytes().decode("utf-8")
lines = raw.split("\n")
full = html.unescape(raw)
s = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
r = json.loads((bundle / "_support" / "review.json").read_text(encoding="utf-8"))
out = []
P = out.append

P(f"'ء ' occurrences in unescaped md = {full.count('ء ')}")
P(f"'ء' followed by space or line end in span text = {len(re.findall(r'ء(?= |</span>)', full))}")
P(f"word-final ء (letter+ء then non-letter) = {len(re.findall(r'[\u0621-\u064A]ء(?![\u0621-\u064A])', full))}")
P(f"'[' count = {full.count('[')}  '…' = {full.count('…')}  '...' = {full.count('...')}")

# printed page numbers
span_re = re.compile(r'<span dir="auto">(.*)</span>\s*$')
found = []
for pg in s["pages"]:
    n = pg["pdf_page"]
    a, b = pg["markdown_lines"]
    txt = " ".join(html.unescape(m.group(1)) for l in lines[a - 1:b] if (m := span_re.search(l.rstrip("\r"))))
    num = str(47 + n)
    if re.search(rf"(?<!\d){num}(?!\d)", txt):
        found.append((n, num))
P(f"pages whose own printed number (47+n) appears as a standalone number in md section: {found}")

# H1 vs filename
P(f"H1 = {lines[0].rstrip()!r}")
P(f"source_name = {r['source_name']!r}")

# قاضى codepoints
P(f"md line 11 codepoints of first word: {[hex(ord(c)) for c in html.unescape(span_re.search(lines[10].rstrip(chr(13))).group(1)).split()[0]]}")
P(f"md line 72 'يعنى' codepoints: {[hex(ord(c)) for c in 'يعنى' if 'يعنى' in full]}")

# slug via infinite clip
d = pymupdf.open(str(bundle / "_support" / "source.pdf"))
hits = []
for p in d:
    t = p.get_text("text", clip=pymupdf.INFINITE_RECT(), flags=0)
    if "indd" in t or "Diwan" in t:
        hits.append(p.number + 1)
P(f"slug via INFINITE_RECT on pages: {hits[:40]} (count {len(hits)})")
if hits:
    t = d[hits[0] - 1].get_text("text", clip=pymupdf.INFINITE_RECT(), flags=0)
    P(f"slug line sample: {[l for l in t.splitlines() if 'indd' in l or 'Diwan' in l]}")
    # location of slug
    for b in d[hits[0] - 1].get_text("dict", clip=pymupdf.INFINITE_RECT(), flags=0)["blocks"]:
        for ln in b.get("lines", []):
            tt = "".join(sp["text"] for sp in ln["spans"])
            if "indd" in tt or "Diwan" in tt:
                P(f"slug bbox {ln['bbox']} page rect {d[hits[0]-1].rect} mediabox {d[hits[0]-1].mediabox}")

# primary_native p20 replacement-char contexts
pn = r["pages"][19]["primary_native"]
ctx = Counter()
for m in re.finditer("\ufffd(.)", pn):
    ctx[m.group(1)] += 1
P(f"p20 primary_native: U+FFFD count={pn.count(chr(0xFFFD))}; following chars: {dict(ctx)}")
words_fffd = re.findall(r"\S*\ufffd\S*", pn)
P(f"sample words with U+FFFD: {words_fffd[:40]}")
P(f"p20 primary_native Arabic comma={pn.count('،')} ascii comma={pn.count(',')} harakat={sum(1 for c in pn if 0x064B <= ord(c) <= 0x0652)}")
for probe in ["ل تتقيد", "المتناع", "العترا", "أاولً", "ال�صتفادة", "والمؤويد", "ه�"]:
    P(f"  probe {probe!r} in p20 primary_native: {probe in pn}")
# lengths of all 12 primary_native pages
P("primary_native lengths: " + str({pg['page']: len(pg['primary_native']) for pg in r['pages'] if pg.get('primary_native')}))

# raw PyMuPDF text layer: letter identity behind junk prefixes on p20
t20 = d[19].get_text("text")
P("p20 pymupdf: prefixed letters: " + str(Counter(re.findall(r"[{}|z6789ùûüSV]([سشصض])", t20))))

(OUT / "analysis3.txt").write_text("\n".join(out), encoding="utf-8")
print("done")
