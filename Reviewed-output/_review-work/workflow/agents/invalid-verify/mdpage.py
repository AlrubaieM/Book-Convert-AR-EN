import html
import json
import re
import sys
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Invalid Administrative Decisions before the Saudi Board of Grievances")
md_path = next(B.glob("*.md"))
lines = md_path.read_text(encoding="utf-8").splitlines()
st = json.loads((B / "structure.json").read_text(encoding="utf-8"))
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\invalid-verify")


def clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s)


mode = sys.argv[1]
if mode == "page":
    out = []
    for p in sys.argv[2:]:
        p = int(p)
        pg = st["pages"][p - 1]
        a, b = pg["markdown_lines"]
        out.append(f"===== PDF page {p} (md lines {a}-{b}) label={pg['printed_label']}")
        for i in range(a, b + 1):
            out.append(f"{i}: RAW: {lines[i-1]}")
            out.append(f"{i}: TXT: {clean(lines[i-1])}")
    (OUT / f"page_{'_'.join(sys.argv[2:])}.txt").write_text("\n".join(out), encoding="utf-8")
    print("written", OUT / f"page_{'_'.join(sys.argv[2:])}.txt")
elif mode == "keys":
    print({k: (v if not isinstance(v, list) else f"list[{len(v)}]") for k, v in st.items() if k != "pages"})
    for k, v in st.items():
        if k not in ("pages",):
            print(k, json.dumps(v, ensure_ascii=False)[:2000])
