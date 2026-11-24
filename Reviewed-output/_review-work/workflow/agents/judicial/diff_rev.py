"""Diff the automatic and reviewed bundles' Markdown and structure."""
import difflib
import hashlib
import json
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
A = ROOT / "Judicial Protection for Injured Parties in Saudi Administrative Justice"
R = ROOT / "Judicial Protection for Injured Parties in Saudi Administrative Justice-reviewed"
ma = next(A.glob("*.md")).read_bytes()
mr = next(R.glob("*.md")).read_bytes()
print("auto sha", hashlib.sha256(ma).hexdigest())
print("rev  sha", hashlib.sha256(mr).hexdigest())
print("rev draft sha", hashlib.sha256((R / "_support" / "automatic-draft.md").read_bytes()).hexdigest())
print("pdf same:", (A / "_support" / "source.pdf").read_bytes() == (R / "_support" / "source.pdf").read_bytes())
la = ma.decode("utf-8").split("\r\n")
lr = mr.decode("utf-8").split("\r\n")
for d in difflib.unified_diff(la, lr, lineterm="", n=1):
    print(d)
sa = json.loads((A / "structure.json").read_text(encoding="utf-8"))
sr = json.loads((R / "structure.json").read_text(encoding="utf-8"))
for pa, pr in zip(sa["pages"], sr["pages"]):
    if pa != pr:
        print("struct diff", pa["pdf_page"], pa["markdown_lines"], pa["text_status"], "->", pr["markdown_lines"], pr["text_status"])
print("rev md sha in structure:", sr["markdown"])
