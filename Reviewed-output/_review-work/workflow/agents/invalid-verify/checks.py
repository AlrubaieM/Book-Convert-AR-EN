import collections
import hashlib
import html
import json
import re
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
B = ROOT / "output" / "Invalid Administrative Decisions before the Saudi Board of Grievances"
md_path = next(B.glob("*.md"))
raw = md_path.read_text(encoding="utf-8")
lines = raw.splitlines()
plain_lines = [html.unescape(re.sub(r"<[^>]+>", "", l)) for l in lines]
plain = "\n".join(plain_lines)
st = json.loads((B / "structure.json").read_text(encoding="utf-8"))

print("== sha256")
print("md file sha", hashlib.sha256(md_path.read_bytes()).hexdigest(), "struct", st["markdown"]["sha256"])
print("pdf sha", hashlib.sha256((B / "_support" / "source.pdf").read_bytes()).hexdigest(), "struct", st["source_pdf"]["sha256"])

print("== bracket counts (plain text after unescape)")
print("'(' plain", plain.count("("), "')' plain", plain.count(")"))
print("'(' raw", raw.count("("), "')' raw", raw.count(")"))
print("'(((' non-overlapping", plain.count("((("), "regex runs of >=3 '('", len(re.findall(r"\({3,}", plain)))
runs = collections.Counter(len(m.group()) for m in re.finditer(r"\(+", plain))
print("run length distribution of '(':", sorted(runs.items()))

print("== headings")
heads = [l for l in lines if l.lstrip().startswith("#")]
print("heading lines", len(heads), "non-page headings:", [h for h in heads if not h.startswith("## صفحة PDF")][:10])
print("strong count", raw.count("<strong>"), "em count", raw.count("<em>"))

print("== page map vs anchors")
bad = []
for pg in st["pages"]:
    a, b = pg["markdown_lines"]
    n = pg["pdf_page"]
    if lines[a - 1].strip() != f'<a id="pdf-page-{n}"></a>':
        bad.append((n, "start", lines[a - 1][:60]))
    # next page anchor must be at b+1
    if n < len(st["pages"]):
        if lines[b].strip() != f'<a id="pdf-page-{n+1}"></a>':
            bad.append((n, "end", lines[b][:60]))
    else:
        if b != len(lines):
            bad.append((n, "last-end", b, len(lines)))
print("page map mismatches:", bad[:10], "total", len(bad))
print("text_status counter:", collections.Counter(p["text_status"] for p in st["pages"]))

print("== first/last content lines per page")
first_not_header = []
no_fused = []
pn_ok = 0
for pg in st["pages"]:
    a, b = pg["markdown_lines"]
    body = [plain_lines[i - 1].strip() for i in range(a, b + 1)]
    body = [x for x in body if x and not x.startswith("##")]
    if body[0] != "معيار القرار الإداري المنعدم":
        first_not_header.append((pg["pdf_page"], body[0][:50]))
    last = body[-1]
    if not ("محكمةالعدد" in last or "2025ممجلة" in last):
        no_fused.append((pg["pdf_page"], last[:80]))
    if body[-2] == pg["printed_label"]:
        pn_ok += 1
print("pages whose first line is not the header text:", first_not_header)
print("pages whose last line lacks fused footer:", no_fused)
print("pages where 2nd-last line == printed page number:", pn_ok)
print("count of header text lines:", sum(1 for l in plain_lines if l.strip() == "معيار القرار الإداري المنعدم"))

print("== digits 1/2 outside footer and page-number lines")
cnt = collections.Counter()
examples = []
for i, l in enumerate(plain_lines, 1):
    s = l.strip()
    if "مجلة علمية محكمة" in s or re.fullmatch(r"\d+", s) or s.startswith("## صفحة PDF"):
        continue
    for ch in "12":
        c = s.count(ch)
        if c:
            cnt[ch] += c
            if len(examples) < 15:
                examples.append((i, s[:90]))
print(cnt)
for e in examples:
    print(e)

print("== tanween forms")
for w in ["نزولًا", "وحديثًا", "قديمًا"]:
    idx = [m.start() for m in re.finditer(re.escape(w), plain)]
    print(w, len(idx))
for m in re.finditer("\u064b\u064b", plain):
    ln = plain.count("\n", 0, m.start()) + 1
    print("double fathatan at md line", ln, repr(plain_lines[ln - 1][:60]))
