import html
import json
import re
import sys
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Invalid Administrative"))
md = next(bundle.glob("*.md"))
out = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\invalid")

raw = md.read_bytes()
text = raw.decode("utf-8")
lines = text.split("\r\n")
print("total lines", len(lines), "crlf count", raw.count(b"\r\n"), "lf count", raw.count(b"\n"))

st = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
print("structure keys", list(st.keys()) if isinstance(st, dict) else type(st))

pages = [int(a) for a in sys.argv[1:]] or [1, 6, 20, 40, 68]
anchor_re = re.compile(r'<a id="pdf-page-(\d+)"></a>')
idx = {}
for i, ln in enumerate(lines):
    m = anchor_re.search(ln)
    if m:
        idx[int(m.group(1))] = i
sorted_pages = sorted(idx)
for n in pages:
    s = idx[n]
    nxt = [p for p in sorted_pages if p > n]
    e = idx[nxt[0]] if nxt else len(lines)
    seg = lines[s:e]
    rawf = out / f"p{n}-raw.txt"
    rawf.write_text("\n".join(f"{s+1+k}: {l}" for k, l in enumerate(seg)), encoding="utf-8")
    plain = []
    for k, l in enumerate(seg):
        t = html.unescape(re.sub(r"<[^>]+>", "", l))
        plain.append(f"{s+1+k}: {t}")
    (out / f"p{n}-plain.txt").write_text("\n".join(plain), encoding="utf-8")
    print(n, "lines", s + 1, "to", e)
