# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 6: apply edited correction files: check them, convert the affected books again, validate.

    uv run steps/6-apply-corrections.py
    uv run steps/6-apply-corrections.py -o Reviewed-output/route-c
    uv run steps/6-apply-corrections.py "C:/Books"        # PDFs kept outside input/

Runs step 1 and step 5 (stops if a tool is missing or a correction file has a problem), then step 2 (only books whose correction
file or converter changed are converted again), step 3, step 4 and step 7 (the vault files), and rewrites
work/support/RUN-REPORT.md.
The applied entries and how often each matched are listed in structure.json → repairs.
"""

import argparse

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.common_arguments(parser)
    args = parser.parse_args(argv)
    inputs, output = c.resolve(args)
    if not c.check_tools():
        print("\nStopped: install the missing tools (see HOW-TO-USE.md), then run this step again.")
        return 1
    if any(r["ok"] is False for r in c.check_corrections(inputs)):
        print("\nFix the correction file problems above, then run this step again.")
        return 1
    converted = c.convert_books(inputs, output)
    validated = c.validate_books(output)
    drafts = c.draft_fixes(c.bundles(output))
    vault = c.build_vault(output)
    report = c.write_report(output, converted, validated, drafts, True, by="steps/6-apply-corrections.py", vault=vault)
    c.heading("report")
    print(f"  {report}")
    failed = ([r for r in converted if not r["ok"]] + [r for r in validated if not r["ok"]]
              + [d for d in drafts if d["errors"]] + ([] if vault["ok"] else [vault]))
    print(f"\n{sum(r['action'] == 'converted' for r in converted)} converted again; "
          f"{len(validated) - sum(not r['ok'] for r in validated)} of {len(validated)} bundles valid")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
