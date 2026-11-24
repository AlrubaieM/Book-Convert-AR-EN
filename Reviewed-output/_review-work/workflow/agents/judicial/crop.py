"""Render a crop of a PDF page. Usage: crop.py <bundle> <page> <y0frac> <y1frac> <dpi> <outname> [x0frac x1frac]"""
import sys
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
SCRATCH = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial")

name = sys.argv[1]
n = int(sys.argv[2])
y0, y1 = float(sys.argv[3]), float(sys.argv[4])
dpi = int(sys.argv[5])
outname = sys.argv[6]
x0, x1 = (float(sys.argv[7]), float(sys.argv[8])) if len(sys.argv) > 8 else (0.0, 1.0)
doc = pymupdf.open(str(ROOT / name / "_support" / "source.pdf"))
p = doc[n - 1]
r = p.rect
clip = pymupdf.Rect(r.width * x0, r.height * y0, r.width * x1, r.height * y1)
pix = p.get_pixmap(dpi=dpi, clip=clip)
out = SCRATCH / outname
pix.save(str(out))
print(out, pix.width, pix.height)
