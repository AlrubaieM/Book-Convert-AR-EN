"""Count spurious-tanween lam-alef patterns precisely."""
import html
import re
from collections import Counter
from pathlib import Path

B = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output\Judicial Protection for Injured Parties in Saudi Administrative Justice")
md = next(B.glob("*.md")).read_bytes().decode("utf-8")
plain = html.unescape(re.sub(r"<[^>]+>", "", md))
words = re.findall(r"[\u0600-\u06FF\u064B-\u0652]+", plain)
standalone = [w for w in words if re.fullmatch(r"[وفب]?ل\u064bا", w)]
article = [w for w in words if re.match(r"^[وفبل]?ال\u064bا", w)]
inner = [w for w in words if "ل\u064bا" in w and w not in standalone and w not in article]
print("standalone la+tanween:", len(standalone), Counter(standalone).most_common(5))
print("article al+tanween+alef:", len(article), Counter(article).most_common(8))
print("other words containing lam+fathatan+alef (mostly legitimate):", len(inner), Counter(inner).most_common(12))
print("doubled fathatan words:", Counter(w for w in words if "\u064b\u064b" in w).most_common(10))
print("alef+fathatan after lam+fathatan (awwalan double):", Counter(w for w in words if re.search(r"ل\u064bا\u064b", w)).most_common(5))
