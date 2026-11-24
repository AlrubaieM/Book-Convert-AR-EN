# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 5: check every correction file in config/corrections/ before it is applied.

    uv run steps/5-check-corrections.py              # source PDFs looked up in input/
    uv run steps/5-check-corrections.py "C:/Books"   # or in other folders

Each file must be bound to its PDF (source_sha256) and every entry well formed, with no
"review: true" left. Exit code 1 if any file has a problem.
"""

import argparse
from pathlib import Path

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="*", type=Path, help="folders holding the PDFs (default: input/)")
    args = parser.parse_args(argv)
    inputs = [p.resolve() for p in args.inputs or [c.INPUT]]
    results = c.check_corrections(inputs)
    return 1 if any(r["ok"] is False for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
