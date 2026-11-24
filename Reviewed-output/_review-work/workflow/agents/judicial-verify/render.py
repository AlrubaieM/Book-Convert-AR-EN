"""Render a clip of a PDF page.

usage: render.py PAGE Y0FRAC Y1FRAC [DPI] [X0FRAC X1FRAC] [NAME]
Fractions are of page height/width (0..1). Or use absolute points with 'pt' suffix.
"""
import sys
from pathlib import Path

import pymupdf

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")

doc = pymupdf.open(BUNDLE / "_support" / "source.pdf")
page_no = int(sys.argv[1])
p = doc[page_no - 1]
r = p.rect


def val(s, total):
    if s.endswith("pt"):
        return float(s[:-2])
    return float(s) * total


y0 = val(sys.argv[2], r.height)
y1 = val(sys.argv[3], r.height)
dpi = int(sys.argv[4]) if len(sys.argv) > 4 else 300
x0 = val(sys.argv[5], r.width) if len(sys.argv) > 5 else 0
x1 = val(sys.argv[6], r.width) if len(sys.argv) > 6 else r.width
name = sys.argv[7] if len(sys.argv) > 7 else f"p{page_no}_{int(y0)}_{int(y1)}_{int(x0)}_{int(x1)}.png"
clip = pymupdf.Rect(x0, y0, x1, y1)
pix = p.get_pixmap(dpi=dpi, clip=clip)
pix.save(OUT / name)
print(OUT / name, pix.width, pix.height, "page rect", r)
