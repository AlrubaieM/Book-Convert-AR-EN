# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 11: set up meaning (semantic) search: embed every chunk of the vault with a free local model.

    uv run steps/11-build-embeddings.py                    # output/ with the default model
    uv run steps/11-build-embeddings.py --model "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    uv run steps/11-build-embeddings.py --all              # embed every chunk again

Runs the vault's own `vault_embed.py build` (uv fetches its packages; the first run downloads the
model, about 2 GB for the default, into ~/.cache/law-vault-models). It writes vault/vectors.db and
embeds only chunks that are new or changed, so later runs are quick; once vectors.db exists, step 7
(and steps 0, 6 and 8) keep it current by themselves. Nothing leaves the computer.
Then: `uv run output/vault_embed.py search "…"`, the MCP tool vault_semantic_search, and step 9
reports how well meaning search answers the test questions.
"""

import argparse
from pathlib import Path

import _common as c


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", type=Path, default=c.OUTPUT, help="vault folder (default: output/)")
    parser.add_argument("--model", help="a fastembed model name (default: the vault's, else multilingual-e5-large)")
    parser.add_argument("--all", action="store_true", help="embed every chunk again")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not (output / "vault_embed.py").is_file() or not (output / "chunks.jsonl").is_file():
        print(f"no vault in {output}: run steps/7-build-vault.py first")
        return 1
    c.heading("11 build embeddings (meaning search)")
    extra = (["--model", args.model] if args.model else []) + (["--all"] if args.all else [])
    result = c.run_script(output / "vault_embed.py", "--vault", output, "build", *extra)
    if result.returncode:
        return 1
    check = c.run_script(output / "vault.py", "--vault", output, "check")
    return check.returncode


if __name__ == "__main__":
    raise SystemExit(main())
