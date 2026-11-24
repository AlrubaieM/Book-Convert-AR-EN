import hashlib
import html
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in ROOT.iterdir() if p.name.startswith("Types of Administrative"))
OUT = Path(__file__).parent
md_path = next(bundle.glob("*.md"))
raw_bytes = md_path.read_bytes()
raw = raw_bytes.decode("utf-8")
out = []
P = out.append

# ---------- file-level facts
P(f"md sha256 = {hashlib.sha256(raw_bytes).hexdigest()}")
pdf_bytes = (bundle / "_support" / "source.pdf").read_bytes()
P(f"pdf sha256 = {hashlib.sha256(pdf_bytes).hexdigest()}")
s = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
P(f"structure md sha = {s['markdown']['sha256']}  pdf sha = {s['source_pdf']['sha256']}")
crlf = raw.count("\r\n")
lf = raw.count("\n")
P(f"CRLF count={crlf} LF count={lf} (bare LF={lf - crlf})")

# ---------- unescape text
lines = raw.split("\n")
span_re = re.compile(r'<span dir="auto">(.*)</span>\s*$')
text_lines = []
for i, l in enumerate(lines, 1):
    m = span_re.search(l.rstrip("\r"))
    if m:
        text_lines.append((i, html.unescape(m.group(1))))
body = "\n".join(t for _, t in text_lines)
full_unesc = html.unescape(raw)

P(f"span lines = {len(text_lines)}")
P(f"Arabic comma U+060C in md (unescaped full) = {full_unesc.count(chr(0x060C))}")
P(f"Arabic comma in raw md = {raw.count(chr(0x060C))}  &#1548; entity = {raw.count('&#1548;')} &#x60c; = {raw.lower().count('&#x60c;')}")
har = Counter(c for c in full_unesc if 0x064B <= ord(c) <= 0x0652)
P(f"harakat in md = {sum(har.values())} {dict((hex(ord(k)), v) for k, v in har.items())}")
P(f"U+0670 superscript alef in md = {full_unesc.count(chr(0x0670))}")

# headings / bold / OCR words
heads = [l for l in lines if l.startswith("#")]
P(f"heading lines = {len(heads)}; non-page headings = {[h for h in heads if not h.startswith('## صفحة PDF') ]}")
P(f"<strong> = {raw.count('<strong>')}  ** = {raw.count('**')}  <b> = {raw.count('<b>')}")
for w in ["OCR", "ocr", "Tesseract", "tesseract", "unverified", "illegible", "front matter", "---"]:
    P(f"count '{w}' = {raw.count(w)}")
P(f"first 3 lines: {lines[:3]!r}")

# words
tok = re.findall(r"\S+", body)
P(f"tokens in body = {len(tok)}")
fi = [t for t in tok if t == "في"]
P(f"standalone 'في' tokens in md = {len(fi)}")
fi_any = len(re.findall(r"(?<![\u0621-\u064A])في(?![\u0621-\u064A])", body))
P(f"'في' as a separate word (regex) = {fi_any}")
junk_forms = ["4", "#", "2", "4#", "2#", "ك#", "ل#", "ي"]
jc = {j: sum(1 for t in tok if t == j) for j in junk_forms}
P(f"junk token counts: {jc}  sum(excl ي)={sum(v for k, v in jc.items() if k != 'ي')}")
hash_tokens = Counter(t for t in tok if "#" in t)
P(f"tokens containing '#': {hash_tokens.most_common(30)}")
final_hamza = re.findall(r"[\u0621-\u064A]+ء(?= )", body)
P(f"word-final ء before a space = {len(final_hamza)}")
P(f"sample: {Counter(final_hamza).most_common(40)}")
for w in ["إداريء", "يظهرء", "إليهاء", "بشأنهاء", "التصرفء", "الحقوقء", "نظاماء", "والسدادء"]:
    P(f"  {w}: {body.count(w)}")

# strings presence
probes = ["المقدمة", "بحث محكم", "متفقة مع النقد", "فبدراسة", "التصرف منها قرار سلبي", "منها قرار سلبي",
          "سنوضحها", "التوصيات", "وفقا للأنظمة", "للأنظمة واللوائح", "مستمرا.", "الرخصة", "يتجدد بتجدد",
          "امتناع عن هذا الواجب", "مهمة الترخيص", "النتائج", "التراخيص", "فلا يتحصن", "«", "»", "ﷺ", "يله",
          "قاضي", "قاضى", "الضمنى", "الفرنسى", "يعنى", "الادارية", "اصدار", "اداري", "الارادة", "الايجابي",
          "للطمن", "بإلغاكه", "مرف ", "ومعرقة", "الثانيك", "الآصل", "95", "ااا", "تة", " ز ", "57", "48", "85", "67", "50",
          "729", "730", "237", "337", "427", "59", "1424", "1430", "1441", "1411"]
for pr in probes:
    hits = [i for i, t in text_lines if pr in t]
    P(f"probe {pr!r}: {len(hits)} lines {hits[:12]}")

# footers
date_spans = [i for i, t in text_lines if "جمادى" in t]
name_spans = [i for i, t in text_lines if "مجلة ديوان المظالم" in t]
P(f"date-line spans (جمادى) = {len(date_spans)}; journal-name spans = {len(name_spans)}")
P("date lines text: " + " || ".join(t for i, t in text_lines if "جمادى" in t))
P("name lines text: " + " || ".join(t for i, t in text_lines if "مجلة ديوان المظالم" in t))
just_lines = [(i, t) for i, t in text_lines if t.strip() in ("3", "!", "ز")]
P(f"lines that are only '3' / '!' / 'ز': {just_lines}")

# structure.json
pages = s["pages"]
P(f"structure pages={len(pages)} printed_label null={sum(1 for p in pages if p['printed_label'] is None)} "
  f"text_status={Counter(p['text_status'] for p in pages)} sections={s['sections']} objects={s['objects']} outline={s['pdf_outline']}")
P(f"structure keys per page: {sorted(set(k for p in pages for k in p))}")

# check markdown_lines ranges vs anchors
bad = []
for p in pages:
    a, b = p["markdown_lines"]
    if lines[a - 1].rstrip("\r") != f'<a id="pdf-page-{p["pdf_page"]}"></a>':
        bad.append((p["pdf_page"], a, lines[a - 1][:40]))
P(f"markdown_lines start mismatches: {bad}")
P(f"last page range {pages[-1]['markdown_lines']} total md lines {len(lines)}")

(OUT / "analysis.txt").write_text("\n".join(out), encoding="utf-8")
print("done")
