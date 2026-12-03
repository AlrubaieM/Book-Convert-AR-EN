# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 4: draft fixes for PDF books (nothing is applied until you copy entries into a correction file).

    uv run steps/4-draft-fixes.py                    # every PDF bundle in output/
    uv run steps/4-draft-fixes.py "output/My Book"   # one bundle
    uv run steps/4-draft-fixes.py --create           # also create missing correction files

Writes three drafts to each book's support folder (work/support/<title>/):
    corrections-draft.yaml   suspicious words (wrong ligatures, ⟦?⟧ inside a word)
    headings-draft.yaml      headings that look wrong (plan items, contents entries …)
    paragraphs-draft.yaml    paragraph breaks or joins where spacing and punctuation disagree
Check each entry against the page image, copy the right ones into config/corrections/<book>.yaml
(delete "review: true"), then run steps/6-apply-corrections.py.
"""

import argparse
from pathlib import Path

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bundles", nargs="*", type=Path, help="bundle folders (default: every bundle in --output)")
    c.common_arguments(parser, inputs=False)
    parser.add_argument("--create", action="store_true", help="create the correction file of books that have none")
    args = parser.parse_args(argv)
    folders = [p.resolve() for p in args.bundles] or c.bundles(args.output.resolve())
    missing = [f for f in folders if not (f / "structure.json").is_file()]
    if missing:
        parser.error("not a bundle (no structure.json): " + ", ".join(map(str, missing)))
    results = c.draft_fixes(folders, create=args.create)
    return 1 if any(r["errors"] for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
