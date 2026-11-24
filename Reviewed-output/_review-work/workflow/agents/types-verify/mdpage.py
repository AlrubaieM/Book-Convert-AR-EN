import html
import re
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
md = next(bundle.glob("*.md"))
raw = md.read_bytes().decode("utf-8")
lines = raw.split("\n")

span_re = re.compile(r'<span dir="auto">(.*)</span>\s*$')


def clean(line: str) -> str:
    line = line.rstrip("\r")
    m = span_re.search(line)
    if m:
        return html.unescape(m.group(1))
    return html.unescape(line)


def page_range(n: int):
    start = None
    end = None
    for i, l in enumerate(lines):
        if l.rstrip("\r") == f'<a id="pdf-page-{n}"></a>':
            start = i
        elif start is not None and l.startswith('<a id="pdf-page-'):
            end = i
            break
    if end is None:
        end = len(lines)
    return start, end


out = []
for arg in sys.argv[1:]:
    n = int(arg)
    s, e = page_range(n)
    out.append(f"===== PAGE {n} (md lines {s+1}-{e}) =====")
    for i in range(s, e):
        c = clean(lines[i])
        if c.strip() in ("", '<div dir="rtl">', "</div>"):
            continue
        out.append(f"{i+1:5d}: {c}")

dest = Path(sys.argv[0]).parent / ("md_pages_" + "_".join(sys.argv[1:]) + ".txt")
dest.write_text("\n".join(out), encoding="utf-8")
print(dest)
