"""Compare every Word paragraph with the Markdown, codepoint by codepoint (stdlib + markdown-it if present)."""
import hashlib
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
md_path = bundle / "Islamic Legal Maxims.md"
raw_md = md_path.read_bytes()

print("md bytes:", len(raw_md), "BOM:", raw_md.startswith(b"\xef\xbb\xbf"), "CRLF:", b"\r\n" in raw_md, "CR:", b"\r" in raw_md,
      "ends with LF:", raw_md.endswith(b"\n"), "trailing blank lines:", raw_md.endswith(b"\n\n"))
md = raw_md.decode("utf-8")
lines = md.split("\n")
print("md line count (split):", len(lines), "last element empty:", lines[-1] == "")

# ---- Word paragraphs (body order), keep exact text including whitespace
z = zipfile.ZipFile(src)
doc = ET.fromstring(z.read("word/document.xml"))
body = doc.find(W + "body")
wparas = []
for i, p in enumerate(body.iter(W + "p")):
    t = "".join((n.text or "") if n.tag == W + "t" else "\t" if n.tag == W + "tab" else "\n" if n.tag in (W + "br", W + "cr") else ""
                for r in p.iter(W + "r") for n in r)
    has_pb = any(True for _ in p.iter(W + "lastRenderedPageBreak"))
    wparas.append({"i": i, "text": t, "page_break_before": has_pb})
print("word paragraphs:", len(wparas), "non-empty:", sum(1 for p in wparas if p["text"].strip()))
for p in wparas:
    if p["page_break_before"]:
        print("lastRenderedPageBreak inside Word paragraph", p["i"], repr(p["text"][:40]))

# ---- Markdown blocks via markdown-it (falls back to line split)
try:
    from markdown_it import MarkdownIt
    tokens = MarkdownIt("commonmark", {"html": True}).enable("table").parse(md)
    blocks = []
    for k, tok in enumerate(tokens):
        if tok.type in ("heading_open", "paragraph_open"):
            inline = tokens[k + 1]
            # plain text = concatenation of text children (escapes already resolved by the parser)
            plain = "".join(c.content if c.type in ("text", "code_inline") else ("\n" if c.type in ("softbreak", "hardbreak") else "")
                            for c in inline.children)
            blocks.append({"kind": "heading" if tok.type == "heading_open" else "para", "level": int(tok.tag[1:]) if tok.tag.startswith("h") and tok.tag != "hr" and tok.type == "heading_open" else None,
                           "line": tok.map[0] + 1, "end": tok.map[1], "source": inline.content, "plain": plain,
                           "children": [c.type for c in inline.children]})
    parser = "markdown-it-py"
except ImportError:
    parser = "line-split"
    blocks = []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        m = re.match(r"(#{1,6}) (.*)", line)
        blocks.append({"kind": "heading" if m else "para", "level": len(m[1]) if m else None, "line": n, "end": n,
                       "source": m[2] if m else line, "plain": m[2] if m else line, "children": []})
print("markdown parser:", parser, "blocks:", len(blocks), "headings:", sum(b["kind"] == "heading" for b in blocks))

# ---- Align: Word non-empty paragraphs vs Markdown blocks in order
nonempty = [p for p in wparas if p["text"].strip()]
results = []
exact_after_strip = 0
mismatches = []
for k, (wp, mb) in enumerate(zip(nonempty, blocks)):
    w_strip = wp["text"].strip()
    w_ws_collapsed = re.sub(r"\s+", " ", w_strip)
    same = w_strip == mb["plain"]
    same_collapsed = w_ws_collapsed == mb["plain"]
    raw_same = wp["text"] == mb["plain"]
    if same:
        exact_after_strip += 1
    entry = {"word_para": wp["i"], "md_line": mb["line"], "kind": mb["kind"], "level": mb["level"],
             "raw_identical": raw_same, "identical_after_strip": same, "identical_after_ws_collapse": same_collapsed,
             "word_leading_ws": len(wp["text"]) - len(wp["text"].lstrip()), "word_trailing_ws": len(wp["text"]) - len(wp["text"].rstrip()),
             "md_source_has_backslash": "\\" in mb["source"], "md_children": sorted(set(mb["children"]))}
    results.append(entry)
    if not same:
        mismatches.append((wp, mb))
print("pairs compared:", len(results), "| Word non-empty:", len(nonempty), "| MD blocks:", len(blocks))
print("identical after trimming leading/trailing whitespace:", exact_after_strip)
print("raw identical (incl. whitespace):", sum(r["raw_identical"] for r in results))
print("pairs whose Word text had leading whitespace:", sum(1 for r in results if r["word_leading_ws"]),
      "trailing whitespace:", sum(1 for r in results if r["word_trailing_ws"]))
for wp, mb in mismatches:
    print("MISMATCH word", wp["i"], repr(wp["text"]), "md", mb["line"], repr(mb["plain"]))

# heading alignment check: Word paragraph kinds vs md kinds
heading_ok = all((r["kind"] == "heading") == (r["word_para"] % 2 == 0) for r in results)
print("headings are exactly the even Word paragraphs (rule labels):", heading_ok)
print("all headings level 2:", all(r["level"] == 2 for r in results if r["kind"] == "heading"))
print("md inline children types used:", sorted({c for r in results for c in r["md_children"]}))
print("any backslash in md:", "\\" in md)

