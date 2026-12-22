# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 7: make the output folder a clean vault that any AI can search, read and cite.

    uv run steps/7-build-vault.py                  # output/
    uv run steps/7-build-vault.py -o "<vault folder>"    # another output folder

The vault holds only:
    <Title>/<Title>.md, <Title>/structure.json   each book: the text and its index
    catalog.json                                  the list of books
    chunks.jsonl                                  passages with citations, for embedding tools
    vault.db                                      SQLite: books, sections, pages, passages, article
                                                  references, full-text indexes (only changed books are written)
    vault.py                                      search / read / cite / articles tool (uv run vault.py --help)
    vault_mcp.py                                  the same as an MCP server (uv run vault_mcp.py)
    llms.txt, INDEX.md, <Title>/README.md,        for an AI with file access only (e.g. Filesystem MCP)
    <Title>/parts/part-NNN.md
    AGENTS.md (+ CLAUDE.md pointing to it)        the agent guide: rules, ways in, SQL recipes
    index.json                                    books, sections, parts and the article index in one file
    AI-INSTRUCTIONS.md                            the rules an AI follows to search, read and cite
    CASE-ANALYSIS.md                              the method for analysing a legal case with the books
    VAULT-GUIDE.pdf                               the same, for a person

Everything else (page images, draft fixes, review data, step state, RUN-REPORT.md) lives in
work/support/ (or, for another output folder X, in X-support/). Bundles written by older runs
are moved out here. Steps 0 and 6 run this step at the end. Exit code 1 if the vault is not clean.
"""

import argparse

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.common_arguments(parser, inputs=False)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not output.is_dir():
        print(f"no output folder {output}")
        return 1
    result = c.build_vault(output)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
