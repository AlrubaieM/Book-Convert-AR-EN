"""Audit the Verses on Injustice Markdown: characters, list structure, reference/link consistency."""
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\text-routes")
sys.stdout.reconfigure(encoding="utf-8")
from markdown_it import MarkdownIt

b = ROOT / "output" / "Verses on Injustice"
raw = (b / "Verses on Injustice.md").read_bytes()
text = raw.decode("utf-8")
lines = text.splitlines()

# ---- 1. character inventory of everything outside ASCII + basic Arabic letters
counts = collections.Counter(text)
print("== non-ASCII, non-basic-Arabic-letter codepoints ==")
for ch, n in sorted(counts.items(), key=lambda kv: ord(kv[0])):
    o = ord(ch)
    if o < 0x80 or (0x0621 <= o <= 0x063A) or (0x0641 <= o <= 0x064A):
        continue
    print(f"  U+{o:04X} {unicodedata.name(ch, '?'):45s} {n:5d}  NFKC->{unicodedata.normalize('NFKC', ch)!r}  bidi={unicodedata.bidirectional(ch)} mirrored={unicodedata.mirrored(ch)}")
print("ASCII digits total:", sum(counts[d] for d in "0123456789"))
print("NFC(text)==text:", unicodedata.normalize("NFC", text) == text, "| NFKC(text)==text:", unicodedata.normalize("NFKC", text) == text)

# where do ASCII digits occur outside URLs and list markers?
stray = []
for n, l in enumerate(lines, 1):
    s = re.sub(r"\]\([^)]*\)", "]()", l)          # drop link targets
    s = re.sub(r"^\s*\d+\.\s", "", s)              # drop list markers
    if re.search(r"[0-9]", s):
        stray.append((n, s[:80]))
print("ASCII digits outside URLs/list markers:", stray)

# Tatweel contexts
print("== tatweel contexts ==")
for n, l in enumerate(lines, 1):
    for m in re.finditer("\u0640", l):
        print("  line", n, repr(l[max(0, m.start() - 15): m.end() + 15]))
# End of ayah contexts
print("== U+06DD contexts ==")
for n, l in enumerate(lines, 1):
    if "\u06dd" in l:
        print("  line", n, l.count("\u06dd"), "marks")
# harakat contexts
print("== words carrying harakat ==")
hw = collections.Counter()
for m in re.finditer(r"\S*[\u064B-\u0652]\S*", text):
    hw[m[0]] += 1
for w, n in hw.most_common():
    print("  ", n, w, " ".join(f"{ord(c):04X}" for c in w if 0x064B <= ord(c) <= 0x0652))
noncanon = [w for w in hw if unicodedata.normalize("NFC", w) != w]
print("words whose mark order changes under NFC:", noncanon)

# ---- 2. ornate parentheses order (RTL opening should be U+FD3F, closing U+FD3E in logical order)
opens = text.count("\ufd3f")
closes = text.count("\ufd3e")
pairs_ok = all(seg.count("\ufd3f") == seg.count("\ufd3e") for seg in lines)
print("ornate U+FD3F:", opens, "U+FD3E:", closes, "balanced per line:", pairs_ok)
first = [l for l in lines if "\ufd3f" in l][0]
print("first ornate use, logical order: first char of quote is", f"U+{ord(first[first.index(chr(0xFD3F)) if chr(0xFD3F) in first else 0]):04X}")
quote_order = all(l.index("\ufd3f") < l.index("\ufd3e") for l in lines if "\ufd3f" in l and "\ufd3e" in l)
print("every line: U+FD3F precedes U+FD3E (opening on the right in RTL):", quote_order)
print("guillemets « »:", counts["\u00ab"], counts["\u00bb"], "balanced per line:", all(l.count("\u00ab") == l.count("\u00bb") for l in lines))

# ---- 3. list structure via markdown-it
md = MarkdownIt("commonmark", {"html": True}).enable("table")
tokens = md.parse(text)
lists = []
stack = []
for i, t in enumerate(tokens):
    if t.type == "ordered_list_open":
        stack.append({"line": t.map[0] + 1, "start": int(t.attrGet("start") or 1), "items": 0, "paras": 0, "level": t.level})
    elif t.type == "list_item_open" and stack:
        stack[-1]["items"] += 1
    elif t.type == "paragraph_open" and stack:
        stack[-1]["paras"] += 1
    elif t.type == "ordered_list_close":
        lists.append(stack.pop())