# ---- Codepoint-level comparison of all text (whitespace-insensitive), order preserved
w_all = "".join(p["text"] for p in wparas)
m_all = "".join(b["plain"] for b in blocks)
w_nows = re.sub(r"\s+", "", w_all)
m_nows = re.sub(r"\s+", "", m_all)
print("non-whitespace codepoints  word:", len(w_nows), " md:", len(m_nows), " identical sequence:", w_nows == m_nows)
print("NFC(word)==word:", unicodedata.normalize("NFC", w_all) == w_all, " NFC(md)==md:", unicodedata.normalize("NFC", m_all) == m_all)


def inventory(s):
    cats = {
        "arabic_letters": lambda c: "\u0621" <= c <= "\u064A" or c in "\u0671\u06A9\u06AF\u06CC\u06C1\u06D2",
        "harakat_064B_0652": lambda c: "\u064B" <= c <= "\u0652",
        "other_marks_0653_065F_0670": lambda c: "\u0653" <= c <= "\u065F" or c == "\u0670",
        "tatweel_0640": lambda c: c == "\u0640",
        "arabic_indic_digits_0660": lambda c: "\u0660" <= c <= "\u0669",
        "ext_arabic_indic_digits_06F0": lambda c: "\u06F0" <= c <= "\u06F9",
        "ascii_digits": lambda c: "0" <= c <= "9",
        "presentation_forms_A_FB50_FDFF": lambda c: "\uFB50" <= c <= "\uFDFF",
        "presentation_forms_B_FE70_FEFF": lambda c: "\uFE70" <= c <= "\uFEFE",
        "nbsp_00A0": lambda c: c == "\u00a0",
        "zwnj_zwj_200C_200D": lambda c: c in "\u200c\u200d",
        "lrm_rlm_alm": lambda c: c in "\u200e\u200f\u061c",
        "bidi_embed_isolate": lambda c: "\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069",
        "bom_feff": lambda c: c == "\ufeff",
        "arabic_comma_semicolon_qmark": lambda c: c in "\u060c\u061b\u061f",
        "latin_punct": lambda c: c in ".,:;!?()[]{}\"'-",
        "backslash": lambda c: c == "\\",
        "guillemets_and_ornate": lambda c: c in "\u00ab\u00bb\ufd3e\ufd3f",
    }
    return {k: sum(1 for c in s if f(c)) for k, f in cats.items()}


iw, im = inventory(w_all), inventory(m_all)
print("== character inventory (word vs md) ==")
for k in iw:
    flag = "" if iw[k] == im[k] else "   <-- DIFFERENT"
    print(f"  {k:34s} {iw[k]:6d} {im[k]:6d}{flag}")

# Mark sequences: list every base+marks cluster that carries a mark, with codepoint order, for both
def clusters(s):
    out = []
    for m in re.finditer(r".[\u064B-\u065F\u0670]+", s):
        out.append(m[0])
    return out

cw, cm = clusters(w_all), clusters(m_all)
print("marked clusters word:", len(cw), "md:", len(cm), "same order & codepoints:", cw == cm)
for c in cw:
    print("   ", c, " ".join(f"U+{ord(x):04X}" for x in c))
# is the mark order canonical?
noncanon = [c for c in cw if unicodedata.normalize("NFD", c) != c]
print("clusters whose mark order is not canonical (would change under NFC/NFD):", [(c, " ".join(f"U+{ord(x):04X}" for x in c)) for c in noncanon])

# Pandoc escape audit on the markdown source lines
print("== markdown source lines with backslash or special chars ==")
for n, line in enumerate(lines, 1):
    if re.search(r"[\\*_`<>\[\]]", line):
        print("  line", n, repr(line))

# structure.json verification
sj = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
print("== structure.json checks ==")
print("schema_version", sj["schema_version"], "| md sha matches:", sj["markdown"]["sha256"] == hashlib.sha256(raw_md).hexdigest(),
      "| source sha matches docx:", sj["source"]["sha256"] == hashlib.sha256(src.read_bytes()).hexdigest())
bad = []
for s in sj["sections"]:
    line = lines[s["markdown_line"] - 1]
    m = re.match(r"(#{1,6}) (.*)$", line)
    ok = bool(m) and len(m[1]) == s["level"] and m[2] == s["title"]
    if not ok:
        bad.append((s, line))
print("sections:", len(sj["sections"]), "| pointing at correct heading line with equal title & level:", len(sj["sections"]) - len(bad))
for s, line in bad:
    print("  BAD", s, repr(line))
md_heads = [(n, l) for n, l in enumerate(lines, 1) if re.match(r"#{1,6} ", l)]
print("headings in md:", len(md_heads), "| indexed:", len(sj["sections"]), "| set equal:", [n for n, _ in md_heads] == [s["markdown_line"] for s in sj["sections"]])
titles = [s["title"] for s in sj["sections"]]
print("duplicate titles:", len(titles) - len(set(titles)))
# body end lines a consumer must infer
print("last md line with text:", max(n for n, l in enumerate(lines, 1) if l.strip()))

(OUT / "docx_compare_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
