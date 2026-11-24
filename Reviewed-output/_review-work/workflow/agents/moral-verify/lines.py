"""Dump text lines with bboxes (as page fractions) for a PDF page.

usage: lines.py PAGE [FILTER]
"""
import sys
from pathlib import Path

import pymupdf

sys.stdout.reconfigure(encoding="utf-8")
BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Compensation for Moral Damage under the Civil Transactions Law")
page = int(sys.argv[1])
flt = sys.argv[2] if len(sys.argv) > 2 else None
d = pymupdf.open(BUNDLE / "_support" / "source.pdf")
p = d[page - 1]
W, H = p.rect.width, p.rect.height
td = p.get_text("dict")
for b in td["blocks"]:
    if b.get("type") != 0:
        print(f"[image block] y={b['bbox'][1]/H:.3f}-{b['bbox'][3]/H:.3f} x={b['bbox'][0]/W:.3f}-{b['bbox'][2]/W:.3f}")
        continue
    for ln in b["lines"]:
        txt = "".join(s["text"] for s in ln["spans"])
        if flt and flt not in txt:
            continue
        x0, y0, x1, y1 = ln["bbox"]
        sizes = sorted({round(s["size"], 1) for s in ln["spans"]})
        fonts = sorted({s["font"] for s in ln["spans"]})
        print(f"y={y0/H:.3f}-{y1/H:.3f} x={x0/W:.3f}-{x1/W:.3f} sz={sizes} f={fonts} | {txt}")
