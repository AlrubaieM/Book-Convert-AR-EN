# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Find and fix broken words in the vault text, and find local paths that leaked into the vault.

    uv run --script scripts/wordfix.py scan                        # report what needs fixing
    uv run --script scripts/wordfix.py add "output/<Title>" --find X --replace Y [--page N]
                                           [--whole-word | --regex] --basis "what the page image shows"

scan  reads output/vault.db and output/ and lists:
      1. words that lost a letter inside a ligature: a word ending in «ى» whose form with «لى» is far more
         common in the vault («عى» for «على», «وعى» for «وعلى»); the font drew «لى» as one glyph that the
         PDF text layer maps to «ى» alone;
      2. lone «ال» / «إل» / «عل» fragments, with their page and context (a split or broken word);
      3. local folder paths (C:/Users/..., AppData, Temp) inside any vault file.
      Each finding still has to be checked on the page image before it is fixed.
add   appends one correction to config/corrections/<slug>-wordfix.yaml (bound to the book's source SHA-256);
      the same page + find is replaced, not added twice. Run `uv run steps/6-apply-corrections.py` afterwards.
"""

import argparse
import collections
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAULT = ROOT / "output"
HARAKAT = re.compile(r"[\u064B-\u0652\u0640]")
WORD = re.compile(r"[\u0621-\u064A\u064B-\u0652\u0640]+")
EDGE_B, EDGE_A = r"(?<![\w\u0600-\u06FF])", r"(?![\w\u0600-\u06FF])"
FRAGMENTS = re.compile(EDGE_B + r"(ال|إل|عل)" + EDGE_A)
LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|AppData[\\/]|[\\/]Temp[\\/]claude", re.IGNORECASE)


def q(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def scan(_args) -> int:
    db = sqlite3.connect(VAULT / "vault.db")
    titles = dict(db.execute("select book_id, folder from books"))
    rows = list(db.execute("select book_id, pdf_first, text from passages"))
    words, per_book = collections.Counter(), collections.defaultdict(collections.Counter)
    for book, _, text in rows:
        for w in WORD.findall(text):
            w = HARAKAT.sub("", w)
            words[w] += 1
            per_book[w][titles[book]] += 1
    found = 0
    print("1. Words that lost «ل» before a final «ى» (lam-ya ligature):")
    for w, n in words.most_common():
        if len(w) < 2 or not w.endswith("ى") or w[-2] == "ل":
            continue
        alt = w[:-1] + "لى"
        if words[alt] >= 3 and words[alt] > 3 * n:
            found += 1
            print(f"   «{w}» {n}× (vs «{alt}» {words[alt]}×): " + "; ".join(f"{b} {c}" for b, c in per_book[w].items()))
    print("2. Lone word fragments:")
    for book, page, text in rows:
        for m in FRAGMENTS.finditer(text):
            found += 1
            print(f"   {titles[book]} p.{page}: …{text[max(0, m.start() - 30):m.end() + 30]}…".replace("\n", " "))
    print("3. Local paths inside vault files:")
    for path in sorted(VAULT.rglob("*")):
        if path.suffix.lower() in {".md", ".json", ".jsonl", ".txt", ".yaml"} and path.is_file():
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if LOCAL_PATH.search(line):
                    found += 1
                    print(f"   {path.relative_to(VAULT)}:{n}: {LOCAL_PATH.search(line).group(0)}…")
    print(f"{found} finding(s).")
    return 0


def add(args) -> int:
    folder = Path(args.book)
    folder = folder if folder.is_absolute() else ROOT / folder
    structure = json.loads((folder / "structure.json").read_text(encoding="utf-8"))
    source = structure["document"]["source"]
    if LOCAL_PATH.search(args.basis):
        print("refused: the basis holds a local folder path; describe the page image instead", file=sys.stderr)
        return 2
    slug = re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-")[:60]
    out = ROOT / "config" / "corrections" / f"{slug}-wordfix.yaml"
    entries = []
    if out.exists():
        block = None
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.startswith("- "):
                block = [line]
                entries.append(block)
            elif line.startswith("  ") and block is not None:
                block.append(line)
    entry = ([f"- page: {args.page}", f"  find: {q(args.find)}"] if args.page else [f"- find: {q(args.find)}"])
    entry += [f"  replace: {q(args.replace)}"]
    entry += ["  whole_word: true"] if args.whole_word else []
    entry += ["  regex: true"] if args.regex else []
    entry += [f"  basis: {q(args.basis)}"]
    def key(e: list[str]) -> tuple[str, str]:
        page = e[0] if e[0].startswith("- page:") else ""
        find = next(x for x in e if x.lstrip("- ").startswith("find:")).lstrip("- ")
        return page, find

    entries = [e for e in entries if key(e) != key(entry)]
    entries.append(entry)
    lines = [f"# «{structure['document'].get('title', folder.name)}»: broken words fixed after checking the page images",
             "# (scripts/wordfix.py). Each entry names what the page image shows.", "",
             f"source_sha256: {source['sha256']}", f"source_file: {q(source['file_name'])}", "corrections:"]
    for e in entries:
        lines += e
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{folder.name}: {len(entries)} correction(s) → {out.relative_to(ROOT)}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan").set_defaults(func=scan)
    a = sub.add_parser("add")
    a.add_argument("book")
    a.add_argument("--find", required=True)
    a.add_argument("--replace", required=True)
    a.add_argument("--page", type=int)
    kind = a.add_mutually_exclusive_group()
    kind.add_argument("--whole-word", action="store_true")
    kind.add_argument("--regex", action="store_true")
    a.add_argument("--basis", required=True)
    a.set_defaults(func=add)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