print("== ordered lists ==")
for L in lists:
    print("  list at line", L["line"], "start", L["start"], "items", L["items"], "paragraphs", L["paras"])
# paragraphs outside lists (other than headings)
outside = []
depth = 0
for i, t in enumerate(tokens):
    if t.type in ("ordered_list_open", "bullet_list_open"):
        depth += 1
    elif t.type in ("ordered_list_close", "bullet_list_close"):
        depth -= 1
    elif t.type == "paragraph_open" and depth == 0:
        outside.append(t.map[0] + 1)
print("top-level paragraphs outside lists at lines:", outside)

# ---- 4. reference/link consistency
SURAH = {"البقرة": 2, "آل عمران": 3, "النساء": 4, "المائدة": 5, "الأنعام": 6, "الأعراف": 7, "التوبة": 9, "هود": 11,
         "الرعد": 13, "إبراهيم": 14, "النحل": 16, "الإسراء": 17, "مريم": 19, "الحج": 22, "المؤمنون": 23, "النور": 24,
         "الفرقان": 25, "الشعراء": 26, "الأحزاب": 33, "الزمر": 39, "غافر": 40, "الشورى": 42, "محمد": 47,
         "الحجرات": 49, "المجادلة": 58, "الحشر": 59, "الصف": 61, "المطففين": 83}
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
links = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", text)
print("links:", len(links))
problems = []
quran = hadith = other = 0
last_surah = None
for label, url in links:
    if url.startswith("#"):
        other += 1
        continue
    m = re.fullmatch(r"(.+?): ([٠-٩]+)(?:–([٠-٩]+))?", label)
    lone = re.fullmatch(r"[٠-٩]+", label)
    if "quran" in url:
        quran += 1
        if m:
            name, a1 = m[1], int(m[2].translate(AR))
            last_surah = name
        elif lone:
            name, a1 = last_surah, int(label.translate(AR))
        else:
            problems.append(("unparsed quran label", label, url)); continue
        s = SURAH.get(name)
        um = re.search(r"quran\.com/(\d+)/(\d+)|sura(\d+)-aya(\d+)", url)
        if um:
            us, ua = (int(um[1]), int(um[2])) if um[1] else (int(um[3]), int(um[4]))
            if (s, a1) != (us, ua):
                problems.append(("quran label/url mismatch", label, url, (s, a1), (us, ua)))
        elif "ash-shuraa/40" in url and (s, a1) == (42, 40):
            pass
        else:
            problems.append(("quran url form not checked", label, url))
    elif "sunnah.com" in url:
        hadith += 1
        hm = re.fullmatch(r"(البخاري|مسلم|مسلم، المقدمة): ([٠-٩]+)", label)
        um = re.search(r"sunnah\.com/(bukhari|muslim):(\d+)([a-z]?)", url)
        if not hm or not um:
            problems.append(("unparsed hadith", label, url)); continue
        coll = {"البخاري": "bukhari", "مسلم": "muslim", "مسلم، المقدمة": "muslim"}[hm[1]]
        if coll != um[1] or int(hm[2].translate(AR)) != int(um[2]):
            problems.append(("hadith label/url mismatch", label, url))
    else:
        other += 1
print("quran refs:", quran, "hadith refs:", hadith, "other links:", other)
for p in problems:
    print("  PROBLEM", p)
sfx = [u for _, u in links if re.search(r"sunnah\.com/\w+:\d+[a-z]$", u)]
print("sunnah.com URLs with letter suffix (sub-numbering not in the Arabic label):", len(sfx))

# ---- 5. TOC anchors resolve?
heads = [(t.map[0] + 1, tokens[i + 1].content) for i, t in enumerate(tokens) if t.type == "heading_open"]
def slug(s):
    s = s.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")
slugs = {slug(h) for _, h in heads}
anchors = [u[1:] for _, u in links if u.startswith("#")]
print("TOC anchors:", anchors, "all resolve:", all(a in slugs for a in anchors))

# ---- 6. item counts per section (what an AI would need to cite 'hadith 5 under الظلم')
print("== items per H3 section ==")
cur2 = None
for i, t in enumerate(tokens):
    if t.type == "heading_open" and t.tag == "h2":
        cur2 = tokens[i + 1].content
    if t.type == "heading_open" and t.tag == "h3":
        h3 = tokens[i + 1].content
        # next ordered list
        for L in lists:
            if L["line"] > t.map[0] + 1:
                print(f"  {cur2} / {h3}: list at line {L['line']} with {L['items']} items")
                break
