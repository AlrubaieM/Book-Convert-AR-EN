"""Dump native text layer of a PDF page: lines with bbox and spans with font names."""
import sys
from pathlib import Path

import pymupdf

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")

doc = pymupdf.open(BUNDLE / "_support" / "source.pdf")
page_no = int(sys.argv[1])
p = doc[page_no - 1]
out = []
d = p.get_text("dict")
for b in d["blocks"]:
    if b.get("type") != 0:
        out.append(f"[image block] bbox={tuple(round(v,1) for v in b['bbox'])}")
        continue
    for ln in b["lines"]:
        bb = tuple(round(v, 1) for v in ln["bbox"])
        spans = []
        for s in ln["spans"]:
            spans.append(f"<{s['font']}|{round(s['size'],1)}>{s['text']!r}")
        out.append(f"line bbox={bb} dir={tuple(round(v,2) for v in ln['dir'])}: " + " ".join(spans))
out.append("---- plain text (sort=False) ----")
out.append(p.get_text("text"))
out.append("---- drawings count ----")
out.append(str(len(p.get_drawings())))
txt = "\n".join(out)
(OUT / f"tl_p{page_no:03d}.txt").write_text(txt, encoding="utf-8")
print(txt)
