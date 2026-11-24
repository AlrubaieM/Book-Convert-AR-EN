"""Render crops of a PDF page.

usage: crop.py PAGE NSTRIPS [DPI] [x0f y0f x1f y1f name]
 - with NSTRIPS: horizontal strips across full width
 - with explicit fractions: one crop
"""
import sys
from pathlib import Path

import pymupdf

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Types of Administrative Decisions and Criteria for Distinguishing Them")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\types")

doc = pymupdf.open(BUNDLE / "_support" / "source.pdf")
page_no = int(sys.argv[1])
p = doc[page_no - 1]
r = p.rect
if len(sys.argv) >= 8:
    dpi = int(sys.argv[3])
    x0, y0, x1, y1 = (float(v) for v in sys.argv[4:8])
    name = sys.argv[8] if len(sys.argv) > 8 else "c"
    clip = pymupdf.Rect(r.width * x0, r.height * y0, r.width * x1, r.height * y1)
    out = OUT / f"p{page_no}-{name}.png"
    p.get_pixmap(dpi=dpi, clip=clip).save(out)
    print(out)
else:
    n = int(sys.argv[2])
    dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 300
    print("page rect", r, "rotation", p.rotation)
    for i in range(n):
        clip = pymupdf.Rect(0, r.height * i / n, r.width, r.height * (i + 1) / n)
        out = OUT / f"p{page_no}-s{i+1}of{n}.png"
        pix = p.get_pixmap(dpi=dpi, clip=clip)
        pix.save(out)
        print(out, pix.width, pix.height)
