"""Correlate full-page OCR with U+FFFD in the native reading and compare MD to readings."""
import html
import json
import re
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
md = next(B.glob("*.md")).read_bytes().decode("utf-8")
lines = md.split("\r\n")
st = json.loads((B / "structure.json").read_text(encoding="utf-8"))
rv = json.loads((B / "_support" / "review.json").read_text(encoding="utf-8"))
rvp = {p["page"]: p for p in rv["pages"]}


def norm(s):
    return re.sub(r"\s+", "", s)


both = fffd_no_ocr = ocr_no_fffd = 0
detail = []
for p in st["pages"]:
    n = p["pdf_page"]
    r = rvp[n]
    alt = r.get("alternate_native") or ""
    has_fffd = "\ufffd" in alt
    ocr = r.get("ocr", [])
    s, e = p["markdown_lines"]
    mdtext = "".join(html.unescape(re.sub(r"<[^>]+>", "", l)) for l in lines[s - 1:e] if l.startswith("<span"))
    src = "-"
    if ocr:
        ara = ocr[0]["readings"].get("ara", "")
        src = "ara" if norm(ara)[:200] and norm(mdtext)[:40] == norm(ara)[:40] else "?"
    if ocr and has_fffd:
        both += 1
    elif has_fffd:
        fffd_no_ocr += 1
    elif ocr:
        ocr_no_fffd += 1
    alt_len = len(norm(alt))
    detail.append(f"p{n}: fffd={has_fffd} ocr={bool(ocr)} md_from={src} alt_chars={alt_len} md_chars={len(norm(mdtext))}")
print("ocr&fffd", both, "fffd_only", fffd_no_ocr, "ocr_only", ocr_no_fffd)
print("\n".join(d for d in detail if "ocr=True" in d or "fffd=True" in d))
