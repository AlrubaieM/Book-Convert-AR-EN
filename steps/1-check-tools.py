# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 1: check that the Python packages and the programs the converter uses are found.

    uv run steps/1-check-tools.py                      # what is found, and what is missing
    uv run steps/1-check-tools.py --install-commands   # winget commands for the free programs (prints only)

Programs (requirements-apps.txt lists them all): Tesseract with the ara and script/Arabic models
(required), Pandoc (Word books; pypandoc-binary bundles one), ABBYY FineReader (optional, the OCR
engine for scanned pages when installed), Poppler (optional) and Foxit PDF Editor (reported only;
it has no command line). Ready means Tesseract with both Arabic models and Pandoc are found.
Exit code 0 when ready. Nothing is installed or changed.
"""

import argparse

import _common as c


def install_commands() -> None:
    """How to install each program of requirements-apps.txt (a winget line, or where to get it); nothing is run."""
    for line in (c.ROOT / "requirements-apps.txt").read_text(encoding="utf-8").splitlines():
        parts = [part.strip() for part in line.split("|", 4)]
        if line.startswith("#") or len(parts) < 5:
            continue
        name, note = parts[0], parts[4]
        if note.startswith("winget install"):
            print(f"  {name:22} {note.split('  (')[0]}")
        else:
            print(f"  {name:22} {note}")


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install-commands", action="store_true",
                        help="print how to install each program (winget for the free ones); runs nothing")
    args = parser.parse_args(argv)
    ready = c.check_tools()
    if args.install_commands:
        c.heading("how to install (run these yourself in PowerShell)")
        install_commands()
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
