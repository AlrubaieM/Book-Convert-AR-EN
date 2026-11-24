import html
import json
import re
import sys
from pathlib import Path

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Types of Administrative Decisions and Criteria for Distinguishing Them")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\types")

md_path = next(BUNDLE.glob("*.md"))
raw = md_path.read_bytes()
text = raw.decode("utf-8")
lines = text.split("\r\n")
print("total lines (CRLF split):", len(lines))
print("LF-only count:", text.count("\n") - text.count("\r\n"))

anchors = {}
for i, ln in enumerate(lines):
    m = re.match(r'<a id="pdf-page-(\d+)"></a>', ln)
    if m:
        anchors[int(m.group(1))] = i
print("anchors:", len(anchors))

pages = [int(a) for a in sys.argv[1:]] if len(sys.argv) > 1 else [1, 3, 10, 20, 38]
sorted_anchor_pages = sorted(anchors)
for p in pages:
    start = anchors[p]
    nxt = [q for q in sorted_anchor_pages if q > p]
    end = anchors[nxt[0]] if nxt else len(lines)
    chunk = lines[start:end]
    (OUT / f"p{p}-raw.txt").write_text("\n".join(f"{start+1+k:5d}| {l}" for k, l in enumerate(chunk)), encoding="utf-8")
    plain = []
    for k, l in enumerate(chunk):
        # split hard breaks: each <span> is one printed line
        spans = re.findall(r'<span dir="auto">(.*?)</span>', l)
        if spans:
            for s in spans:
                is_bold = "<strong>" in s
                t = html.unescape(re.sub(r"<[^>]+>", "", s))
                plain.append(("B " if is_bold else "  ") + t)
        else:
            t = html.unescape(re.sub(r"<[^>]+>", "", l)).strip()
            if t:
                plain.append("# " + t)
    (OUT / f"p{p}-plain.txt").write_text("\n".join(f"{n+1:3d}: {t}" for n, t in enumerate(plain)), encoding="utf-8")
    print(f"page {p}: md lines {start+1}-{end}, printed lines {len(plain)}")
