# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 3: validate every bundle and show what is left to look at.

    uv run steps/3-validate-books.py                 # bundles in output/
    uv run steps/3-validate-books.py -o Reviewed-output/route-c

Checks structure.json against the schema, the SHA-256 hashes and the Markdown line ranges, then
lists for each book: page status, OCR agreement, ⟦OCR⟧ / ⟦?⟧ / ⟦TRANSCRIBED⟧ markers left in the
text, and the PDF pages to look at. Exit code 1 if any bundle is invalid.
"""

import argparse

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.common_arguments(parser, inputs=False)
    args = parser.parse_args(argv)
    results = c.validate_books(args.output.resolve())
    bad = [r for r in results if not r["ok"]]
    skipped = sum(bool(r.get("skipped")) for r in results)
    print(f"\n{len(results) - len(bad)} valid, {len(bad) - skipped} invalid, {skipped} skipped (old or unreadable)")
    return 1 if bad or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
