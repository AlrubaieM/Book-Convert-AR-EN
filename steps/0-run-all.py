# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Run the whole workflow in order: 1 check tools → 2 convert → 3 validate → 4 draft fixes,
then build the vault files (step 7) and write work/support/RUN-REPORT.md (what was done, each book's state, what to do next).

    uv run steps/0-run-all.py                                   # input/ → output/
    uv run steps/0-run-all.py -o Reviewed-output/route-c        # another output folder
    uv run steps/0-run-all.py --all                             # convert every book again

Stops after step 1 if a required tool is missing. A book that fails to convert does not stop the
others. After you edit a correction file, run steps/6-apply-corrections.py (or this again).
"""

import argparse

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.common_arguments(parser)
    parser.add_argument("--all", action="store_true", help="convert every book, even those up to date")
    parser.add_argument("--ocr", choices=("auto", "all", "sample", "none"), default="auto")
    args = parser.parse_args(argv)
    inputs, output = c.resolve(args)
    tools_ok = c.check_tools()
    if not tools_ok:
        print("\nStopped: install the missing tools (see HOW-TO-USE.md), then run this again.")
        return 1
    converted = c.convert_books(inputs, output, everything=args.all, ocr=args.ocr)
    validated = c.validate_books(output)
    drafts = c.draft_fixes(c.bundles(output))
    vault = c.build_vault(output)
    report = c.write_report(output, converted, validated, drafts, tools_ok, vault=vault)
    c.heading("report")
    print(f"  {report}")
    failed = ([r for r in converted if not r["ok"]] + [r for r in validated if not r["ok"]]
              + [d for d in drafts if d["errors"]] + ([] if vault["ok"] else [vault]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
