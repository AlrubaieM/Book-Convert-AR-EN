# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml==6.0.3"]
# ///
"""Find leftover text-layer mistakes in a converted PDF bundle and draft a correction file.

Some PDFs (for example books set in the AXt «Arabic XT» fonts) still carry a few wrong words
after the automatic repairs: a letter missing from the text layer, a ligature read the wrong
way, or ⟦?⟧ inside a clearly printed word. This script lists such words with their PDF page
and writes a correction file bound to the book's SHA-256. You check each entry against the
page image (the bundle's _support/pages or the PDF), keep or edit it, and then either

    copy the file to config/corrections/  (applied on every later conversion), or
    uv run scripts/book.py convert BOOK.pdf --corrections FILE.yaml --force

Corrections run last, after every automatic repair, and are listed in structure.json
(repairs.corrections) with how often each one applied.

Commands:
  suggest BUNDLE [-o FILE]   write a draft correction file (entries marked review: true)
  check FILE --pdf PDF       confirm the file is bound to that PDF and every entry is well formed
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import yaml

LETTER = "ء-غف-ي"
MARKS = "ً-ْٰ"
WORD = re.compile(f"[{LETTER}{MARKS}ـ⟦⟧?]+")

# (name, pattern on a word, proposed replacement or None, why)
PATTERNS = [
    ("lam + hamza + «لا» glyph (AXt)", re.compile(f"^ل([أإآ])لا(?=[{LETTER}])"), lambda m: "لل" + m.group(1),
     "AXt fonts draw «للإ/للأ» as ل + hamza + «لا»"),
    ("stray alef after hamza", re.compile(f"([أإآ])ا(?=[{LETTER}])"), lambda m: m.group(1),
     "a hamza letter followed by a bare alef inside a word is a font mapping defect"),
    ("lam-alef read as lam", re.compile(f"^([وفبك]?)ال(?=ست[{LETTER}]{{3,}})"), lambda m: m.group(1) + "الا",
     "a «لا» ligature mapped to «ل» drops an alef (الاستجابة → الستجابة); check the print"),
    ("tanween inside a word", re.compile(f"[ً-ٍ](?=[{LETTER}]{{2,}})"), None,
     "tanween can only stand at the end of a word"),
    ("unreadable mark inside a word", re.compile(f"[{LETTER}]⟦\\?⟧|⟦\\?⟧[{LETTER}]"), None,
     "ink inside a printed word could not be read; type the word as printed"),
]


def page_of(line_no: int, pages: list[dict]) -> int | None:
    for page in pages:
        a, b = page["markdown_lines"]
        if a <= line_no <= b:
            return page["pdf_page"]
    return None


def suggest(bundle: Path) -> dict:
    data = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
    if data.get("document", {}).get("source", {}).get("kind") != "pdf":
        raise ValueError("corrections are for PDF bundles")
    text = (bundle / data["markdown"]["file"]).read_text(encoding="utf-8").split("\n")
    in_body = False
    found: dict[tuple, dict] = {}
    for number, line in enumerate(text, 1):
        if line == '<div dir="rtl">':
            in_body = True
        if not in_body or line.startswith(("<a id=", ">", "- [", "---")):
            continue
        # skip OCR spans: they are marked, and corrections never touch OCR text
        plain = re.sub(r"⟦OCR⟧.*?⟦/OCR⟧", " ", line)
        for word in WORD.findall(plain):
            for name, pattern, fix, why in PATTERNS:
                match = pattern.search(word)
                if not match:
                    continue
                replacement = pattern.sub(fix, word, count=1) if fix else word
                key = (word, page_of(number, data["pages"]))
                entry = found.setdefault(key, {"page": key[1], "find": word, "replace": replacement,
                                               "basis": f"proposed by correct.py ({name}): {why}",
                                               "review": True, "occurrences": 0, "markdown_lines": []})
                entry["occurrences"] += 1
                if len(entry["markdown_lines"]) < 5:
                    entry["markdown_lines"].append(number)
    entries = sorted(found.values(), key=lambda e: (e["page"] or 0, e["find"]))
    return {"source_sha256": data["document"]["source"]["sha256"],
            "source_file": data["document"]["source"]["file_name"],
            "note": ("Draft. Check every entry against the page image; delete wrong ones, fix 'replace', "
                     "remove 'review: true'. Entries without a page apply to the whole book."),
            "corrections": entries}


def check(path: Path, pdf: Path) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    digest = sha256(pdf.read_bytes()).hexdigest()
    problems = []
    if data.get("source_sha256") != digest:
        problems.append(f"source_sha256 does not match {pdf.name} ({digest[:12]}…)")
    for n, item in enumerate(data.get("corrections", []), 1):
        if not isinstance(item, dict) or not item.get("find") or "replace" not in item:
            problems.append(f"entry {n}: needs 'find' and 'replace'")
        elif item.get("review"):
            problems.append(f"entry {n} ({item['find']}): still marked review: true")
        elif item["find"] == item["replace"]:
            problems.append(f"entry {n} ({item['find']}): replace is the same as find")
    return problems


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("suggest")
    s.add_argument("bundle", type=Path)
    s.add_argument("-o", "--output", type=Path, help="draft YAML (default: <bundle>/_support/corrections-draft.yaml)")
    c = sub.add_parser("check")
    c.add_argument("file", type=Path)
    c.add_argument("--pdf", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "suggest":
        draft = suggest(args.bundle)
        out = args.output or args.bundle / "_support" / "corrections-draft.yaml"
        out.write_text(yaml.safe_dump(draft, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8",
                       newline="\n")
        print(f"{len(draft['corrections'])} candidate corrections → {out}")
        return 0
    problems = check(args.file, args.pdf)
    for problem in problems:
        print("PROBLEM", problem)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
