import json
import re
import zlib
from collections import Counter
from pathlib import Path

import pymupdf

PROJ = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
ROOT = PROJ / "output"
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
OUT = Path(__file__).parent
pdf_path = bundle / "_support" / "source.pdf"
out = []
P = out.append

d = pymupdf.open(str(pdf_path))
# 1. slug search without mediabox clipping
flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_MEDIABOX_CLIP
hits = []
for p in d:
    t = p.get_text("text", flags=flags)
    for m in re.finditer(r"[^\n]{0,60}(indd|InDesign|Diwan|CS5)[^\n]{0,40}", t):
        hits.append((p.number + 1, m.group(0)))
P(f"slug hits (no clip): {len(hits)} sample={hits[:5]}")
P(f"page 1 mediabox={d[0].mediabox} cropbox={d[0].cropbox} trimbox={d[0].trimbox} bleed={d[0].bleedbox}")
# raw stream search
raw = pdf_path.read_bytes()
P(f"raw bytes contain b'indd': {b'indd' in raw}  b'InDesign': {b'InDesign' in raw}")
# xmp
try:
    xmp = d.get_xml_metadata()
    P(f"xmp length={len(xmp)} has InDesign={'InDesign' in xmp} snippet={xmp[:300]!r}")
except Exception as e:
    P(f"xmp err {e}")

# 2. 'يف' tokens in text layer (default extraction)
T = "\n".join(p.get_text("text") for p in d)
toks = re.findall(r"\S+", T)
P(f"tokens == 'يف': {sum(1 for t in toks if t == 'يف')}; == 'في': {sum(1 for t in toks if t == 'في')}")
P(f"regex word يف: {len(re.findall(r'(?<![\u0621-\u064A])يف(?![\u0621-\u064A])', T))}")

# 3. review.json
r = json.loads((bundle / "_support" / "review.json").read_text(encoding="utf-8"))
P(f"review top keys: {list(r.keys())}")
pn = [pg["page"] for pg in r["pages"] if pg.get("primary_native")]
an = [pg["page"] for pg in r["pages"] if pg.get("alternate_native")]
P(f"pages with primary_native: {len(pn)} {pn}")
P(f"pages with alternate_native: {len(an)} {an}")
iss = Counter()
status = Counter()
for pg in r["pages"]:
    for k, v in pg["issues"].items():
        iss[k] += v
    for det in pg["issue_details"]:
        if det.get("kind") == "ocr-unread-ink-band":
            status[det.get("status")] += 1
P(f"issue totals: {dict(iss)}")
P(f"ocr-unread-ink-band detail status: {dict(status)}")
# sample ink-band detail
for pg in r["pages"]:
    for det in pg["issue_details"]:
        if det.get("kind") == "ocr-unread-ink-band":
            P(f"sample ink-band: {json.dumps(det, ensure_ascii=False)[:400]}")
            break
    else:
        continue
    break
P(f"page statuses: {Counter(pg['status'] for pg in r['pages'])}")
p20 = r["pages"][19]
P(f"p20 keys: {list(p20.keys())}")
pnat = p20.get("primary_native")
P(f"p20 primary_native type: {type(pnat).__name__}")
P("---- p20 primary_native ----")
P(json.dumps(pnat, ensure_ascii=False, indent=1)[:6000] if not isinstance(pnat, str) else pnat[:6000])
P("---- p1 ocr reading ----")
P(json.dumps(r["pages"][0]["ocr"], ensure_ascii=False)[:3000])

(OUT / "analysis2.txt").write_text("\n".join(out), encoding="utf-8")
print("done")
