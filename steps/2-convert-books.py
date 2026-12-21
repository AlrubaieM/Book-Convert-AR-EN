# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 2: convert books (PDF, DOCX, Markdown, an OCR scan in hOCR .html; plain text .txt is renamed to .md) into bundles: <title>.md + structure.json
(support files: work/support/<title>/).

    uv run steps/2-convert-books.py                         # every book in input/ → output/
    uv run steps/2-convert-books.py "C:/Books/كتاب.pdf" --title-en "My Book"
    uv run steps/2-convert-books.py --all                   # convert again even if up to date

A book is converted when it is new, when the converter changed, or when its correction file in
config/corrections/ is newer than its bundle; otherwise it is skipped as up to date. English
titles come from --title-en (one file) or config/titles.yaml. Ends by rebuilding catalog.json.
"""

import argparse

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.common_arguments(parser)
    parser.add_argument("--all", action="store_true", help="convert every book, even those up to date")
    parser.add_argument("--title-en", help="English title (folder and file name) for a single input file")
    parser.add_argument("--ocr", choices=("auto", "all", "sample", "none"), default="auto")
    args = parser.parse_args(argv)
    inputs, output = c.resolve(args)
    results = c.convert_books(inputs, output, everything=args.all, title_en=args.title_en, ocr=args.ocr)
    done = sum(r["action"] == "converted" for r in results)
    failed = [r for r in results if not r["ok"]]
    print(f"\n{done} converted, {len(results) - done - len(failed)} up to date, {len(failed)} failed → {output}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
