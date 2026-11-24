"""Dump PyMuPDF spans (text, font, bbox) and image/drawing counts for given pages."""
import sys
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
SCRATCH = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial")

name = sys.argv[1]
pages = [int(x) for x in sys.argv[2:]]
doc = pymupdf.open(str(ROOT / name / "_support" / "source.pdf"))
for n in pages:
    p = doc[n - 1]
    out = SCRATCH / f"pdf-p{n}.txt"
    with out.open("w", encoding="utf-8") as f:
        f.write(f"page {n} rect={p.rect} rotation={p.rotation}\n")
        f.write(f"images={len(p.get_images(full=True))} drawings={len(p.get_drawings())}\n")
        for img in p.get_image_info():
            f.write(f"  img bbox={tuple(round(v,1) for v in img['bbox'])} w={img['width']} h={img['height']}\n")
        d = p.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
        for b in d["blocks"]:
            if b["type"] != 0:
                continue
            for ln in b["lines"]:
                spans = ln["spans"]
                txt = "".join(s["text"] for s in spans)
                fonts = sorted({(s["font"], round(s["size"], 1)) for s in spans})
                bb = tuple(round(v, 1) for v in ln["bbox"])
                f.write(f"{bb} {fonts} | {txt}\n")
    print(out)
