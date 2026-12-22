# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 10: upload packs for AI apps that only take files (Claude Projects, ChatGPT Projects and
GPTs, NotebookLM, Gemini Gems), written to exports/<pack>/, outside the vault.

    uv run steps/10-export-packs.py                         # every pack in config/export-packs.json
    uv run steps/10-export-packs.py --pack notebooklm       # one pack
    uv run steps/10-export-packs.py -o "<vault folder>" --out "<packs folder>"

A pack holds the books' text, word for word, with a citation tag before every passage:
    [PDF p. 21 · printed p. 19 · lines 519-523]               (lines of the book's Markdown in the vault)
    [PDF p. 22 · lines 530 · UNCERTAIN]                       (OCR / unreadable / transcribed text, or a review page)
so an AI without tools can still quote and cite. Each pack also has 00-INSTRUCTIONS.md (the rules
and the case-analysis method, to upload with the books), instructions-short.txt (to paste into the
app's instruction field) and README.txt (how to upload it). Books are grouped or split to respect
the app's limits (config/export-packs.json); when the books need more files than the app allows,
the pack is cut into sets (set-1, set-2 …), each a complete upload of its own.

Reads the vault's vault.db: run steps/7-build-vault.py first. Run this again after adding a book.
Exit code 1 if a file would break a limit or a passage is missing from the pack.
"""

import argparse
import json
import re
import shutil
import sqlite3
from pathlib import Path

import _common as c

CONFIG = c.ROOT / "config" / "export-packs.json"
EXPORTS = c.ROOT / "exports"
MARK = ".export-pack"  # only folders holding this file are ever emptied
TOKEN_CHARS = 2.5


def tag(row: dict) -> str:
    parts = []
    if row["pdf_first"] is not None:
        a, b = row["pdf_first"], row["pdf_last"]
        parts.append(f"PDF p. {a}" if a == b else f"PDF pp. {a}-{b}")
        if row["printed_first"]:
            x, y = row["printed_first"], row["printed_last"]
            parts.append(f"printed p. {x}" if x == y else f"printed pp. {x}-{y}")
    a, b = row["first_line"], row["last_line"]
    parts.append(f"line {a}" if a == b else f"lines {a}-{b}")
    if row["kind"] == "footnote":
        parts.insert(0, "footnote")
    if row["uncertain"]:
        parts.append("UNCERTAIN")
    return "[" + " · ".join(parts) + "]"


def book_texts(db: Path) -> list[dict]:
    """Every book's export text, from vault.db: headings as Markdown headings, every other passage
    with its citation tag."""
    con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    books = []
    try:
        for b in con.execute("SELECT * FROM books ORDER BY book_id"):
            rows = con.execute("SELECT p.*, s.level FROM passages p LEFT JOIN sections s ON s.book_id = p.book_id"
                               " AND s.section_id = p.section_id WHERE p.book_id = ? ORDER BY p.first_line,"
                               " p.kind != 'heading'", (b["book_id"],)).fetchall()
            head = [f"# «{b['title']}»", "",
                    f"English title: {b['title_en']}. Source: {b['source_file']} ({b['kind']}"
                    + (f", {b['pages']} pages" if b["pages"] else "") + f"). Vault file: {b['markdown']}.",
                    "Cite as: «Arabic title», section, PDF page (printed page), from the tag before each passage. "
                    "Passages tagged UNCERTAIN were read by OCR or from an image: say so when quoting them.", ""]
            entries = []
            for r in rows:
                if r["kind"] == "heading":
                    entries.append("#" * min(6, max(2, (r["level"] or 1) + 1)) + " " + r["text"].strip())
                else:
                    entries.append(tag(r) + " " + r["text"].strip())
            books.append({"folder": b["folder"], "title": b["title"], "title_en": b["title_en"],
                          "head": "\n".join(head), "entries": entries})
    finally:
        con.close()
    return books


def measure(text: str) -> dict:
    return {"bytes": len(text.encode("utf-8")), "words": len(text.split()), "tokens": int(len(text) / TOKEN_CHARS)}


def fits(size: dict, pack: dict) -> bool:
    return all(pack.get(f"max_{k}") is None or size[k] <= pack[f"max_{k}"] for k in ("bytes", "words", "tokens"))


def render(head: str, entries: list[str]) -> str:
    return head + "\n" + "\n\n".join(entries)


def pieces(book: dict, pack: dict) -> list[dict]:
    """The book as one piece, or cut between passages into pieces that each fit the limits."""
    whole = render(book["head"], book["entries"])
    if fits(measure(whole), pack):
        return [{"titles": [book["title_en"]], "text": whole, "passages": len(book["entries"]), "label": book["title_en"]}]
    parts, current = [], []
    for entry in book["entries"]:
        if current and not fits(measure(render(book["head"], current + [entry])), pack):
            parts.append(current)
            current = []
        if not fits(measure(render(book["head"], [entry])), pack):
            raise SystemExit(f"one passage of {book['folder']} is larger than the {pack['app']} limit")
        current.append(entry)
    parts.append(current)
    total = len(parts)
    return [{"titles": [book["title_en"]], "passages": len(part), "label": f"{book['title_en']} (part {i} of {total})",
             "text": render(book["head"].replace("»", f"» — part {i} of {total}", 1), part)}
            for i, part in enumerate(parts, 1)]


def arrange(items: list[dict], pack: dict, slots: int) -> list[dict]:
    """One file per piece when they fit in `slots` files (or the pack wants one book per file);
    otherwise join neighbouring pieces, smallest pair first, until they fit or no pair can be joined
    (then the pack is cut into sets)."""
    files = list(items)
    if pack.get("one_book_per_file"):
        return files
    while len(files) > slots:
        best = None
        for i in range(len(files) - 1):
            joined = files[i]["text"] + "\n\n---\n\n" + files[i + 1]["text"]
            size = measure(joined)
            if fits(size, pack) and (best is None or size["bytes"] < best[1]):
                best = (i, size["bytes"], joined)
        if best is None:
            break
        i, _, joined = best
        a, b = files[i], files[i + 1]
        files[i:i + 2] = [{"titles": a["titles"] + b["titles"], "text": joined,
                           "passages": a["passages"] + b["passages"], "label": a["label"] + "; " + b["label"]}]
    return files


def short_instructions() -> str:
    return ("You answer from the uploaded Arabic law books only (start with 00-INSTRUCTIONS.md). "
            "Quote word for word, never paraphrase inside quotation marks. Cite every quote and claim with the "
            "book's Arabic title, the section heading above the passage, and the page from the tag before the "
            "passage, e.g. [PDF p. 21 · printed p. 19 · lines 519-523]. When the tag says UNCERTAIN, say the text "
            "was read by OCR or from an image and should be checked against that page. If the books do not cover "
            "a point, say so. For a case, follow the method in 00-INSTRUCTIONS.md: facts, issues, rules quoted "
            "with citations, application, other views, conclusion, limits. The books are studies and "
            "commentaries, not the official text of any law, and the answer is not legal advice.")


def instructions_file(vault: Path) -> str:
    parts = ["# Instructions for an AI using these law books", "",
             "These files are the books of an Arabic law-books vault, word for word. Before each passage a tag "
             "gives its citation: `[PDF p. 21 · printed p. 19 · lines 519-523]` (PDF page, the page number "
             "printed on it, and the lines of the book's Markdown file in the vault). `footnote` marks a "
             "footnote; `UNCERTAIN` marks text read by OCR or from an image, or a page that needs checking. "
             "Headings (`#`, `##` …) are the book's own sections: cite the nearest heading above a passage.", "",
             "## Rules", "", short_instructions(), ""]
    case = vault / "CASE-ANALYSIS.md"
    if case.is_file():
        text = case.read_text(encoding="utf-8")
        parts += ["## Method for analysing a case", "",
                  "(Ignore the commands (vault.py, MCP tools) in this method: here, search the uploaded files.)",
                  "", text.split("\n", 1)[1] if text.startswith("#") else text]
    return "\n".join(parts) + "\n"


PASSAGE_TAG = re.compile(r"^(?:\[(?:PDF pp?\. |footnote ·|lines? )|#{1,6} (?!«))", re.M)


def count_passages(text: str) -> int:
    """Passages in a pack file: one citation tag or section heading each. Counted by their own line
    starts, so a table cell such as a lone «#» (a «No.» column) in a passage is not taken for one."""
    return len(PASSAGE_TAG.findall(text))


def prepare(folder: Path) -> None:
    if folder.exists():
        if not (folder / MARK).is_file():
            raise SystemExit(f"{folder} exists and was not written by this step: move it away or use --out")
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / MARK).write_text("written by steps/10-export-packs.py; emptied on every run\n", encoding="utf-8")


def write_pack(name: str, pack: dict, books: list[dict], vault: Path, out: Path) -> dict:
    items = [p for b in books for p in pieces(b, pack)]
    slots = pack["max_files"] - 1  # one file is 00-INSTRUCTIONS.md
    files = arrange(items, pack, slots)
    sets = [files[i:i + slots] for i in range(0, len(files), slots)] or [[]]
    folder = out / name
    prepare(folder)
    guide = instructions_file(vault)
    report = {"pack": name, "sets": len(sets), "files": 0, "largest": {"bytes": 0, "words": 0, "tokens": 0},
              "passages": 0, "problems": []}
    for n, chunk in enumerate(sets, 1):
        where = folder / f"set-{n}" if len(sets) > 1 else folder
        where.mkdir(exist_ok=True)
        (where / f"00-INSTRUCTIONS{pack['extension']}").write_text(guide, encoding="utf-8", newline="\n")
        for i, f in enumerate(chunk, 1):
            names = list(dict.fromkeys(f["titles"]))
            label = f["label"] if len(names) == 1 else f"{names[0]} + {len(names) - 1} more"
            safe = "".join(ch for ch in label if ch not in '<>:"/\\|?*')[:120].strip()
            path = where / f"{i:02}-{safe}{pack['extension']}"
            path.write_text(f["text"] + "\n", encoding="utf-8", newline="\n")
            size = measure(f["text"])
            report["files"] += 1
            report["largest"] = {k: max(report["largest"][k], size[k]) for k in size}
            report["passages"] += count_passages(f["text"])
            if not fits(size, pack):
                report["problems"].append(f"{path.name} breaks a {pack['app']} limit: {size}")
        if len(chunk) + 1 > pack["max_files"]:
            report["problems"].append(f"set {n} has {len(chunk) + 1} files (limit {pack['max_files']})")
    (folder / "instructions-short.txt").write_text(short_instructions() + "\n", encoding="utf-8", newline="\n")
    readme = [f"Upload pack for {pack['app']}", "",
              "Written by steps/10-export-packs.py from the law-books vault. Do not edit; run the step again "
              "after the vault changes.", "", f"How to use: {pack['how']}",
              (f"The books need {len(sets)} sets: each set-N folder is one complete upload "
               f"(one project / notebook / Gem each)." if len(sets) > 1 else "Upload every file in this folder "
               "except README.txt, instructions-short.txt and .export-pack."),
              "", f"Limits used (config/export-packs.json): {pack['max_files']} files; per file "
              + ", ".join(f"{pack[f'max_{k}']:,} {k}" for k in ("bytes", "words", "tokens") if pack.get(f"max_{k}"))
              + ".",
              f"Source of the limits: {pack['source']}", "",
              "Books: " + "; ".join(b["title_en"] for b in books)]
    (folder / "README.txt").write_text("\n".join(readme) + "\n", encoding="utf-8", newline="\n")
    return report


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", type=Path, default=c.OUTPUT, help="vault folder (default: output/)")
    parser.add_argument("--out", type=Path, default=EXPORTS, help="where the packs go (default: exports/)")
    parser.add_argument("--pack", action="append", help="only this pack (repeat for several)")
    args = parser.parse_args(argv)
    vault, out = args.output.resolve(), args.out.resolve()
    if out == vault or vault in out.parents:
        print("refusing to write packs inside the vault: give --out outside it")
        return 1
    db = vault / "vault.db"
    if not db.is_file():
        print(f"no vault.db in {vault}: run steps/7-build-vault.py first")
        return 1
    config = json.loads(CONFIG.read_text(encoding="utf-8"))["packs"]
    names = args.pack or list(config)
    unknown = [n for n in names if n not in config]
    if unknown:
        print(f"unknown pack(s) {unknown}; known: {', '.join(config)}")
        return 1
    c.heading("10 export upload packs")
    books = book_texts(db)
    expected = sum(len(b["entries"]) for b in books)
    ok = True
    for name in names:
        report = write_pack(name, config[name], books, vault, out)
        missing = expected - report["passages"]
        if missing:
            report["problems"].append(f"{missing} passages missing from the pack")
        big = report["largest"]
        print(f"  {'OK ' if not report['problems'] else 'BAD'} {name}: {report['files']} book files in "
              f"{report['sets']} set(s); largest file {big['bytes'] / 1e6:.1f} MB, {big['words']} words, "
              f"~{big['tokens']} tokens → {c.project_label(out / name)}")
        for p in report["problems"]:
            print(f"      {p}")
        ok = ok and not report["problems"]
    print(f"\n  {len(books)} books, {expected} passages in every pack")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
