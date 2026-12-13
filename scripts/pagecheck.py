# /// script
# requires-python = ">=3.12"
# dependencies = ["pymupdf==1.28.2"]
# ///
"""Check a converted book's uncertain pages against the page images, one page at a time.

    uv run --script scripts/pagecheck.py list  "output/<Title>"              # pages to check
    uv run --script scripts/pagecheck.py show  "output/<Title>" 37 [--dpi 170] [--out DIR]

list  the pages whose text is uncertain: status review or ocr (OCR disagrees, unreadable ink, text read
      only by OCR) and pages holding ⟦OCR⟧, ⟦?⟧ or ⟦TRANSCRIBED⟧ spans, with the counts.
show  prints that page's text from the book's Markdown (with its markers) and writes the page image
      (PNG, default 170 dpi) next to it, so the two can be compared word by word.

What a checker writes back goes into the book's correction file (config/corrections/<book>.yaml):
  corrections:    {page, find, replace, basis}   the printed words where the text is wrong
  checked_pages:  {page, basis}                  the page's text now matches the image word for word
Then `uv run steps/6-apply-corrections.py`. A checked page counts as verified: its OCR spans are taken as
confirmed and lose their ⟦OCR⟧ marks, and its review status is cleared.
"""

import argparse
import glob
import json
import re
import unicodedata as ud
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
MARKS = ("⟦OCR⟧", "⟦?⟧", "⟦TRANSCRIBED⟧")


def load(folder: Path):
    data = json.loads((folder / "structure.json").read_text(encoding="utf-8"))
    md = (folder / data["markdown"]["file"]).read_text(encoding="utf-8").split("\n")
    return data, md


def page_text(data, md, page: int) -> str:
    """The page's Markdown lines (its range in structure.json plus the footnotes that carry its number)."""
    entry = next(p for p in data["pages"] if p["pdf_page"] == page)
    a, b = entry["markdown_lines"]
    body = md[a - 1:b]
    notes = [l for l in md if l.startswith(f"[^{page}-")]
    return "\n".join(l for l in body if l.strip()) + ("\n\n" + "\n".join(notes) if notes else "")


def source_pdf(data) -> Path:
    name = ud.normalize("NFC", data["document"]["source"]["file_name"])
    for path in glob.glob(str(ROOT / "input" / "*")):
        if ud.normalize("NFC", Path(path).name) == name:
            return Path(path)
    raise SystemExit(f"source not found in input/: {name}")


def cmd_list(args):
    folder = Path(args.book)
    data, md = load(folder)
    rows = []
    for p in data["pages"]:
        text = page_text(data, md, p["pdf_page"])
        counts = {m: text.count(m) for m in MARKS}
        if p["status"] in ("review", "ocr") or any(counts.values()):
            rows.append((p["pdf_page"], p["status"], counts))
    for page, status, counts in rows:
        print(f"page {page:4}  {status:11}  OCR {counts['⟦OCR⟧']:3}  ? {counts['⟦?⟧']:2}  transcribed {counts['⟦TRANSCRIBED⟧']:2}")
    print(f"{len(rows)} page(s) to check")


def cmd_show(args):
    folder = Path(args.book)
    data, md = load(folder)
    print(page_text(data, md, args.page))
    out = Path(args.out) if args.out else folder.parent.parent / "work" / "pagecheck"
    out.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(source_pdf(data))
    image = out / f"{re.sub(r'[^A-Za-z0-9]+', '-', folder.name)[:40]}-p{args.page}.png"
    doc[args.page - 1].get_pixmap(dpi=args.dpi).save(image)
    print(f"\n[image] {image}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list")
    p.add_argument("book")
    p.set_defaults(run=cmd_list)
    p = sub.add_parser("show")
    p.add_argument("book")
    p.add_argument("page", type=int)
    p.add_argument("--dpi", type=int, default=170)
    p.add_argument("--out")
    p.set_defaults(run=cmd_show)
    args = parser.parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
