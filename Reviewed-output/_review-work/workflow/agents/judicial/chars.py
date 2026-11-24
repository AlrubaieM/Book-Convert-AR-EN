"""Dump chars (sorted by x) on a page within a y band. Usage: chars.py <bundle> <page> <y0> <y1> [x0 x1]"""
import sys
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
name = sys.argv[1]
n = int(sys.argv[2])
y0, y1 = float(sys.argv[3]), float(sys.argv[4])
x0, x1 = (float(sys.argv[5]), float(sys.argv[6])) if len(sys.argv) > 6 else (0, 10000)
doc = pymupdf.open(str(ROOT / name / "_support" / "source.pdf"))
p = doc[n - 1]
d = p.get_text("rawdict")
chars = []
for b in d["blocks"]:
    if b["type"] != 0:
        continue
    for ln in b["lines"]:
        for s in ln["spans"]:
            for c in s["chars"]:
                cx0, cy0, cx1, cy1 = c["bbox"]
                cy = (cy0 + cy1) / 2
                if y0 <= cy <= y1 and x0 <= cx0 <= x1:
                    chars.append((round(cx0, 1), c["c"], s["font"], round(s["size"], 1)))
chars.sort()
out = []
for cx, ch, font, size in chars:
    out.append(f"{cx:7.1f} U+{ord(ch):04X} {ch!r} {font} {size}")
Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial\chars-out.txt").write_text("\n".join(out), encoding="utf-8")
print(len(out))
