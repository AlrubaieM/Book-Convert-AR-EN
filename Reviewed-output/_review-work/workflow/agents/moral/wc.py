import html
import re
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
md = next(bundle.glob("*.md"))
lines = md.read_bytes().decode("utf-8").split("\r\n")
anchors = {}
for i, l in enumerate(lines):
    m = re.match(r'<a id="pdf-page-(\d+)"></a>', l)
    if m:
        anchors[int(m.group(1))] = i
for pg in [1, 2, 5, 11, 15]:
    s, e = anchors[pg], anchors.get(pg + 1, len(lines))
    words = 0
    body_words = 0
    for l in lines[s:e]:
        if l.startswith("## ") or not l.startswith("<span"):
            continue
        t = html.unescape(re.sub(r"<[^>]+>", "", l)).strip()
        n = len(t.split())
        words += n
    print(pg, words)
