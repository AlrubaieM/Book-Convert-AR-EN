# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 1: check that the Python packages, Tesseract (ara + script/Arabic) and Pandoc are found.

    uv run steps/1-check-tools.py

Ready means Tesseract with both Arabic models and Pandoc are found (Poppler is optional; it is
only used by the older v17 route). Exit code 0 when ready. Nothing is installed or changed.
"""

import argparse

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
    return 0 if c.check_tools() else 1


if __name__ == "__main__":
    raise SystemExit(main())
