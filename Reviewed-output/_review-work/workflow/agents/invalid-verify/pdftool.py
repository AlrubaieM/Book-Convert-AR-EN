import sys
from pathlib import Path

import pymupdf

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Invalid Administrative Decisions before the Saudi Board of Grievances")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\invalid-verify")
doc = pymupdf.open(str(B / "_support" / "source.pdf"))

mode = sys.argv[1]
if mode == "lines":
    # list text lines with bbox and fonts for page N
    n = int(sys.argv[2])
    p = doc[n - 1]
    out = [f"page {n} rect={p.rect}"]
    d = p.get_text("dict")
    for b in d["blocks"]:
        if b.get("type") != 0:
            out.append(f"IMG block bbox={tuple(round(x,1) for x in b['bbox'])}")
            continue
        for ln in b["lines"]:
            txt = "".join(s["text"] for s in ln["spans"])
            fonts = sorted({(s["font"], round(s["size"], 1)) for s in ln["spans"]})
            out.append(f"{tuple(round(x,1) for x in ln['bbox'])} {fonts} | {txt}")
    path = OUT / f"lines_p{n}.txt"
    path.write_text("\n".join(out), encoding="utf-8")
    print("written", path)
elif mode == "crop":
    # crop page N between y0 and y1 (points), optional x0 x1, dpi
    n = int(sys.argv[2])
    y0 = float(sys.argv[3])
    y1 = float(sys.argv[4])
    dpi = int(sys.argv[5]) if len(sys.argv) > 5 else 300
    x0 = float(sys.argv[6]) if len(sys.argv) > 6 else None
    x1 = float(sys.argv[7]) if len(sys.argv) > 7 else None
    name = sys.argv[8] if len(sys.argv) > 8 else f"p{n}_{int(y0)}_{int(y1)}"
    p = doc[n - 1]
    r = p.rect
    clip = pymupdf.Rect(x0 if x0 is not None else 0, y0, x1 if x1 is not None else r.width, y1)
    path = OUT / f"{name}.png"
    p.get_pixmap(dpi=dpi, clip=clip).save(str(path))
    print("written", path)
elif mode == "fonts":
    n = int(sys.argv[2])
    p = doc[n - 1]
    for f in p.get_fonts(full=True):
        print(f)
