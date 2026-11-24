"""Extract per-page Markdown (raw + plain) for sampled pages of the judicial bundle."""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
SCRATCH = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial")


def bundle_md(name: str) -> Path:
    b = ROOT / name
    mds = [p for p in b.glob("*.md")]
    assert len(mds) == 1, mds
    return mds[0]


def page_lines(md: Path, n: int):
    raw = md.read_bytes().decode("utf-8")
    lines = raw.split("\r\n") if "\r\n" in raw else raw.split("\n")
    start = None
    end = None
    for i, ln in enumerate(lines):
        if ln.strip() == f'<a id="pdf-page-{n}"></a>':
            start = i
        elif start is not None and ln.startswith('<a id="pdf-page-') and i > start:
            end = i
            break
    if end is None:
        end = len(lines)
    return start + 1, end, lines[start:end]


def plain(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def main():
    name = sys.argv[1]
    pages = [int(x) for x in sys.argv[2:]]
    md = bundle_md(name)
    tag = "rev" if name.endswith("-reviewed") else "auto"
    for n in pages:
        s, e, ls = page_lines(md, n)
        out = SCRATCH / f"p{n}-{tag}.txt"
        with out.open("w", encoding="utf-8") as f:
            f.write(f"# page {n} lines {s}..{e} (1-based start, exclusive end)\n")
            f.write("## RAW\n")
            for k, ln in enumerate(ls):
                f.write(f"{s + k:5d}| {ln}\n")
            f.write("## PLAIN\n")
            k2 = 0
            for k, ln in enumerate(ls):
                p = plain(ln)
                # split on hard breaks (two spaces at end) is already a line; keep as is
                if p.strip():
                    k2 += 1
                    f.write(f"{k2:3d}| {p}\n")
        print(out)


if __name__ == "__main__":
    main()
