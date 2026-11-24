"""Summarise review.json per page: native texts, OCR clips, non-glyph issues."""
import json
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
SCRATCH = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial")

name = sys.argv[1]
pages = [int(x) for x in sys.argv[2:]]
rv = json.loads((ROOT / name / "_support" / "review.json").read_text(encoding="utf-8"))
for entry in rv["pages"]:
    n = entry["page"]
    if n not in pages:
        continue
    out = SCRATCH / f"rv-p{n}.txt"
    with out.open("w", encoding="utf-8") as f:
        f.write(f"page {n} status={entry['status']} agree={entry['native_readers_agree']} forced_ocr={entry['forced_ocr']}\n")
        f.write(f"issues={json.dumps(entry['issues'], ensure_ascii=False)}\n")
        f.write(f"keys={list(entry.keys())}\n")
        f.write("---- primary_native ----\n")
        f.write(str(entry.get("primary_native")) + "\n")
        f.write("---- alternate_native ----\n")
        f.write(str(entry.get("alternate_native")) + "\n")
        f.write("---- non-glyph issue details ----\n")
        for d in entry["issue_details"]:
            if d["kind"] in ("glyph_mapping_requires_atlas_review", "possible_joining_connector_requires_render"):
                continue
            dd = {k: v for k, v in d.items() if k not in ("page",)}
            f.write(json.dumps(dd, ensure_ascii=False)[:600] + "\n")
        f.write("---- ocr ----\n")
        for o in entry.get("ocr", []):
            if isinstance(o, dict):
                oo = {k: v for k, v in o.items() if k not in ("image", "png", "data")}
                f.write(json.dumps(oo, ensure_ascii=False)[:1500] + "\n")
            else:
                f.write(repr(o)[:1500] + "\n")
        f.write("---- images ----\n")
        for o in entry.get("images", []):
            f.write(json.dumps(o, ensure_ascii=False)[:400] + "\n")
    print(out)
