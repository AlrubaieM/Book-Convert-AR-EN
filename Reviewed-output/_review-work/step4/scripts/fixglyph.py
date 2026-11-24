from pathlib import Path
import re

p = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\scripts\glyphvote.py")
lines = p.read_text(encoding="utf-8").split("\n")
for i, line in enumerate(lines):
    if line.startswith("HARAKAT = "):
        lines[i] = 'HARAKAT = re.compile("[\\u064b-\\u0652\\u0656-\\u065f\\u0670\\u06d6-\\u06ed\\u08d3-\\u08ff]")'
    if line.startswith("DIGITS = "):
        lines[i] = 'DIGITS = str.maketrans("\\u0660\\u0661\\u0662\\u0663\\u0664\\u0665\\u0666\\u0667\\u0668\\u0669\\u06f0\\u06f1\\u06f2\\u06f3\\u06f4\\u06f5\\u06f6\\u06f7\\u06f8\\u06f9", "01234567890123456789")'
    if "re.sub(r\"[ \t]+\"" in line:
        lines[i] = line.replace("r\"[ \t]+\"", "r\"[ \\t]+\"")
p.write_text("\n".join(lines), encoding="utf-8", newline="\n")
print([l for l in lines if l.startswith(("HARAKAT", "DIGITS")) or "[ \\t]" in l])
