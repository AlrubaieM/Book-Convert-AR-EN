import sys, json, hashlib
from pathlib import Path
import pymupdf
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
OUT = ROOT / "output"
# 1. H1 / first lines of every bundle md
for b in sorted(p for p in OUT.iterdir() if p.is_dir()):
    s = json.loads((b / "structure.json").read_text(encoding="utf-8"))
    md = (b / s["markdown"]["file"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")
    print("==", b.name)
    for i in range(min(4, len(md))):
        print(f"   L{i+1}: {md[i][:140]!r}")
# 2. current Judicial Protection input vs old bundle source
inp = [f for f in (ROOT / "input").glob("*.pdf") if f.stat().st_size == 983041][0]
old = OUT / "Judicial Protection for Injured Parties in Saudi Administrative Justice" / "_support" / "source.pdf"
a = pymupdf.open(inp); o = pymupdf.open(old)
print("current input pages:", a.page_count, "old bundle pages:", o.page_count, "labels:", a.get_page_labels(), "toc:", len(a.get_toc()))
ot = [o[i].get_text() for i in range(o.page_count)]
mapping = []
for i in range(a.page_count):
    t = a[i].get_text()
    hits = [j + 1 for j, x in enumerate(ot) if x == t]
    mapping.append((i + 1, hits[:3]))
print("input page -> identical-text pages in old 94-page source:", mapping)
