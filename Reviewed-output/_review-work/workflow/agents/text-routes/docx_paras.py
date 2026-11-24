"""Dump every Word paragraph with its formatting, then compare with the Markdown (stdlib only)."""
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\text-routes")
sys.stdout.reconfigure(encoding="utf-8")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
bundle = ROOT / "output" / "Islamic Legal Maxims"
src = bundle / "_support" / "source.docx"

z = zipfile.ZipFile(src)
names = z.namelist()
doc = ET.fromstring(z.read("word/document.xml"))
body = doc.find(W + "body")

# Inventory of every distinct element tag used in the body (to catch tabs, breaks, fields, sdt, hyperlinks...)
tags = {}
for el in body.iter():
    t = el.tag.replace(W, "w:")
    tags[t] = tags.get(t, 0) + 1
print("== element inventory in body ==")
for t, n in sorted(tags.items()):
    print(f"  {t}: {n}")

# Top-level children of body
print("== top-level body children ==")
kinds = {}
for ch in body:
    k = ch.tag.replace(W, "w:")
    kinds[k] = kinds.get(k, 0) + 1
print(" ", kinds)


def on(el, tag):
    """True when a toggle property is present and not switched off."""
    if el is None:
        return False
    x = el.find(W + tag)
    if x is None:
        return False
    v = x.get(W + "val")
    return v not in ("0", "false", "off")


paras = []
for i, p in enumerate(body.iter(W + "p")):
    ppr = p.find(W + "pPr")
    style = None
    num = None
    jc = None
    bidi = False
    if ppr is not None:
        s = ppr.find(W + "pStyle")
        style = s.get(W + "val") if s is not None else None
        n = ppr.find(W + "numPr")
        if n is not None:
            ilvl = n.find(W + "ilvl")
            nid = n.find(W + "numId")
            num = (ilvl.get(W + "val") if ilvl is not None else None, nid.get(W + "val") if nid is not None else None)
        j = ppr.find(W + "jc")
        jc = j.get(W + "val") if j is not None else None
        bidi = ppr.find(W + "bidi") is not None
    runs = []
    for r in p.iter(W + "r"):
        rpr = r.find(W + "rPr")
        text = ""
        for node in r:
            if node.tag == W + "t":
                text += node.text or ""
            elif node.tag == W + "tab":
                text += "\t"
            elif node.tag in (W + "br", W + "cr"):
                text += "\n"
            elif node.tag == W + "noBreakHyphen":
                text += "\u2011"
            elif node.tag == W + "softHyphen":
                text += "\u00ad"
            elif node.tag == W + "sym":
                text += f"<sym {node.get(W + 'font')} {node.get(W + 'char')}>"
        runs.append({
            "text": text,
            "b": on(rpr, "b"), "bCs": on(rpr, "bCs"),
            "i": on(rpr, "i"), "iCs": on(rpr, "iCs"),
            "u": rpr is not None and rpr.find(W + "u") is not None,
            "rtl": on(rpr, "rtl"),
            "rStyle": (rpr.find(W + "rStyle").get(W + "val") if rpr is not None and rpr.find(W + "rStyle") is not None else None),
            "sz": (rpr.find(W + "szCs").get(W + "val") if rpr is not None and rpr.find(W + "szCs") is not None else None),
        })
    text = "".join(r["text"] for r in runs)
    # paragraph-mark run properties (bold on the pilcrow)
    mark_b = ppr is not None and ppr.find(W + "rPr") is not None and (on(ppr.find(W + "rPr"), "b") or on(ppr.find(W + "rPr"), "bCs"))
    paras.append({"i": i, "style": style, "num": num, "jc": jc, "bidi": bidi, "text": text, "runs": runs, "mark_bold": mark_b})

print(f"== {len(paras)} paragraphs ==")
for p in paras:
    flags = []
    if p["style"]:
        flags.append("style=" + p["style"])
    if p["num"]:
        flags.append(f"num={p['num']}")
    if p["jc"]:
        flags.append("jc=" + p["jc"])
    if any(r["b"] or r["bCs"] for r in p["runs"]):
        flags.append("BOLD:" + "|".join(repr(r["text"]) for r in p["runs"] if r["b"] or r["bCs"]))
    if any(r["i"] or r["iCs"] for r in p["runs"]):
        flags.append("ITALIC")
    if any(r["u"] for r in p["runs"]):
        flags.append("UNDERLINE")
    if any(r["rStyle"] for r in p["runs"]):
        flags.append("rStyle=" + ",".join(sorted({r["rStyle"] for r in p["runs"] if r["rStyle"]})))
    if p["mark_bold"]:
        flags.append("markBold")
    print(f"{p['i']:3d} {repr(p['text'])} {' '.join(flags)}")

(OUT / "docx_paragraphs.json").write_text(json.dumps(paras, ensure_ascii=False, indent=1), encoding="utf-8")

# Numbering definitions
if "word/numbering.xml" in names:
    num = ET.fromstring(z.read("word/numbering.xml"))
    print("== numbering.xml ==")
    for a in num.iter(W + "abstractNum"):
        aid = a.get(W + "abstractNumId")
        for lvl in a.iter(W + "lvl"):
            fmt = lvl.find(W + "numFmt")
            txt = lvl.find(W + "lvlText")
            st = lvl.find(W + "start")
            if lvl.get(W + "ilvl") in ("0", "1"):
                print(f"  abstract {aid} lvl {lvl.get(W + 'ilvl')} fmt={fmt.get(W + 'val') if fmt is not None else None} text={txt.get(W + 'val') if txt is not None else None} start={st.get(W + 'val') if st is not None else None}")
    for n in num.iter(W + "num"):
        print("  num", n.get(W + "numId"), "-> abstract", n.find(W + "abstractNumId").get(W + "val"))

# Styles: which styles have numbering or bold or outline level
st = ET.fromstring(z.read("word/styles.xml"))
print("== styles with numPr / outlineLvl / bold ==")
for s in st.iter(W + "style"):
    sid = s.get(W + "styleId")
    ppr = s.find(W + "pPr")
    rpr = s.find(W + "rPr")
    info = []
    if ppr is not None and ppr.find(W + "numPr") is not None:
        info.append("numPr")
    if ppr is not None and ppr.find(W + "outlineLvl") is not None:
        info.append("outline=" + ppr.find(W + "outlineLvl").get(W + "val"))
    if rpr is not None and (on(rpr, "b") or on(rpr, "bCs")):
        info.append("bold")
    if s.get(W + "default") == "1":
        info.append("DEFAULT(" + (s.get(W + "type") or "") + ")")
    if info:
        print(" ", sid, info)
# docDefaults
dd = st.find(W + "docDefaults")
if dd is not None:
    print("docDefaults:", ET.tostring(dd, encoding="unicode")[:800])

# Other parts that would hold text
for part in names:
    if re.match(r"word/(footnotes|endnotes|comments|header\d*|footer\d*)\.xml$", part):
        print("TEXT PART PRESENT:", part)
print("No footnotes/endnotes/comments/headers/footers parts" if not any(re.match(r"word/(footnotes|endnotes|comments|header\d*|footer\d*)\.xml$", x) for x in names) else "")

# core props (title etc.)
core = ET.fromstring(z.read("docProps/core.xml"))
print("== core.xml ==")
for el in core:
    print(" ", el.tag.split('}')[1], repr(el.text))
