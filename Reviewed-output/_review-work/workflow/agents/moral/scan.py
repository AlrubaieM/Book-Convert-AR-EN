import collections
import html
import json
import re
import unicodedata
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
md = next(bundle.glob("*.md"))
text = md.read_bytes().decode("utf-8")
lines = text.split("\r\n")
print("total lines (split on CRLF):", len(lines), "ends with CRLF:", text.endswith("\r\n"))
print("bare LF count:", text.replace("\r\n", "").count("\n"))

# H1 codepoints
h1 = lines[0]
print("H1 repr:", ascii(h1[:60]))

# unusual code points
cnt = collections.Counter()
for ch in text:
    cp = ord(ch)
    if (0xFB50 <= cp <= 0xFDFF) or (0xFE70 <= cp <= 0xFEFF) or cp in (0x200E, 0x200F, 0x200C, 0x200D, 0x0640, 0x00A0, 0x202A, 0x202B, 0x202C, 0x2066, 0x2067, 0x2068, 0x2069):
        cnt[f"U+{cp:04X} {unicodedata.name(ch, '?')}"] += 1
print("unusual:", dict(cnt))

# entities used
ents = collections.Counter(re.findall(r"&#?\w+;", text))
print("entities:", dict(ents))

# lines containing lam-lam-shadda patterns (possible Allah ligature errors)
for i, l in enumerate(lines, 1):
    plain = html.unescape(re.sub(r"<[^>]+>", "", l))
    if re.search(r"ل[\u064B-\u0652]*ل[\u064B-\u0652]*\u0651", plain) or "الَّلِّ" in plain:
        for m in re.finditer(r"\S*ل[\u064B-\u0652]*ل[\u064B-\u0652]*\u0651\S*", plain):
            w = m.group(0)
            print(i, w, [f"U+{ord(c):04X}" for c in w])

# footnote marks overview
marks = re.findall(r"\(\s?\d{1,2}\)", html.unescape(re.sub(r"<[^>]+>", "", text)))
print("paren-number occurrences:", len(marks))
# headings
print("markdown headings:", [l for l in lines if l.startswith("#")])
# links / footnote syntax
print("[^ footnote syntax count:", text.count("[^"))
print("<sup> count:", text.count("<sup"))
