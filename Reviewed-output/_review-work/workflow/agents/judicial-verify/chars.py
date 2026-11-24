"""Print chars with x positions for lines of a page within a y-range, sorted by x."""
import sys
from pathlib import Path

import pymupdf

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
doc = pymupdf.open(BUNDLE / "_support" / "source.pdf")
page_no = int(sys.argv[1])
y0 = float(sys.argv[2])
y1 = float(sys.argv[3])
only = sys.argv[4] if len(sys.argv) > 4 else None  # e.g. "digits"
p = doc[page_no - 1]
rd = p.get_text("rawdict")
chars = []
for b in rd["blocks"]:
    for l in b.get("lines", []):
        for s in l["spans"]:
            for c in s["chars"]:
                x0, cy0, x1, cy1 = c["bbox"]
                cy = (cy0 + cy1) / 2
                if y0 <= cy <= y1:
                    chars.append((round(x0, 1), round(x1, 1), c["c"], s["font"], round(s["size"], 1), round(cy, 1)))
chars.sort()
for ch in chars:
    if only == "digits" and not (ch[2].isdigit() or ch[2] in "()-–/،.,"):
        continue
    print(ch)
