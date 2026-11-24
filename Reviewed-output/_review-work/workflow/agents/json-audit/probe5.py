import sys, json, re, html, collections
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
b = OUT / "Types of Administrative Decisions and Criteria for Distinguishing Them"
s = json.loads((b / "structure.json").read_text(encoding="utf-8"))
lines = (b / s["markdown"]["file"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")
years = collections.Counter()
for l in lines:
    t = html.unescape(re.sub(r"<[^>]+>", "", l))
    m = re.search(r"جمادى الأولى\s*(\S+)", t)
    if m: years[m[1]] += 1
print("Types footer readings after 'جمادى الأولى' (printed ١٤٤١هـ):", dict(years))
print("Verses on Injustice _support:", [f.name for f in (OUT / "Verses on Injustice" / "_support").iterdir()])
