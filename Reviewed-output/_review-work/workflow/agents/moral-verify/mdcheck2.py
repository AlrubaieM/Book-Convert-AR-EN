"""Word counts per page, U+FDFA count, line-ending check, bold-in-hadith check."""
import html
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Compensation for Moral Damage under the Civil Transactions Law")
md = next(BUNDLE.glob("*.md")).read_text(encoding="utf-8")
lines = md.split("\n")


def plain(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).rstrip()


# page sections
pages = {}
cur = None
for i, l in enumerate(lines, 1):
    m = re.match(r"## صفحة PDF (\d+)", l)
    if m:
        cur = int(m.group(1))
        pages[cur] = []
        continue
    if cur and l.startswith("<span"):
        pages[cur].append((i, l))

tot = 0
for pg in (1, 2, 5, 11, 15):
    words = sum(len(plain(l).split()) for _, l in pages[pg])
    tot += words
    print("page", pg, "lines", len(pages[pg]), "words", words)
print("total words on 1,2,5,11,15:", tot)
print("U+FDFA count:", md.count("\ufdfa"))
print("Allah word forms:", {w: md.count(w) for w in ("الله", "لله", "اللهَ", "اللَّه")})

# line ending check: every span line except last in a page ends with two spaces
bad = []
for pg, ls in pages.items():
    for j, (i, l) in enumerate(ls):
        last = j == len(ls) - 1
        if not last and not l.endswith("</span>  "):
            bad.append((pg, i, repr(l[-12:])))
        if last and l.endswith("  "):
            bad.append((pg, i, "last has trailing"))
print("line-ending anomalies:", bad[:10], len(bad))
print("span count", sum(len(v) for v in pages.values()))
print("all spans dir=auto:", all(l.startswith('<span dir="auto">') for v in pages.values() for _, l in v))
for n in (34, 35, 36, 125, 304, 308):
    print(n, "strong?" , "<strong>" in lines[n - 1])
# 165 duplication check
print(165, plain(lines[164]))
