import json
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
rv = json.loads((bundle / "_support" / "review.json").read_text(encoding="utf-8"))
for pg in rv["pages"]:
    n = pg["page"]
    kinds = {}
    for d in pg.get("issue_details", []):
        kinds.setdefault(d["kind"], 0)
        kinds[d["kind"]] += 1
    print(n, pg["status"], "agree=", pg.get("native_readers_agree"), pg["issues"], "forced_ocr=", pg.get("forced_ocr"))
    if n in (2,):
        for d in pg.get("issue_details", []):
            s = json.dumps(d, ensure_ascii=False)
            print("   ", s[:400])
