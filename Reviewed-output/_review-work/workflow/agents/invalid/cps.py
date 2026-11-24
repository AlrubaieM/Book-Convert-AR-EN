"""Print code points of words in given MD lines (1-based) that match a substring."""
import html
import re
import sys
import unicodedata
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Invalid Administrative"))
md = next(bundle.glob("*.md"))
lines = md.read_bytes().decode("utf-8").split("\r\n")
ln = int(sys.argv[1])
needle = sys.argv[2] if len(sys.argv) > 2 else None
t = html.unescape(re.sub(r"<[^>]+>", "", lines[ln - 1]))
out = []
for w in t.split(" "):
    if needle is None or needle in w:
        out.append(w + " = " + " ".join(f"U+{ord(c):04X}" for c in w))
sys.stdout.reconfigure(encoding="utf-8")
print("\n".join(out))
