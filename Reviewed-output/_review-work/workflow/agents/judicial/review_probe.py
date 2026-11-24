"""Probe review.json structure and dump info for given pages."""
import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
SCRATCH = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial")

name = sys.argv[1]
pages = [int(x) for x in sys.argv[2:]]
rv = json.loads((ROOT / name / "_support" / "review.json").read_text(encoding="utf-8"))


def shape(o, depth=0, maxdepth=3):
    pad = "  " * depth
    if isinstance(o, dict):
        out = []
        for k, v in list(o.items())[:40]:
            if isinstance(v, (dict, list)) and depth < maxdepth:
                out.append(f"{pad}{k}: {type(v).__name__}({len(v)})")
                out.append(shape(v, depth + 1, maxdepth))
            else:
                s = repr(v)
                out.append(f"{pad}{k}: {s[:160]}")
        return "\n".join(out)
    if isinstance(o, list):
        if not o:
            return f"{pad}[]"
        return f"{pad}[0]:\n" + shape(o[0], depth + 1, maxdepth)
    return f"{pad}{repr(o)[:160]}"


with (SCRATCH / "review_shape.txt").open("w", encoding="utf-8") as f:
    f.write(shape(rv, 0, 4))
    f.write("\n\n")
    # find per-page entries
    pg = None
    for key in ("pages", "page_reviews", "items"):
        if isinstance(rv, dict) and key in rv:
            pg = rv[key]
            break
    if pg is not None:
        for entry in pg:
            pn = entry.get("pdf_page") or entry.get("page")
            if pn in pages:
                s = json.dumps(entry, ensure_ascii=False, indent=1)
                f.write(f"===== PAGE {pn} ({len(s)} chars) =====\n")
                f.write(s[:20000])
                f.write("\n")
print("ok")
