"""List the parts of the Word source and hash-check the bundle files (read-only)."""
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
OUT = Path(r"C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad\agents\text-routes")

sys.stdout.reconfigure(encoding="utf-8")

bundle = ROOT / "output" / "Islamic Legal Maxims"
src = bundle / "_support" / "source.docx"
inputs = sorted((ROOT / "input").glob("*.docx"))
print("input docx:", [p.name for p in inputs])
for p in inputs:
    print("  input sha256", hashlib.sha256(p.read_bytes()).hexdigest(), "identical to _support/source.docx:", p.read_bytes() == src.read_bytes())
print("source.docx sha256", hashlib.sha256(src.read_bytes()).hexdigest())
md = bundle / "Islamic Legal Maxims.md"
print("md sha256", hashlib.sha256(md.read_bytes()).hexdigest())

with zipfile.ZipFile(src) as z:
    for info in z.infolist():
        print(f"{info.filename:45s} {info.file_size:8d}")
    # dump every xml part to scratch for inspection
    dump = OUT / "docx_xml"
    dump.mkdir(exist_ok=True)
    for info in z.infolist():
        if info.filename.endswith((".xml", ".rels")):
            target = dump / info.filename.replace("/", "__")
            target.write_bytes(z.read(info.filename))

# Verses bundle byte identity
vb = ROOT / "output" / "Verses on Injustice"
vmd = (vb / "Verses on Injustice.md").read_bytes()
vsrc = (vb / "_support" / "source.md").read_bytes()
vin = [p for p in (ROOT / "input").glob("*.md")]
print("verses input md:", [p.name for p in vin])
for p in vin:
    print("  input==source.md:", p.read_bytes() == vsrc, "input==book.md:", p.read_bytes() == vmd)
print("book.md == source.md:", vmd == vsrc, len(vmd), len(vsrc))
print("verses md sha256", hashlib.sha256(vmd).hexdigest())
print("verses src sha256", hashlib.sha256(vsrc).hexdigest())
