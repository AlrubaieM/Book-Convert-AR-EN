import sys
from pathlib import Path

import pymupdf

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
pdf = bundle / "_support" / "source.pdf"
out = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\moral")
d = pymupdf.open(pdf)
for n in [int(x) for x in sys.argv[1:]]:
    p = d[n - 1]
    buf = []
    td = p.get_text("dict", flags=pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE)
    for b in td["blocks"]:
        if b.get("type") != 0:
            continue
        for ln in b["lines"]:
            spans = ln["spans"]
            txt = "".join(s["text"] for s in spans)
            fonts = sorted({s["font"] for s in spans})
            y = round(ln["bbox"][1], 1)
            buf.append(f"y={y} fonts={fonts} :: {txt}")
    (out / f"pdf-p{n}.txt").write_text("\n".join(buf), encoding="utf-8")
    print("wrote", n, len(buf))
