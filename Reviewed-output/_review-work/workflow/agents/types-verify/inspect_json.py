import json
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
OUT = Path(__file__).parent


def shape(o, depth=0, maxdepth=3):
    pad = "  " * depth
    if isinstance(o, dict):
        lines = []
        for k, v in o.items():
            if isinstance(v, (dict, list)) and depth < maxdepth:
                lines.append(f"{pad}{k}: {type(v).__name__}({len(v)})")
                lines.extend(shape(v, depth + 1, maxdepth))
            else:
                s = repr(v)
                lines.append(f"{pad}{k}: {s[:120]}")
        return lines
    if isinstance(o, list):
        if not o:
            return [f"{pad}[]"]
        lines = [f"{pad}[0] of {len(o)}:"]
        lines.extend(shape(o[0], depth + 1, maxdepth))
        return lines
    return [f"{pad}{repr(o)[:120]}"]


s = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
r = json.loads((bundle / "_support" / "review.json").read_text(encoding="utf-8"))
out = ["### structure.json"] + shape(s, 0, 2)
out += ["", "### review.json"] + shape(r, 0, 3)
(OUT / "json_shapes.txt").write_text("\n".join(out), encoding="utf-8")
print("ok")
