import json
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Types of Administrative Decisions and Criteria for Distinguishing Them")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\types")
r = json.loads((B / "_support" / "review.json").read_text(encoding="utf-8"))
with open(OUT / "review_inspect2.txt", "w", encoding="utf-8") as f:
    n_native = 0
    for pg in r["pages"]:
        pn = pg["page"]
        has = pg.get("primary_native") is not None
        n_native += has
        iss = pg.get("issues") or {}
        f.write(f"p{pn}: native={'Y' if has else '-'} agree={pg.get('native_readers_agree')} forced_ocr={pg.get('forced_ocr')} unread_bands={iss.get('ocr-unread-ink-band', 0)} ocr_digit={iss.get('ocr-digit', 0)}\n")
    f.write(f"pages with primary_native: {n_native}/{len(r['pages'])}\n")
    for pno in (3, 10, 38):
        pg = r["pages"][pno - 1]
        f.write(f"\n=== p{pno} primary_native:\n{pg.get('primary_native')}\n")
        bands = [d for d in pg.get("issue_details", []) if d.get("kind") == "ocr-unread-ink-band" and d.get("model") == "ara"]
        f.write(f"unread bands (ara): {[d['bbox'][1:4:2] for d in bands]}\n")
print("ok")
