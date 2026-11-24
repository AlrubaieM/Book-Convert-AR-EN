"""Bundle-wide counts for systemic claims."""
import re
from pathlib import Path

OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")

pages = {}
for f in sorted(OUT.glob("md_p[0-9][0-9][0-9].txt")):
    n = int(f.stem[4:7])
    pages[n] = f.read_text(encoding="utf-8")

def lines_of(n):
    out = []
    for ln in pages[n].splitlines():
        s = ln.strip()
        if not s or s.startswith("<div") or s.startswith("</div") or s.startswith("<a id"):
            continue
        s = re.sub(r"</?strong>", "", s).strip()
        out.append(s)
    return out

# ornament lines
orn = [(n, l) for n in pages for l in lines_of(n) if l in ("][", "[]", "]", "[")]
print("ornament ][ lines:", len(orn), sorted(set(n for n, _ in orn)))
anyb = [(n, l) for n in pages for l in lines_of(n) if "][" in l]
print("lines containing ][:", len(anyb))

# first line of odd pages 5-31
print("--- first 2 lines of odd pages 5..31 ---")
for n in range(5, 33, 2):
    ls = lines_of(n)
    print(n, ls[:2])
print("--- first 2 lines of odd pages 33..93 ---")
for n in range(33, 95, 2):
    ls = lines_of(n)
    print(n, ls[:2])
print("--- first 2 lines of even pages ---")
for n in range(4, 95, 2):
    ls = lines_of(n)
    print(n, ls[:2])
