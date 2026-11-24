"""Render a clip of a PDF page.

usage: crop.py PAGE Y0 Y1 [X0 X1] [DPI] [NAME]
Y0/Y1/X0/X1 are fractions (0..1) of the page height/width.
"""
import sys
from pathlib import Path

import pymupdf

OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\moral-verify")
BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Compensation for Moral Damage under the Civil Transactions Law")

args = sys.argv[1:]
page = int(args[0])
y0, y1 = float(args[1]), float(args[2])
x0, x1 = (float(args[3]), float(args[4])) if len(args) > 4 else (0.0, 1.0)
dpi = int(args[5]) if len(args) > 5 else 300
name = args[6] if len(args) > 6 else f"p{page}-{y0:.3f}-{y1:.3f}-{x0:.2f}-{x1:.2f}-{dpi}"
d = pymupdf.open(BUNDLE / "_support" / "source.pdf")
p = d[page - 1]
r = p.rect
clip = pymupdf.Rect(r.width * x0, r.height * y0, r.width * x1, r.height * y1)
pix = p.get_pixmap(dpi=dpi, clip=clip)
out = OUT / f"{name}.png"
pix.save(out)
print(out, pix.width, pix.height, "page rect", r)
