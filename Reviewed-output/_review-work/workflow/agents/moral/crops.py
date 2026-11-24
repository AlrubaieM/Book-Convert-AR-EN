import sys
from pathlib import Path

import pymupdf

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
pdf = bundle / "_support" / "source.pdf"
out = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\moral")

d = pymupdf.open(pdf)
if sys.argv[1] == "meta":
    print(d.metadata)
    print(d.get_toc())
    sys.exit()

# usage: crops.py N y0frac y1frac name [dpi] [x0frac x1frac]
n = int(sys.argv[1])
y0 = float(sys.argv[2])
y1 = float(sys.argv[3])
name = sys.argv[4]
dpi = int(sys.argv[5]) if len(sys.argv) > 5 else 300
x0 = float(sys.argv[6]) if len(sys.argv) > 6 else 0.0
x1 = float(sys.argv[7]) if len(sys.argv) > 7 else 1.0
p = d[n - 1]
r = p.rect
clip = pymupdf.Rect(r.width * x0, r.height * y0, r.width * x1, r.height * y1)
pix = p.get_pixmap(dpi=dpi, clip=clip)
pix.save(out / f"{name}.png")
print(name, pix.width, pix.height)
