# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 9: check that the vault finds the right passages: test questions with known answers.

    uv run steps/9-check-search.py                       # config/search-eval.json against output/
    uv run steps/9-check-search.py -o "D:/Vault" --k 3   # another vault, stricter
    uv run steps/9-check-search.py --mcp                 # also start vault_mcp.py and call its tools

Each case in config/search-eval.json names a tool (search, articles or topics), its input, and the
book and words the right passage holds. A case passes when such a passage is among the first k
results. Prints hit@1, hit@k and MRR (mean reciprocal rank), and each failed case. Run it after
adding a book (add a case for that book) or changing the search. Exit code 1 if a case fails or the
vault check fails.
"""

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import _common as c

EVAL = c.ROOT / "config" / "search-eval.json"


def load_vault_module(output: Path):
    sys.dont_write_bytecode = True  # never leave __pycache__ in the vault
    spec = importlib.util.spec_from_file_location("vault", output / "vault.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def passage_text(v, vault, citation: dict) -> str:
    book = vault.find(citation["book"])
    a, z = citation["markdown_lines"]
    return v.normalize("\n".join(book.lines[a - 1:z]))


def run_case(v, vault, case: dict, k: int) -> int | None:
    """The rank (1-based) of the first result that is in the expected book and holds the words, or None."""
    tool = case["tool"]
    if tool == "search":
        finder = v.db_search if v.db_fresh(vault) else v.search
        results = [h["citation"] for h in finder(vault, case["query"], vault.books, limit=k)]
    elif tool == "articles":
        found = v.articles(vault, article=case["article"], law=case.get("law"), limit=200)["passages"]
        results = [h["citation"] for h in found][:k]
    elif tool == "topics":
        rows = v.topics(vault, case["query"], limit=k)
        results = [vault.find(r["book"]).citation(*_section_lines(vault, r)) for r in rows]
    else:
        raise SystemExit(f"unknown tool {tool!r} in {EVAL.name}")
    want = v.normalize(case["expect"])
    for rank, cite in enumerate(results, 1):
        if cite["book"] == case["book"] and want in passage_text(v, vault, cite):
            return rank
    return None


def _section_lines(vault, row: dict) -> tuple[int, int]:
    section = vault.find(row["book"]).sections[row["section_id"]]
    return tuple(section["markdown_lines"])


def check_mcp(output: Path) -> bool:
    """Start vault_mcp.py over stdio and call a few tools (needs the `mcp` package: uv fetches it)."""
    probe = c.ROOT / "steps" / "_mcp_probe.py"
    result = subprocess.run([c.uv(), "run", "--script", str(probe), str(output / "vault_mcp.py")],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=c.ROOT)
    print(result.stdout.rstrip())
    if result.returncode:
        print("  MCP FAILED: " + (result.stderr.strip().splitlines() or ["?"])[-1])
    return result.returncode == 0


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", type=Path, default=c.OUTPUT, help="vault folder (default: output/)")
    parser.add_argument("--cases", type=Path, default=EVAL, help="test questions (default: config/search-eval.json)")
    parser.add_argument("--k", type=int, help="results to look at (default: the file's k)")
    parser.add_argument("--mcp", action="store_true", help="also start vault_mcp.py and call its tools")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not (output / "vault.py").is_file():
        print(f"no vault in {output}: run steps/7-build-vault.py first")
        return 1
    data = json.loads(args.cases.read_text(encoding="utf-8"))
    k = args.k or data.get("k", 5)
    v = load_vault_module(output)
    vault = v.Vault(output)
    c.heading(f"9 check search ({len(data['cases'])} questions, top {k})")
    problems = v.check(vault)
    for p in problems:
        print(f"  VAULT PROBLEM {p}")
    names = {b.folder for b in vault.books}
    ranks, failed = [], []
    for case in data["cases"]:
        if case["book"] not in names:
            print(f"  SKIP  {case['question']} (book not in the vault: {case['book']})")
            continue
        try:
            rank = run_case(v, vault, case, k)
        except v.VaultError as exc:
            rank = None
            case = {**case, "error": str(exc)}
        ranks.append(rank)
        mark = f"#{rank}" if rank else "MISS"
        print(f"  {mark:<5} {case['question']}")
        if not rank:
            failed.append(case)
    covered = {case["book"] for case in data["cases"]}
    for name in sorted(names - covered):
        print(f"  NOTE  no test question for «{name}»: add one to {args.cases.name}")
    n = len(ranks) or 1
    hit1 = sum(r == 1 for r in ranks) / n
    hitk = sum(r is not None for r in ranks) / n
    mrr = sum(1 / r for r in ranks if r) / n
    print(f"\n  hit@1 {hit1:.2f}   hit@{k} {hitk:.2f}   MRR {mrr:.2f}   ({len(ranks)} questions)")
    for case in failed:
        what = case.get("query") or f"article {case.get('article')} {case.get('law') or ''}"
        print(f"  FAILED {case['tool']} «{what}»: expected «{case['expect']}» in {case['book']}"
              + (f" ({case['error']})" if case.get("error") else ""))
    ok = not failed and not problems
    if (output / "vectors.db").is_file():
        c.heading("meaning search (vectors.db)")
        result = c.run_script(output / "vault_embed.py", "--vault", output, "eval", args.cases, "--k", k,
                              "--json", capture=True)
        try:
            scores = json.loads(result.stdout.strip().splitlines()[-1])
            for name, row in scores.items():
                field, mode = name.split("/")
                label = "English questions" if field == "question" else "Arabic queries"
                print(f"  {label:<18} {mode:<9} " + "   ".join(f"{key} {value:.2f}" if isinstance(value, float)
                                                             else f"{key} {value}" for key, value in row.items()))
        except (ValueError, IndexError):
            print(f"  FAILED: {c.last_error(result)}")
            ok = False
    if args.mcp:
        c.heading("MCP server")
        ok = check_mcp(output) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
