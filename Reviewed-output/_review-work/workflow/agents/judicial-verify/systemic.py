"""Systemic checks on the Judicial Protection bundle (read-only)."""
import json
import re
from collections import Counter
from pathlib import Path

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")

review = json.loads((BUNDLE / "_support" / "review.json").read_text(encoding="utf-8"))
rp = {p["page"]: p for p in review["pages"]}

md_pages = {}
for f in sorted(OUT.glob("md_p[0-9][0-9][0-9].txt")):
    md_pages[int(f.stem[4:7])] = f.read_text(encoding="utf-8")


def body(n):
    s = md_pages[n]
    s = re.sub(r"</?div[^>]*>", "", s)
    s = re.sub(r"<a id=[^>]*></a>", "", s)
    s = re.sub(r"</?strong>", "", s)
    return s


full_md = "\n".join(body(n) for n in sorted(md_pages))

# 1. Full-page OCR pages
full_clip_pages = []
for n, p in rp.items():
    for o in p.get("ocr", []):
        c = o["clip"]
        if c[0] <= 1 and c[1] <= 1 and c[2] >= 480 and c[3] >= 679:
            full_clip_pages.append(n)
            break
print("full-page OCR clip pages:", len(full_clip_pages), full_clip_pages)
any_ocr = [n for n, p in rp.items() if p.get("ocr")]
print("pages with any OCR:", len(any_ocr), any_ocr)
odd_33_93 = list(range(33, 94, 2))
print("odd pages 33..93 count:", len(odd_33_93))
print("odd 33..93 lacking full OCR:", [n for n in odd_33_93 if n not in full_clip_pages])
print("full OCR pages outside {2} U odd33..93:", [n for n in full_clip_pages if n != 2 and n not in odd_33_93])
fffd_pages = [n for n, p in rp.items() if p.get("alternate_native") and "\ufffd" in p["alternate_native"]]
print("pages whose alternate_native has U+FFFD:", len(fffd_pages), fffd_pages)
print("forced_ocr pages:", [n for n, p in rp.items() if p.get("forced_ocr")])

# does MD match ara reading? compare normalized
def norm(s):
    s = re.sub(r"\s+", "", s)
    return s

match_ara = []
mismatch = []
for n in full_clip_pages:
    ara = None
    for o in rp[n]["ocr"]:
        if "ara" in o["readings"]:
            ara = o["readings"]["ara"]
    mdb = body(n)
    if ara is not None and norm(ara) == norm(mdb):
        match_ara.append(n)
    else:
        mismatch.append(n)
print("full OCR pages where MD == ara reading (whitespace-insensitive):", len(match_ara))
print("  mismatches:", mismatch)

# harakat on OCR pages
HARAKAT = re.compile("[\u064B-\u0652]")
for n in full_clip_pages:
    h = HARAKAT.findall(body(n))
    if h:
        print("  OCR page", n, "has harakat:", len(h))
print("harakat check done")

# guillemet count
print("count » in MD:", full_md.count("»"), " in raw md file:", next(BUNDLE.glob("*.md")).read_text(encoding="utf-8").count("»"))
print("count « in MD:", full_md.count("«"))
print("» on OCR pages:", sum(body(n).count("»") for n in full_clip_pages), " on non-OCR pages:", sum(body(n).count("»") for n in md_pages if n not in full_clip_pages))

# unread ink bands
ink = [(n, d) for n, p in rp.items() for d in p["issue_details"] if d["kind"] == "ocr-unread-ink-band"]
ink_ara = [(n, d) for n, d in ink if d.get("model") == "ara"]
print("ocr-unread-ink-band total:", len(ink), "pages:", len(set(n for n, _ in ink)))
print("  ara model only:", len(ink_ara), "pages:", len(set(n for n, _ in ink_ara)))
print("  per model:", Counter(d.get("model") for _, d in ink))
print("  issues dict sum:", sum(p["issues"].get("ocr-unread-ink-band", 0) for p in rp.values()), "pages:", sum(1 for p in rp.values() if p["issues"].get("ocr-unread-ink-band")))

# length MD vs native
shorter = []
longer = []
for n in full_clip_pages:
    nat = rp[n].get("alternate_native") or ""
    mdb = body(n)
    a = len(norm(nat))
    b = len(norm(mdb))
    (shorter if b < a else longer).append((n, a, b))
print("MD shorter than native (no-ws chars):", len(shorter), " not shorter:", len(longer), longer)
# with whitespace version
for n in (91,):
    nat = rp[n].get("alternate_native") or ""
    mdb = body(n)
    print("p91 native len:", len(nat), "md body len:", len(mdb), "md body stripped:", len(mdb.strip()), "nows:", len(norm(nat)), len(norm(mdb)))
    ara = [o["readings"].get("ara") for o in rp[n]["ocr"]][0]
    print("p91 ara len:", len(ara), len(ara.strip()), len(norm(ara)))
