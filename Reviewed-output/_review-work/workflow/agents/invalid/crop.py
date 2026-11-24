"""Render a crop of a PDF page at a given dpi.

usage: crop.py PAGE Y0FRAC Y1FRAC NAME [DPI] [X0FRAC X1FRAC]
"""
import sys
from pathlib import Path

import pymupdf

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Invalid Administrative"))
out = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\invalid")

n = int(sys.argv[1])
y0, y1 = float(sys.argv[2]), float(sys.argv[3])
name = sys.argv[4]
dpi = int(sys.argv[5]) if len(sys.argv) > 5 else 300
x0, x1 = (float(sys.argv[6]), float(sys.argv[7])) if len(sys.argv) > 7 else (0.0, 1.0)
d = pymupdf.open(bundle / "_support" / "source.pdf")
p = d[n - 1]
r = p.rect
clip = pymupdf.Rect(r.width * x0, r.height * y0, r.width * x1, r.height * y1)
pm = p.get_pixmap(dpi=dpi, clip=clip)
dest = out / f"{name}.png"
pm.save(dest)
print(dest, pm.width, pm.height)
