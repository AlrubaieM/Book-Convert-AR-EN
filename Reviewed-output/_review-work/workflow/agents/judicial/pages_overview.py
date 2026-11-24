"""Per-page overview: OCR use, first/last lines, glitch counts."""
import html
import json
import re
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial\pages_overview.txt")
md = next(B.glob("*.md")).read_bytes().decode("utf-8")
lines = md.split("\r\n")
st = json.loads((B / "structure.json").read_text(encoding="utf-8"))
rv = json.loads((B / "_support" / "review.json").read_text(encoding="utf-8"))
rvp = {p["page"]: p for p in rv["pages"]}


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


tot = {"ocr_pages": 0, "fullpage_ocr": 0, "partial_ocr": 0, "lam_alef_tanween": 0, "double_tanween": 0,
       "unread_band_pages": 0, "unread_bands": 0, "brackets_ornament": 0, "guillemet_like": 0}
rows = []
for p in st["pages"]:
    n = p["pdf_page"]
    s, e = p["markdown_lines"]
    seg = [plain(l) for l in lines[s - 1:e] if l.startswith("<span")]
    text = "\n".join(seg)
    r = rvp[n]
    ocr = r.get("ocr", [])
    full = sum(1 for o in ocr if o.get("clip") and o["clip"][2] - o["clip"][0] > 400 and o["clip"][3] - o["clip"][1] > 600)
    used_ocr = False
    if ocr:
        tot["ocr_pages"] += 1
        if full:
            tot["fullpage_ocr"] += 1
        else:
            tot["partial_ocr"] += 1
    bands = sum(1 for d in r["issue_details"] if d["kind"] == "ocr-unread-ink-band" and d.get("model") == "ara")
    if bands:
        tot["unread_band_pages"] += 1
        tot["unread_bands"] += bands
    lat = len(re.findall(r"(?<![\u0600-\u06FF])ل\u064bا(?![\u0600-\u06FF])", text)) + len(re.findall(r"ال\u064bا", text))
    dbl = text.count("\u064b\u064b")
    br = sum(1 for x in seg if x == "][")
    gl = text.count("»")
    tot["lam_alef_tanween"] += lat
    tot["double_tanween"] += dbl
    tot["brackets_ornament"] += br
    tot["guillemet_like"] += gl
    first = seg[0] if seg else ""
    last = seg[-1] if seg else ""
    rows.append(f"p{n:3d} ocr={'FULL' if full else ('part' if ocr else '-'):4s} bands={bands} lamalefT={lat} dblT={dbl} br={br} »={gl} | first={first[:60]!r} | last={last[:30]!r}")
with OUT.open("w", encoding="utf-8") as f:
    f.write(json.dumps(tot, ensure_ascii=False) + "\n")
    f.write("\n".join(rows))
print("ok")
