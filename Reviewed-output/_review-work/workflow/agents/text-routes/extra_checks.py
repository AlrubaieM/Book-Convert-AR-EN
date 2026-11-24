"""Extra checks: line endings across bundles, Word paraIds, list-marker sequence, whitespace detail."""
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
sys.stdout.reconfigure(encoding="utf-8")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"

print("== line endings of every bundle Markdown ==")
for b in sorted((ROOT / "output").iterdir()):
    if not b.is_dir():
        continue
    for md in b.glob("*.md"):
        raw = md.read_bytes()
        crlf = raw.count(b"\r\n")
        print(f"  {b.name[:70]:70s} CRLF={crlf:5d} LF-only={raw.count(b'\n') - crlf:6d}")

# Word paraIds
z = zipfile.ZipFile(ROOT / "output" / "Islamic Legal Maxims" / "_support" / "source.docx")
doc = ET.fromstring(z.read("word/document.xml"))
ids = [p.get(W14 + "paraId") for p in doc.iter(W + "p")]
print("Word paraIds:", len(ids), "unique:", len(set(ids)), "first three:", ids[:3])

# Whitespace detail: which Word paragraphs lost which whitespace
paras = ["".join(t.text or "" for t in p.iter(W + "t")) for p in doc.iter(W + "p")]
lead = [i for i, t in enumerate(paras) if t != t.lstrip()]
trail = [i for i, t in enumerate(paras) if t != t.rstrip()]
print("leading-space paragraphs:", len(lead), "(all odd/rule text):", all(i % 2 == 1 for i in lead))
print("trailing-space paragraphs:", len(trail), "rule-text ones:", [i for i in trail if i % 2 == 1], "label ones:", len([i for i in trail if i % 2 == 0]))
print("distinct leading runs:", sorted({len(t) - len(t.lstrip()) for t in paras if t != t.lstrip()}),
      "distinct trailing runs:", sorted({len(t) - len(t.rstrip()) for t in paras if t != t.rstrip()}))
print("space characters used in Word text:", sorted({f"U+{ord(c):04X}" for t in paras for c in t if c.isspace()}))

# Verses list markers: sequential in source?
text = (ROOT / "output" / "Verses on Injustice" / "Verses on Injustice.md").read_text(encoding="utf-8")
seqs, cur = [], []
for line in text.splitlines():
    m = re.match(r"(\d+)\. ", line)
    if m:
        cur.append(int(m[1]))
    elif line.startswith("#"):
        if cur:
            seqs.append(cur)
        cur = []
if cur:
    seqs.append(cur)
print("Verses list-marker sequences consecutive from 1:", all(s == list(range(1, len(s) + 1)) for s in seqs), [len(s) for s in seqs])

# Verses: continuation indentation matches marker width
bad = []
lines = text.splitlines()
for n, line in enumerate(lines):
    m = re.match(r"(\d+\. )", line)
    if m:
        width = len(m[1])
        k = n + 1
        while k < len(lines) and not re.match(r"\d+\. |#", lines[k]):
            if lines[k].strip():
                ind = len(lines[k]) - len(lines[k].lstrip(" "))
                if ind != width:
                    bad.append((k + 1, ind, width))
            k += 1
print("continuation lines with indentation != marker width:", bad)

# Unicode category of ornate parens in this Python
for c in "\ufd3e\ufd3f":
    print(f"U+{ord(c):04X} category={unicodedata.category(c)} unidata={unicodedata.unidata_version}")
