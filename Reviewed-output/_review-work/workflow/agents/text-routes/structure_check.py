"""Verify structure.json of both text bundles against the Markdown bytes (CRLF-aware)."""
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
sys.stdout.reconfigure(encoding="utf-8")

try:
    from markdown_it import MarkdownIt
except ImportError:
    MarkdownIt = None

for name in ("Islamic Legal Maxims", "Verses on Injustice"):
    b = ROOT / "output" / name
    raw = (b / f"{name}.md").read_bytes()
    sj = json.loads((b / "structure.json").read_text(encoding="utf-8"))
    text = raw.decode("utf-8")
    crlf = raw.count(b"\r\n")
    lf_only = raw.count(b"\n") - crlf
    print(f"===== {name} =====")
    print("bytes", len(raw), "| CRLF", crlf, "| bare LF", lf_only, "| BOM", raw.startswith(b"\xef\xbb\xbf"), "| final newline", raw.endswith(b"\n"))
    print("md sha256 == index:", hashlib.sha256(raw).hexdigest() == sj["markdown"]["sha256"])
    lines = text.splitlines()  # CRLF-aware
    print("lines", len(lines))
    bad = 0
    for s in sj["sections"]:
        line = lines[s["markdown_line"] - 1]
        m = re.match(r"(#{1,6}) (.*?)\s*#*\s*$", line)
        ok = bool(m) and len(m[1]) == s["level"] and m[2] == s["title"]
        if not ok:
            bad += 1
            print("  BAD", s, repr(line))
    print("sections", len(sj["sections"]), "correct:", len(sj["sections"]) - bad)
    atx = [n for n, l in enumerate(lines, 1) if re.match(r"#{1,6} ", l)]
    setext = [n for n, l in enumerate(lines, 1) if re.fullmatch(r"=+|-+", l.strip()) and n > 1 and lines[n - 2].strip()]
    print("ATX heading lines:", len(atx), "| setext candidates:", setext, "| index lines == ATX lines:", atx == [s["markdown_line"] for s in sj["sections"]])
    titles = [s["title"] for s in sj["sections"]]
    dup = sorted({t for t in titles if titles.count(t) > 1})
    print("duplicate titles:", {t: titles.count(t) for t in dup})
    # Section end lines a consumer would have to infer (next heading of same-or-higher level - 1, or last text line)
    last = max(n for n, l in enumerate(lines, 1) if l.strip())
    print("last text line:", last)
    if MarkdownIt:
        toks = MarkdownIt("commonmark", {"html": True}).enable("table").parse(text)
        heads = [(t.map[0] + 1, int(t.tag[1:]), toks[i + 1].content) for i, t in enumerate(toks) if t.type == "heading_open"]
        print("markdown-it headings == index:", heads == [(s["markdown_line"], s["level"], s["title"]) for s in sj["sections"]])
        # GitHub-style slug collisions for anchors (what an AI citing '#anchor' would hit)
        def slug(t):
            t = t.strip().lower()
            t = re.sub(r"[^\w\- ]", "", t)
            return t.replace(" ", "-")
        slugs = {}
        for _, _, t in heads:
            slugs.setdefault(slug(t), 0)
            slugs[slug(t)] += 1
        print("GitHub-style slug collisions:", {k: v for k, v in slugs.items() if v > 1})
