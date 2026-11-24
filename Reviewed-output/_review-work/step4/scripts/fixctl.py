from pathlib import Path
import sys

for name in sys.argv[1:]:
    p = Path(name)
    s = p.read_text(encoding="utf-8")
    fixed = s.replace("\x01", "\\1")
    if fixed != s:
        p.write_text(fixed, encoding="utf-8", newline="\n")
        print("fixed", name)
    bad = [c for c in fixed if ord(c) < 32 and c not in "\n\t"]
    print(name, "control chars left:", len(bad))
