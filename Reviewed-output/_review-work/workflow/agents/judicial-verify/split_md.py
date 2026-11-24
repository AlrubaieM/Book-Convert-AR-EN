import html
import re
import sys
from pathlib import Path

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")

md_path = next(BUNDLE.glob("*.md"))
raw = md_path.read_text(encoding="utf-8")

# split by "## صفحة PDF N" headings
pat = re.compile(r"^##\s+صفحة PDF\s+(\d+)\s*$", re.M)
matches = list(pat.finditer(raw))
print("page headings:", len(matches))
pages = {}
for i, m in enumerate(matches):
    start = m.end()
    end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
    pages[int(m.group(1))] = raw[start:end]

def unescape_section(s):
    # strip span tags, keep text
    s = re.sub(r"<span[^>]*>", "", s)
    s = s.replace("</span>", "")
    s = html.unescape(s)
    return s

(OUT / "md_head.txt").write_text(raw[: matches[0].start()] if matches else raw[:3000], encoding="utf-8")
for n in sorted(pages):
    (OUT / f"md_p{n:03d}_raw.txt").write_text(pages[n], encoding="utf-8")
    (OUT / f"md_p{n:03d}.txt").write_text(unescape_section(pages[n]), encoding="utf-8")
print("written", len(pages))
