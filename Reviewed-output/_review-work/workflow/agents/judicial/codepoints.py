"""Print code points of words containing harakat on a page's PLAIN section."""
import re
import sys
import unicodedata
from pathlib import Path

SCRATCH = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial")
f = SCRATCH / sys.argv[1]
t = f.read_text(encoding="utf-8")
plain = t.split("## PLAIN", 1)[1]
seen = set()
for w in re.findall(r"\S*[\u064b-\u0652\u0670]\S*", plain):
    if w in seen:
        continue
    seen.add(w)
    marks = [unicodedata.name(c).replace("ARABIC ", "") for c in w if "\u064b" <= c <= "\u0652" or c == "\u0670"]
    print(repr(w), "|", " ".join(f"{ord(c):04x}" for c in w), "|", marks)
