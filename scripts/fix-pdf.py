# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pymupdf==1.28.2", "pdfplumber==0.11.10", "fonttools==4.67.0", "python-bidi==0.6.11",
#   "pillow>=11", "pyyaml==6.0.3", "regex==2026.9.29", "markdown-it-py==4.2.0",
#   "mdit-py-plugins>=0.4", "jsonschema>=4.20", "pypandoc-binary==1.17",
# ]
# ///
"""One command for a hard Arabic PDF: convert it, find what is left to fix, and rebuild with the fixes.

    uv run scripts/fix-pdf.py "C:/Books/كتاب.pdf" --title-en "My Book"

Run 1 converts the book (route C), creates its correction file in config/corrections/ (bound to
the PDF's SHA-256), and writes three drafts beside the bundle:

    work/support/My Book/corrections-draft.yaml   suspicious words (wrong ligatures, ⟦?⟧ in words)
    work/support/My Book/headings-draft.yaml      headings that look wrong (plan items, contents …)
    work/support/My Book/paragraphs-draft.yaml    paragraph breaks or joins that look wrong

It also lists the pages to look at (status review / ocr / transcribed). Check each drafted entry
against the page image (work/support/My Book/pages/), copy the ones that are right into the
correction file (corrections:, headings:, paragraphs:, supplied: for drawn-only text such as a calligraphic
title page), then run the same command again: run 2 converts with the corrections, checks the
file, and drafts again, so you see what is still left. Nothing in a draft is applied until you copy it.

Options: --output DIR (default output/), --ocr auto|all|none, --title-ar, --author.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle import support_dir  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--title-en", required=True, help="English title (folder and file name)")
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "output")
    parser.add_argument("--ocr", choices=("auto", "all", "sample", "none"), default="auto")
    parser.add_argument("--title-ar")
    parser.add_argument("--author", action="append", default=[])
    args = parser.parse_args(argv)

    import yaml

    import book
    import correct

    source = args.pdf.resolve()
    if source.suffix.lower() != ".pdf":
        parser.error("fix-pdf.py is for PDF books; use book.py convert for DOCX and Markdown")
    print(f"1/4 converting {source.name} …")
    bundle = book.convert(source, args.output.resolve(), title_en=args.title_en, title_ar=args.title_ar,
                          authors=args.author, ocr=args.ocr, page_images="review", force=True)
    print("2/4 correction file …")
    corrections_file = correct.init(bundle, ROOT / "config" / "corrections")
    problems = correct.check(corrections_file, source)
    print(f"    {corrections_file}" + ("" if not problems else "\n    " + "\n    ".join(problems)))
    print("3/4 drafting fixes …")
    drafts = {}
    for name, function, key in (("corrections-draft.yaml", correct.suggest, "corrections"),
                                ("headings-draft.yaml", correct.headings, "headings"),
                                ("paragraphs-draft.yaml", correct.paragraphs, "paragraphs")):
        draft = function(bundle)
        path = support_dir(bundle) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(draft, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8",
                        newline="\n")
        drafts[key] = (len(draft[key]), path)
    print("4/4 summary")
    data = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
    summary = data["quality"]["summary"]
    repairs = data["repairs"]
    to_check = [p for p in data["pages"] if p["status"] in ("review", "ocr", "transcribed")]
    print(f"    pages {summary['pages']}, status {summary['status']}, OCR letter agreement {summary['ocr_word_agreement']}")
    print(f"    sections {summary['sections']}, footnotes {summary['footnotes']}")
    print(f"    applied: {len(repairs.get('corrections', []))} corrections, "
          f"{len(repairs.get('heading_overrides', []))} heading overrides, "
          f"{len(repairs.get('paragraph_overrides', []))} paragraph overrides, "
          f"{len(repairs.get('transcriptions', []))} transcriptions")
    print(f"    draft text corrections: {drafts['corrections'][0]} → {drafts['corrections'][1]}")
    print(f"    draft heading fixes:    {drafts['headings'][0]} → {drafts['headings'][1]}")
    print(f"    draft paragraph fixes:  {drafts['paragraphs'][0]} → {drafts['paragraphs'][1]}")
    if to_check:
        print("    pages to look at: " + ", ".join(f"{p['pdf_page']} ({p['status']})" for p in to_check))
    if not any(count for count, _ in drafts.values()) and not to_check:
        print("    nothing left to review")
    else:
        print(f"    next: check the drafts against the page images, copy the right entries into {corrections_file.name}, "
              "and run this command again")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
