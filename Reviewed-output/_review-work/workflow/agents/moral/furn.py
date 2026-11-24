import html
import re
from pathlib import Path

root = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output")
bundle = next(p for p in root.iterdir() if p.name.startswith("Compensation for Moral"))
md = next(bundle.glob("*.md"))
lines = md.read_bytes().decode("utf-8").split("\r\n")
plain = [html.unescape(re.sub(r"<[^>]+>", "", l)).strip() for l in lines]
hdr1 = sum(1 for t in plain if t == "المحامية / ربى بنت احمد الرسي")
hdr2 = sum(1 for t in plain if t == "ترخيص رقم/ 441470")
ftr = sum(1 for t in plain if "Alrubaahmad@gmail.com" in t and ("واتساب" in t))
print("header1", hdr1, "header2", hdr2, "footer", ftr)
fn_lines = [t for t in plain if re.match(r"^\(\s?\d{1,2}\)", t)]
print("footnote-text lines starting with (n):", len(fn_lines))
nums = sorted({int(re.match(r"^\(\s?(\d{1,2})\)", t).group(1)) for t in fn_lines})
print(nums)
strong_lines = sum(1 for l in lines if "<strong>" in l)
print("strong lines", strong_lines)
