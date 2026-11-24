"""Search unescaped Markdown pages for a string and print codepoints of the matching lines."""
import sys
import unicodedata
from pathlib import Path

OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")

page = int(sys.argv[1])
needle = sys.argv[2]
text = (OUT / f"md_p{page:03d}.txt").read_text(encoding="utf-8")
found = False
for line in text.splitlines():
    if needle in line:
        found = True
        print("LINE:", line)
        print("   ", " ".join(f"U+{ord(c):04X}" for c in line))
if not found:
    print("NOT FOUND:", needle)
    print("    needle cps:", " ".join(f"U+{ord(c):04X}" for c in needle))
