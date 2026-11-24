import html
import re
import sys
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
md = next(bundle.glob("*.md"))
raw = md.read_bytes()
text = raw.decode("utf-8")
lines = text.split("\r\n")
out = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\moral")

pages = [int(a) for a in sys.argv[1:]] if len(sys.argv) > 1 else [1, 2, 5, 11, 15]

anchors = {}
for i, l in enumerate(lines):
    m = re.match(r'<a id="pdf-page-(\d+)"></a>', l)
    if m:
        anchors[int(m.group(1))] = i

for pg in pages:
    start = anchors[pg]
    end = anchors.get(pg + 1, len(lines))
    buf = []
    for i in range(start, end):
        l = lines[i]
        plain = html.unescape(re.sub(r"<[^>]+>", "", l))
        buf.append(f"{i+1:4d} RAW: {l}")
        buf.append(f"{i+1:4d} TXT: {plain}")
    (out / f"p{pg}.txt").write_text("\n".join(buf), encoding="utf-8")
    print(f"page {pg}: lines {start+1}..{end}")
