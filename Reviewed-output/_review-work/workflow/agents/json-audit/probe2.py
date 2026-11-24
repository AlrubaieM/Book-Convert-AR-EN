import sys, json, re, html, collections
from pathlib import Path
import pymupdf
sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
TAG = re.compile(r"<[^>]+>")
DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
def plain(l): return html.unescape(TAG.sub("", l)).strip()
def load(name):
    b = OUT / name
    s = json.loads((b / "structure.json").read_text(encoding="utf-8"))
    lines = (b / s["markdown"]["file"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")
    return b, s, lines
def page_lines(s, lines, n):
    a, e = s["pages"][n - 1]["markdown_lines"]
    return lines[a - 1:e]
# 1. draft vs reviewed for pages 4, 16, 24
_, sa, la = load("Judicial Protection for Injured Parties in Saudi Administrative Justice")
_, sb, lb = load("Judicial Protection for Injured Parties in Saudi Administrative Justice-reviewed")
for n in (4, 16, 24):
    print(f"p{n} draft:", [x for x in page_lines(sa, la, n) if x.strip()][:6])
    print(f"p{n} final:", [x for x in page_lines(sb, lb, n) if x.strip()][:6])
# 2. printed page numbers in a wider band (top/bottom 12%) for judicial and types
for name in ("Judicial Protection for Injured Parties in Saudi Administrative Justice",
             "Types of Administrative Decisions and Criteria for Distinguishing Them",
             "Compensation for Moral Damage under the Civil Transactions Law"):
    b, s, lines = load(name)
    d = pymupdf.open(b / "_support" / "source.pdf")
    eq, off = 0, collections.Counter()
    nonum = []
    for i in range(d.page_count):
        p = d[i]; h = p.rect.height
        vals = []
        for x0, y0, x1, y1, w, *_ in p.get_text("words"):
            t = w.translate(DIG).strip("()-–.")
            if t.isdigit() and len(t) <= 4 and (y1 <= h * 0.12 or y0 >= h * 0.88):
                vals.append(int(t))
        offs = {v - (i + 1) for v in vals}
        for o in offs: off[o] += 1
        if not vals: nonum.append(i + 1)
    print("==", name[:40], "pages:", d.page_count, "offset histogram (printed - pdf):", off.most_common(4), "pages with no number in bands:", nonum[:30])
# 3. Judicial page 11 Markdown first lines (running header?) and repetition of furniture
b, s, lines = load("Judicial Protection for Injured Parties in Saudi Administrative Justice")
print("p11 md:", [plain(x)[:60] for x in page_lines(s, lines, 11) if plain(x)][:4], "...", [plain(x)[:60] for x in page_lines(s, lines, 11) if plain(x)][-3:])
print("p12 md:", [plain(x)[:60] for x in page_lines(s, lines, 12) if plain(x)][:3], "...", [plain(x)[:60] for x in page_lines(s, lines, 12) if plain(x)][-3:])
for name, needle in (("Judicial Protection for Injured Parties in Saudi Administrative Justice", "فهرس الموضوعات"),
                     ("Types of Administrative Decisions and Criteria for Distinguishing Them", "مجلة ديوان المظالم"),
                     ("Invalid Administrative Decisions before the Saudi Board of Grievances", "مجلة قضاء"),
                     ("Compensation for Moral Damage under the Civil Transactions Law", "441470")):
    b, s, lines = load(name)
    pages_with = sum(1 for p in s["pages"] if any(needle in plain(x) for x in lines[p["markdown_lines"][0]-1:p["markdown_lines"][1]]))
    print(f"running furniture {needle!r} appears on {pages_with}/{len(s['pages'])} pages of {name[:30]}")
# 4. Types page 1 and Invalid page 1 md: does printed number / journal line appear?
for name in ("Types of Administrative Decisions and Criteria for Distinguishing Them", "Invalid Administrative Decisions before the Saudi Board of Grievances"):
    b, s, lines = load(name)
    pl = [plain(x)[:70] for x in page_lines(s, lines, 2) if plain(x)]
    print(name[:30], "p2 first:", pl[:3], "last:", pl[-3:])
