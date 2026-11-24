"""Compare MD page body with the 'ara' OCR reading and the native reading (line-level, whitespace-insensitive)."""
import difflib
import json
import re
import sys
from pathlib import Path

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")
review = json.loads((BUNDLE / "_support" / "review.json").read_text(encoding="utf-8"))
rp = {p["page"]: p for p in review["pages"]}


def body_lines(n):
    s = (OUT / f"md_p{n:03d}.txt").read_text(encoding="utf-8")
    s = re.sub(r"</?div[^>]*>", "", s)
    s = re.sub(r"<a id=[^>]*></a>", "", s)
    s = re.sub(r"</?strong>", "", s)
    return [re.sub(r"\s+", "", l) for l in s.splitlines() if l.strip()]


for n in map(int, sys.argv[1:]):
    ara = None
    for o in rp[n]["ocr"]:
        ara = o["readings"].get("ara")
    al = [re.sub(r"\s+", "", l) for l in ara.splitlines() if l.strip()]
    ml = body_lines(n)
    print(f"=== page {n}: md lines {len(ml)} ara lines {len(al)}")
    sm = difflib.SequenceMatcher(a=al, b=ml, autojunk=False)
    print("   line ratio", round(sm.ratio(), 3))
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            print("  ", tag, "ARA:", al[i1:i2][:4], "MD:", ml[j1:j2][:4])
