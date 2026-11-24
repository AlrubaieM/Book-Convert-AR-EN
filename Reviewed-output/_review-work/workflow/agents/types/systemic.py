"""Bundle-wide systemic measurements: md vs the PDF's own (glyph-garbled) text layer."""
import html
import re
from collections import Counter
from pathlib import Path

import pymupdf

BUNDLE = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Types of Administrative Decisions and Criteria for Distinguishing Them")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\types")

md_text = next(BUNDLE.glob("*.md")).read_bytes().decode("utf-8")
lines = md_text.split("\r\n")
anchors = {}
for i, ln in enumerate(lines):
    m = re.match(r'<a id="pdf-page-(\d+)"></a>', ln)
    if m:
        anchors[int(m.group(1))] = i
order = sorted(anchors)


def md_page_lines(p):
    s = anchors[p]
    nxt = [q for q in order if q > p]
    e = anchors[nxt[0]] if nxt else len(lines)
    out = []
    for l in lines[s:e]:
        for sp in re.findall(r'<span dir="auto">(.*?)</span>', l):
            out.append(html.unescape(re.sub(r"<[^>]+>", "", sp)))
    return out


ARABIC = re.compile(r"[\u0621-\u064A]")
FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})


def letters(s):
    return Counter(c for c in s.translate(FOLD) if ARABIC.match(c))


def sim(a, b):
    if not a or not b:
        return 0.0
    inter = sum((a & b).values())
    return inter / max(sum(a.values()), 1)  # recall of text-layer letters


doc = pymupdf.open(BUNDLE / "_support" / "source.pdf")
rep = []
tot_tl = tot_missing = 0
tot_md_words = 0
missing_examples = []
diac = Counter()
for p in order:
    page = doc[p - 1]
    tl_lines = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(sp["text"] for sp in ln["spans"]).strip()
            if t:
                tl_lines.append((ln["bbox"][1], t))
    tl = [t for _, t in tl_lines]
    # drop running footer (first two lines of layer are the footer in this PDF)
    body_tl = [t for t in tl if "مجلة ديوان المظالم" not in t and "السنة" not in t]
    mdl = md_page_lines(p)
    tot_md_words += sum(len(x.split()) for x in mdl)
    mdc = [letters(x) for x in mdl]
    # also allow a text-layer line to be split across two md lines / joined
    miss = []
    for t in body_tl:
        lt = letters(t)
        if sum(lt.values()) < 4:
            continue
        best = max((sim(lt, m) for m in mdc), default=0)
        # combined adjacent md lines
        for i in range(len(mdc) - 1):
            best = max(best, sim(lt, mdc[i] + mdc[i + 1]) * 0.98)
        tot_tl += 1
        if best < 0.6:
            miss.append((round(best, 2), t))
    tot_missing += len(miss)
    rep.append((p, len(body_tl), len(mdl), len(miss)))
    for m in miss:
        missing_examples.append((p, m))
    full_tl = "\n".join(tl)
    full_md = "\n".join(mdl)
    for name, ch in [("tanween_fath", "\u064b"), ("tanween_damm", "\u064c"), ("tanween_kasr", "\u064d"), ("fatha", "\u064e"), ("damma", "\u064f"), ("kasra", "\u0650"), ("shadda", "\u0651"), ("sukun", "\u0652")]:
        diac[(name, "tl")] += full_tl.count(ch)
        diac[(name, "md")] += full_md.count(ch)
    diac[("arabic_comma_or_latin_comma", "tl")] += full_tl.count(",") + full_tl.count("،")
    diac[("arabic_comma", "md")] += full_md.count("،")
    diac[("latin_comma", "md")] += full_md.count(",")
    diac[("word_ending_hamza_before_space", "md")] += len(re.findall(r"[\u0621-\u064A]ء(?=\s)", full_md))
    diac[("fi_tokens_tl(يف)", "tl")] += len(re.findall(r"(?<![\u0621-\u064A])يف(?![\u0621-\u064A])", full_tl))
    diac[("fi_tokens_md(في)", "md")] += len(re.findall(r"(?<![\u0621-\u064A])في(?![\u0621-\u064A])", full_md))
    diac[("fi_junk_md(4|#|2|4#|2#|ك#|ل#)", "md")] += len(re.findall(r"(?<!\S)(?:4#?|2#?|#|ك#|ل#|!4)(?!\S)", full_md))

with open(OUT / "systemic.txt", "w", encoding="utf-8") as f:
    f.write(f"text-layer body lines checked: {tot_tl}; flagged missing (letter recall<0.6): {tot_missing}\n")
    f.write(f"md words (all pages, incl furniture): {tot_md_words}\n")
    for r in rep:
        f.write(f"page {r[0]}: tl_body_lines={r[1]} md_lines={r[2]} flagged_missing={r[3]}\n")
    f.write("\n--- counts ---\n")
    for k, v in sorted(diac.items()):
        f.write(f"{k}: {v}\n")
    f.write("\n--- missing examples ---\n")
    for p, (s, t) in missing_examples:
        f.write(f"p{p} [{s}] {t}\n")
print("ok")
