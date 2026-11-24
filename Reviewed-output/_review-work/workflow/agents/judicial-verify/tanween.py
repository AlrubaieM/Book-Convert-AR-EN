"""Count tanween anomalies in the Markdown."""
import re
from collections import Counter
from pathlib import Path

OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\judicial-verify")
pages = {}
for f in sorted(OUT.glob("md_p[0-9][0-9][0-9].txt")):
    pages[int(f.stem[4:7])] = f.read_text(encoding="utf-8")

FA = "\u064B"
AR = "\u0600-\u06FF"
word_re = re.compile(r"[\u0600-\u06FF\u064B-\u0652]+")

words = Counter()
where = {}
for n, t in pages.items():
    for w in word_re.findall(t):
        words[w] += 1
        where.setdefault(w, set()).add(n)

# words containing lam + fathatan + alef
lfa = {w: c for w, c in words.items() if ("\u0644" + FA + "\u0627") in w}
standalone = {w: c for w, c in lfa.items() if w in ("\u0644" + FA + "\u0627", "\u0648\u0644" + FA + "\u0627", "\u0641\u0644" + FA + "\u0627")}
print("standalone la-fathatan words:", standalone, "total", sum(standalone.values()))
al = {w: c for w, c in lfa.items() if w.startswith("\u0627\u0644" + FA + "\u0627") or w.startswith("\u0648\u0627\u0644" + FA + "\u0627") or w.startswith("\u0628\u0627\u0644" + FA + "\u0627") or w.startswith("\u0644\u0644" + FA + "\u0627") or w.startswith("\u0641\u0627\u0644" + FA + "\u0627") or w.startswith("\u0643\u0627\u0644" + FA + "\u0627")}
print("article+alef words (ال/وال/بال/فال/كال + لًا):", sum(al.values()))
for w, c in sorted(al.items(), key=lambda x: -x[1]):
    print("   ", w, c)
print("all words with lam+fathatan+alef:")
for w, c in sorted(lfa.items(), key=lambda x: -x[1]):
    print("   ", repr(w), c, sorted(where[w])[:12])
print("total occurrences lam+fathatan+alef:", sum(lfa.values()))

# doubled fathatan
dbl = {w: c for w, c in words.items() if FA + FA in w}
print("doubled fathatan words:", sum(dbl.values()))
for w, c in sorted(dbl.items(), key=lambda x: -x[1]):
    print("   ", w, c, sorted(where[w]))
# fathatan before and after alef: لًاً
ba = {w: c for w, c in words.items() if (FA + "\u0627" + FA) in w}
print("fathatan before+after alef words:", sum(ba.values()))
for w, c in ba.items():
    print("   ", w, c, sorted(where[w]))
# specific
for target in ["إلًا", "الحالًات", "هؤلًاء", "حالًات", "إلًا"]:
    print(target, words.get(target, 0))
