import json
import re
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Types of Administrative Decisions and Criteria for Distinguishing Them")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\types")
r = json.loads((B / "_support" / "review.json").read_text(encoding="utf-8"))
t = next(B.glob("*.md")).read_bytes().decode("utf-8")
with open(OUT / "review_inspect.txt", "w", encoding="utf-8") as f:
    f.write(f"top keys {list(r.keys())}\n")
    f.write(f"ocr_available={r.get('ocr_available')} ocr_psm={r.get('ocr_psm')} dpi={r.get('dpi')}\n")
    for pno in (1, 20):
        pg = r["pages"][pno - 1]
        f.write(f"\n===== page {pno} keys {list(pg.keys())}\n")
        for k, v in pg.items():
            s = json.dumps(v, ensure_ascii=False)
            f.write(f"{k}: {s[:2500]}\n\n")
    f.write("footer journal-name lines: %d\n" % len(re.findall(r'<span dir="auto">[^<]*مجلة ديوان المظالم', t)))
    f.write("footer date lines: %d\n" % len(re.findall(r'<span dir="auto">[^<]*جمادى الأولى', t)))
    # aggregate issue types across pages
    from collections import Counter
    agg = Counter()
    for pg in r["pages"]:
        for k, v in (pg.get("issues") or {}).items():
            agg[k] += v if isinstance(v, int) else 1
    f.write(f"aggregate issues: {dict(agg)}\n")
print("ok")
