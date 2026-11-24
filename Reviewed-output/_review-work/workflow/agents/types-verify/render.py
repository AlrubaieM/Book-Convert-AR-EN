"""Render a horizontal band of a PDF page.

usage: render.py PAGE Y0FRAC Y1FRAC NAME [DPI] [X0FRAC X1FRAC]
"""
import sys
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
pdf = bundle / "_support" / "source.pdf"
OUT = Path(__file__).parent

page_no = int(sys.argv[1])
y0f = float(sys.argv[2])
y1f = float(sys.argv[3])
name = sys.argv[4]
dpi = int(sys.argv[5]) if len(sys.argv) > 5 else 300
x0f = float(sys.argv[6]) if len(sys.argv) > 6 else 0.0
x1f = float(sys.argv[7]) if len(sys.argv) > 7 else 1.0

d = pymupdf.open(str(pdf))
p = d[page_no - 1]
r = p.rect
clip = pymupdf.Rect(r.width * x0f, r.height * y0f, r.width * x1f, r.height * y1f)
pm = p.get_pixmap(dpi=dpi, clip=clip)
dest = OUT / f"{name}.png"
pm.save(str(dest))
print(dest, pm.width, pm.height, r)
