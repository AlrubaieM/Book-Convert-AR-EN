import json
import sys
from pathlib import Path
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8")
bundle = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Compensation for Moral Damage under the Civil Transactions Law")
rev = json.loads((bundle / "_support" / "review.json").read_text(encoding="utf-8"))
print("top keys:", list(rev.keys()))
for k, v in rev.items():
    if k != "pages":
        print(k, "=", repr(v)[:300])
for pg in rev["pages"]:
    print("=== page", pg["page"], "status", pg.get("status"), "keys", list(pg.keys()))
    print("  issues:", pg.get("issues"))
    st = Counter((d.get("kind"), d.get("status")) for d in pg.get("issue_details", []))
    print("  detail kinds/status:", dict(st))
    for d in pg.get("issue_details", []):
        if d.get("kind") in ("short_ligature_requires_render",):
            print("   LIG:", d)
