import sys, json, re, html, collections
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
for b in sorted(p for p in OUT.iterdir() if p.is_dir()):
    rp = b / "_support" / "review.json"
    r = json.loads(rp.read_text(encoding="utf-8"))
    if "pages" not in r: continue
    compact = len(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode())
    parts = collections.Counter()
    for p in r["pages"]:
        for k, v in p.items():
            parts[k] += len(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode())
    tot = sum(parts.values())
    print(f"== {b.name[:45]}: file {rp.stat().st_size:,} B, compact {compact:,} B; share by page key:",
          {k: f"{v/tot:.0%}" for k, v in parts.most_common(4)})
# OCR misread example in Types running footer
b = OUT / "Types of Administrative Decisions and Criteria for Distinguishing Them"
s = json.loads((b / "structure.json").read_text(encoding="utf-8"))
lines = (b / s["markdown"]["file"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")
years = collections.Counter()
for l in lines:
    t = html.unescape(re.sub(r"<[^>]+>", "", l))
    m = re.search(r"جمادى الأولى\s*(\S+)", t)
    if m: years[m[1]] += 1
print("Types footer 'جمادى الأولى <year>' readings (printed: ١٤٤١هـ):", dict(years))
