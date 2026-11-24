import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pymupdf

PROJ = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
ROOT = PROJ / "output"
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
OUT = Path(__file__).parent
pdf_path = bundle / "_support" / "source.pdf"
out = []
P = out.append

d = pymupdf.open(str(pdf_path))
P(f"metadata: {d.metadata}")
P(f"page count: {d.page_count}")
fonts = Counter()
img_pages = {}
for p in d:
    for f in p.get_fonts(full=True):
        fonts[(f[3], f[1], f[2])] += 1
    ims = p.get_images(full=True)
    if ims:
        img_pages[p.number + 1] = len(ims)
P(f"fonts: {fonts.most_common()}")
P(f"pages with images: {img_pages}")

# text layer
alltext = []
for p in d:
    alltext.append(p.get_text("text"))
T = "\n".join(alltext)
P(f"text-layer chars: {len(T)}")
P(f"'indd' occurrences: {[m.group(0) for m in re.finditer(r'[^\n]{0,40}indd[^\n]{0,20}', T)][:5]}")
P(f"Arabic comma in text layer: {T.count(chr(0x060C))}  ascii comma: {T.count(',')}")
har = Counter(c for c in T if 0x064B <= ord(c) <= 0x0652)
names = {0x064B: 'fathatan', 0x064C: 'dammatan', 0x064D: 'kasratan', 0x064E: 'fatha', 0x064F: 'damma', 0x0650: 'kasra', 0x0651: 'shadda', 0x0652: 'sukun'}
P(f"harakat in text layer: total={sum(har.values())} " + str({names[ord(k)]: v for k, v in har.items()}))
toks = re.findall(r"\S+", T)
P(f"text-layer tokens: {len(toks)}")
P(f"standalone 'في' tokens: {sum(1 for t in toks if t == 'في')}")
fi_regex = len(re.findall(r"(?<![\u0621-\u064A\u064B-\u0652])في(?![\u0621-\u064A\u064B-\u0652])", T))
P(f"'في' regex word: {fi_regex}")
lines_nonempty = [l for l in T.split("\n") if l.strip()]
P(f"text-layer non-empty lines: {len(lines_nonempty)}")

# sample of p20 text layer
P("---- p20 text layer ----")
P(alltext[19])
P("---- p38 text layer ----")
P(alltext[37])
P("---- p37 text layer ----")
P(alltext[36])

# input original pdf hash
for f in (PROJ / "input").rglob("*.pdf"):
    h = hashlib.sha256(f.read_bytes()).hexdigest()
    P(f"input pdf: {f.name} sha256={h}")
P(f"bundle pdf sha256={hashlib.sha256(pdf_path.read_bytes()).hexdigest()}")

(OUT / "analysis_pdf.txt").write_text("\n".join(out), encoding="utf-8")
print("done")
