import html
import json
import re
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
md = next(bundle.glob("*.md"))
text = md.read_bytes().decode("utf-8")
lines = text.split("\r\n")
for i, l in enumerate(lines, 1):
    if "\u0640" in l:
        print("TATWEEL", i, html.unescape(re.sub(r"<[^>]+>", "", l)))

rv = json.loads((bundle / "_support" / "review.json").read_text(encoding="utf-8"))
print(type(rv), list(rv.keys())[:20] if isinstance(rv, dict) else len(rv))


def short(o, depth=0, maxlen=300):
    s = json.dumps(o, ensure_ascii=False)
    return s[:maxlen] + ("..." if len(s) > maxlen else "")


if isinstance(rv, dict):
    for k, v in rv.items():
        print("KEY", k, short(v, maxlen=600))
