"""Inspect Markdown lines: unescape HTML, strip tags, show codepoints for selected lines."""
import html
import re
import sys
import unicodedata
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Compensation for Moral Damage under the Civil Transactions Law")
md = next(BUNDLE.glob("*.md")).read_text(encoding="utf-8")
lines = md.split("\n")


def plain(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).rstrip()


def cps(s: str) -> str:
    return " ".join(f"U+{ord(c):04X}" for c in s)


# 1. Line 1 codepoints
print("LINE1 repr:", repr(lines[0]))
print("LINE1 first 6 cps:", cps(lines[0][:6]))

# 2. Ligature occurrences
for i, l in enumerate(lines, 1):
    p = plain(l)
    if "الَّلِّ" in p or "للّ" in p or "الّل" in p:
        print("LIG line", i, ":", p)
        idx = p.find("إِلَى")
        seg = p[idx: idx + 20]
        print("   seg:", seg, "|", cps(seg))

# 3. Count furniture lines
hdr1 = sum(1 for l in lines if plain(l) == "المحامية / ربى بنت احمد الرسي")
hdr2 = sum(1 for l in lines if plain(l) == "ترخيص رقم/ 441470")
foot = [i for i, l in enumerate(lines, 1) if "واتساب/" in plain(l)]
print("hdr1 count", hdr1, "hdr2 count", hdr2, "footer lines", len(foot), foot)

# 4. Headings
heads = [(i, l) for i, l in enumerate(lines, 1) if l.startswith("#")]
print("Markdown headings:", len(heads))
for i, l in heads:
    print("  ", i, l)

# 5. quote entities count
print("&quot; count:", md.count("&quot;"))
print("other entities:", sorted(set(re.findall(r"&[a-zA-Z#0-9]+;", md))))

# 6. footnote-like lines
fn = [(i, plain(l)) for i, l in enumerate(lines, 1) if re.match(r"^\(\s?\d+\)", plain(l))]
print("footnote-like lines:", len(fn))
nums = [int(re.match(r"^\(\s?(\d+)\)", t).group(1)) for _, t in fn]
print("  numbers:", nums)
print("  [^ present:", "[^" in md)

# 7. specific lines
for n in (9, 10, 11, 12, 13, 17, 18, 28, 29, 30, 35, 37, 50, 51, 52, 114, 115, 116, 118, 125, 129, 131, 132, 133, 134,
          302, 304, 306, 307, 320, 321, 324, 441, 442, 448, 450, 451, 452):
    print(n, ":", plain(lines[n - 1]))
