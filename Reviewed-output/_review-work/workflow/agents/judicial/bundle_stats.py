"""Bundle-wide statistics for systemic findings."""
import html
import json
import re
from collections import Counter
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
md = next(B.glob("*.md")).read_bytes().decode("utf-8")
plain = html.unescape(re.sub(r"<[^>]+>", "", md))
lines = md.split("\r\n")
print("crlf lines:", md.count("\r\n"), "lf-only:", md.count("\n") - md.count("\r\n"))
print("pdf-page anchors:", md.count('<a id="pdf-page-'))
print("doubled fathatan:", plain.count("\u064b\u064b"))
print("any doubled harakat:", len(re.findall(r"([\u064b-\u0652])\1", plain)))
heads = [l for l in lines if l.startswith("#")]
print("markdown headings total:", len(heads), "non-page headings:", len([h for h in heads if "صفحة PDF" not in h]))
print("footnote refs [^:", md.count("[^"))
print("strong count:", md.count("<strong>"))
print("first 3 lines:", [l[:120] for l in lines[:3]])
# running header candidates: lines repeating many times
spans = [html.unescape(re.sub(r"<[^>]+>", "", l)).strip() for l in lines if l.startswith("<span")]
c = Counter(spans)
print("most common span lines:")
for k, v in c.most_common(25):
    print(f"  {v:4d} | {k}")
# bare digit lines (page numbers)
print("bare-number span lines:", sum(1 for s in spans if re.fullmatch(r"\d{1,3}", s)))
st = json.loads((B / "structure.json").read_text(encoding="utf-8"))
print("structure keys:", list(st.keys()))
print("text_status counts:", Counter(p["text_status"] for p in st["pages"]))
print("printed_label non-null:", sum(1 for p in st["pages"] if p.get("printed_label")))
other = {k: (v if not isinstance(v, list) else f"list({len(v)})") for k, v in st.items() if k not in ("pages",)}
print("other structure:", json.dumps(other, ensure_ascii=False)[:1500])
