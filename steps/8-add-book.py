# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 8: add ONE book to the vault, start to finish.

    uv run steps/8-add-book.py "C:/Books/كتاب.pdf" --title-en "My Book"
    uv run steps/8-add-book.py "input/كتاب.docx"                 # title from config/titles.yaml
    uv run steps/8-add-book.py "input/كتاب.pdf" --again          # convert it again even if up to date

Takes exactly one book file (PDF, DOCX, Markdown, an OCR scan in hOCR .html, or plain text .txt, which is renamed to .md) and runs, for that book only:
    1 check tools → 5 check its correction file → 2 convert → 3 validate → 4 draft fixes
    → 7 rebuild the vault files (catalog, chunks, database, indexes, book pages)
The other books are not converted again. A folder or an empty argument is refused: to convert
everything use steps/0-run-all.py. Exit code 1 if any part fails.
"""

import argparse
from pathlib import Path

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("book", type=Path, help="one book file: .pdf, .docx, .md or .txt")
    parser.add_argument("-o", "--output", type=Path, default=c.OUTPUT, help="vault folder (default: output/)")
    parser.add_argument("--title-en", help="English title (folder and file name); default: config/titles.yaml")
    parser.add_argument("--ocr", choices=("auto", "all", "sample", "none"), default="auto")
    parser.add_argument("--again", action="store_true", help="convert it again even if it is up to date")
    args = parser.parse_args(argv)
    raw = str(args.book).strip()
    if not raw or raw == "." or not args.book.is_file():
        print(f"refusing {raw!r}: give one existing book file (a folder or an empty argument is not taken)")
        return 1
    source = c.text_as_markdown(args.book.resolve())
    if source.suffix.lower() not in c.KINDS:
        print(f"refusing {source.name}: only {', '.join(c.KINDS + c.TEXT_KINDS)} files are books")
        return 1
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if not c.check_tools():
        print("\nStopped: install the missing tools (see HOW-TO-USE.md), then run this again.")
        return 1
    if any(r["ok"] is False for r in c.check_corrections([source], quiet_skips=True)):
        print("\nStopped: fix the correction file problems above, then run this again.")
        return 1
    converted = c.convert_books([source], output, everything=args.again, title_en=args.title_en, ocr=args.ocr)
    result = converted[0] if converted else {"ok": False, "error": "not converted", "folder": None}
    if not result["ok"]:
        print(f"\nFAILED: {source.name}: {result.get('error')}")
        return 1
    folder = result["folder"]
    validated = c.validate_books(output, only=[folder])
    drafts = c.draft_fixes([output / folder])
    vault = c.build_vault(output)
    ok = all(v["ok"] for v in validated) and not any(d["errors"] for d in drafts) and vault["ok"]
    c.heading("result")
    print(f"  {source.name} → {c.project_label(output / folder)} ({result['action']})")
    print(f"  {'OK: the book is in the vault' if ok else 'PROBLEMS: see above'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
