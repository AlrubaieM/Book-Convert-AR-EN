# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml==6.0.3"]
# ///
"""Fix what the automatic converter leaves in a hard PDF: wrong words, wrong headings, drawn-only text.

Some PDFs (books set in the AXt «Arabic XT» fonts, calligraphic covers, plan lists in bold) still
carry a few mistakes after the automatic repairs. Each book gets one correction file in
config/corrections/, bound to the PDF's SHA-256 and applied by scripts/book.py on every
conversion, after all automatic repairs. It can hold:

  corrections   exact find/replace in the text (a letter missing from the text layer, ⟦?⟧ in a word);
                `whole_word: true` matches only a whole word, `regex: true` takes find as a regular
                expression (replace may use \1); `page` limits it to one PDF page
  headings      role body (not a heading) or role heading (+ level 2-6) for a line
  paragraphs    action break (a new paragraph starts at a line) or join (the line goes on the paragraph above)
  supplied      lines transcribed from the page image for text that is only drawn (marked ⟦TRANSCRIBED⟧)
  glyphs        {font, gid, text, basis}: the reading of one font glyph the text layer maps wrongly or
                not at all (a ligature given only its last letter, an unmapped mark), checked on the
                page images; font without its subset tag, gid as structure.json repairs show it
  title_ar, authors

Typical session (check every drafted entry against the page image before keeping it):

  uv run scripts/correct.py init     "output/My Book"        # creates config/corrections/my-book.yaml
  uv run scripts/correct.py suggest  "output/My Book"        # draft text corrections
  uv run scripts/correct.py headings "output/My Book"        # draft heading overrides
  uv run scripts/correct.py paragraphs "output/My Book"      # draft paragraph breaks and joins
  (copy the checked entries into the correction file, delete 'review: true')
  uv run scripts/correct.py check    config/corrections/my-book.yaml --pdf "C:/Books/book.pdf"
  uv run scripts/correct.py rebuild  "output/My Book"        # convert again with the corrections

Everything applied is reported in structure.json (repairs.corrections, repairs.transcriptions,
repairs.heading_overrides, repairs.paragraph_overrides) with how often it applied.

Commands:
  init BUNDLE                    create the book's correction file if it does not exist
  suggest BUNDLE [-o FILE]       draft text corrections (entries marked review: true)
  headings BUNDLE [-o FILE]      draft heading overrides for headings that look wrong
  paragraphs BUNDLE [-o FILE]    draft paragraph breaks/joins where the spacing and punctuation disagree
  check FILE --pdf PDF           confirm the file is bound to that PDF and every entry is well formed
  rebuild BUNDLE [--input DIR]   convert the bundle's source PDF again (found by SHA-256), replacing it
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle import support_dir  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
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


PLAN = re.compile(r"^(?:ال)?(?:خط[ةه]|تقسيم)(?: (?:ال)?(?:بحث|دراس[ةه]))?\s*:?$")


def headings(bundle: Path) -> dict:
    """Flag headings that are probably not section headings, and draft «role: body» overrides.

    Signals: a heading on a page with no other text of its own, a heading that ends with a page
    number (a contents entry), a heading inside a «خطة البحث» section (a plan item), a heading
    whose section holds no text before the next heading, or the same title twice.
    """
    data = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
    sections, blocks = data["sections"], data["blocks"]
    md_path = bundle / data["markdown"]["file"]
    lines = md_path.read_text(encoding="utf-8").split("\n") if md_path.is_file() else []

    def length(block):
        a, b = block["markdown_lines"]
        return len(re.sub(r"<a [^>]*></a>", "", " ".join(lines[a - 1:b])).strip()) if lines else 999

    own = {s["id"]: [b for b in blocks if b["section_id"] == s["id"] and b["kind"] in ("paragraph", "verse", "table")]
           for s in sections}
    titles = [s["title"] for s in sections]
    entries = []
    plan_parent = None
    for s in sections:
        reasons = []
        if PLAN.match(s["title"].strip()):
            plan_parent = s
            continue
        page = (s.get("pdf_pages") or [0])[0] or 0
        plan_page = (plan_parent.get("pdf_pages") or [0])[0] if plan_parent else None
        short_only = bool(own[s["id"]]) and all(length(b) < 80 for b in own[s["id"]])
        listed = plan_parent and any(s["title"] in " ".join(lines[b["markdown_lines"][0] - 1:b["markdown_lines"][1]])
                                     for b in own[plan_parent["id"]])  # the plan names it: the real heading
        if plan_parent and not listed and (s.get("parent_id") == plan_parent["id"]
                                           or (plan_page and plan_page <= page <= plan_page + 3 and short_only)):
            reasons.append("follows «خطة البحث» with only short plan lines under it: a plan item")
        if re.search(r"\s\d{1,4}$", s["title"]):
            reasons.append("ends with a page number: a contents entry")
        if titles.count(s["title"]) > 1:
            reasons.append("the same title appears more than once")
        if not own[s["id"]] and not any(t.get("parent_id") == s["id"] for t in sections):
            reasons.append("no text of its own before the next heading")
        if re.search(r":$", s["title"]) and not own[s["id"]]:
            reasons.append("a label ending in «:» with nothing under it")
        if reasons:
            page = (s.get("pdf_pages") or [None])[0]
            entries.append({"page": page, "text": s["title"][:40], "role": "body", "review": True,
                            "basis": "proposed by correct.py headings: " + "; ".join(reasons),
                            "current_level": s["level"]})
    return {"source_sha256": data["document"]["source"]["sha256"],
            "source_file": data["document"]["source"]["file_name"],
            "note": ("Draft. Keep only entries that are really not headings (role: body), or change role to "
                     "'heading' and add 'level: 2-6' to force a heading; remove 'review: true'; copy the "
                     "entries under 'headings:' in the book's correction file."),
            "headings": entries}


SENTENCE_END = re.compile(r"[.:؛!؟…][\"»”\])]*(?:\[\^[^\]]+\])*\s*$")
LIST_START = re.compile(r"^(?:\d{1,3}\s*[-–.)]|\(\d{1,3}\)|[أبجدهوزحطي]\s*[-–.)]|[-–•])\s")


def paragraphs(bundle: Path) -> dict:
    """Draft paragraph overrides: «break» where a paragraph probably starts inside a block, «join» where
    a block probably goes on from the one above.

    Signals: the converter's own boundary doubts (the support folder's review.json paragraph_candidates: a full
    line ending a sentence that was joined; a break after a short line with no sentence end), and
    two paragraphs in a row where the first stops mid-sentence.
    """
    data = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
    review_path = support_dir(bundle) / "review.json"
    review = json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else {}
    md_path = bundle / data["markdown"]["file"]
    lines = md_path.read_text(encoding="utf-8").split("\n") if md_path.is_file() else []

    def text_of(block):
        a, b = block["markdown_lines"]
        return re.sub(r"\\(.)", r"\1", " ".join(lines[a - 1:b])).strip()

    entries, seen = [], set()

    def add(page, text, action, reason):
        start = " ".join(text.replace("ـ", "").split()[:6])[:40].strip()
        if page and re.search(f"[{LETTER}]", start) and (page, start) not in seen:
            seen.add((page, start))
            entries.append({"page": page, "text": start, "action": action, "review": True,
                            "basis": "proposed by correct.py paragraphs: " + reason})

    for item in review.get("paragraph_candidates", []):
        if item["kind"] == "paragraph-boundary":
            add(item["page"], item["text"], "break", "the line above fills the width and ends a sentence or changes size")
        else:
            add(item["page"], item["text"], "join", "the line above is short but does not end a sentence")
    blocks = data["blocks"]
    for before, after in zip(blocks, blocks[1:]):
        if before["kind"] != "paragraph" or after["kind"] != "paragraph" or before["section_id"] != after["section_id"]:
            continue
        if after["pdf_pages"][0] - before["pdf_pages"][1] > 1:
            continue
        first, second = text_of(before), text_of(after)
        if first and second and not SENTENCE_END.search(first) and not LIST_START.match(second):
            add(after["pdf_pages"][0], second, "join", "the paragraph above stops mid-sentence")
    entries.sort(key=lambda e: (e["page"], e["text"]))
    return {"source_sha256": data["document"]["source"]["sha256"],
            "source_file": data["document"]["source"]["file_name"],
            "note": ("Draft. Look at each page image; keep only entries where the printed page really starts a "
                     "paragraph at that line (action: break) or runs on (action: join); remove 'review: true'; "
                     "copy the entries under 'paragraphs:' in the book's correction file."),
            "paragraphs": entries}


def init(bundle: Path, folder: Path) -> Path:
    """Create the book's correction file (config/corrections/<bundle folder>.yaml) if it does not exist."""
    data = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
    digest = data["document"]["source"]["sha256"]
    for existing in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:  # one file per book, found by hash
        if (yaml.safe_load(existing.read_text(encoding="utf-8")) or {}).get("source_sha256") == digest:
            return existing
    slug = re.sub(r"[^a-z0-9]+", "-", bundle.name.lower()).strip("-")[:60] or "book"
    path = folder / f"{slug}.yaml"
    if path.exists():
        return path
    folder.mkdir(parents=True, exist_ok=True)
    source = data["document"]["source"]
    path.write_text(
        f"# Corrections for «{data['document']['title']}». Applied by scripts/book.py after every automatic\n"
        "# repair, only to the PDF with this SHA-256. Check every entry against the page image.\n\n"
        f"source_sha256: {source['sha256']}\nsource_file: {source['file_name']}\n"
        "# title_ar: \n# authors: []\n\n"
        "corrections: []   # {page, find, replace, basis}      draft: correct.py suggest\n"
        "headings: []      # {page, text, role: body|heading, level?, basis}   draft: correct.py headings\n"
        "paragraphs: []    # {page, text: line start, action: break|join, basis}   draft: correct.py paragraphs\n"
        "supplied: []      # {page, lines: [...], replace_page: true | before: <text>, basis}  drawn-only text\n",
        encoding="utf-8", newline="\n")
    return path


def rebuild(bundle: Path, inputs: list[Path], corrections: Path | None) -> int:
    """Convert the bundle's source again (found by SHA-256 in the input folders), replacing the bundle."""
    import subprocess

    data = json.loads((bundle / "structure.json").read_text(encoding="utf-8"))
    digest = data["document"]["source"]["sha256"]
    source = next((p for folder in inputs for p in sorted(folder.glob("*.pdf"))
                   if sha256(p.read_bytes()).hexdigest() == digest), None)
    if source is None:
        print(f"source PDF with SHA-256 {digest[:12]}… not found in {', '.join(map(str, inputs))}")
        return 1
    command = ["uv", "run", "--script", str(Path(__file__).with_name("book.py")), "convert", str(source),
               "-o", str(bundle.parent), "--title-en", bundle.name, "--force"]
    if corrections:
        command += ["--corrections", str(corrections)]
    return subprocess.run(command, check=False).returncode


def check(path: Path, pdf: Path) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    digest = sha256(pdf.read_bytes()).hexdigest()
    problems = []
    if data.get("source_sha256") != digest:
        problems.append(f"source_sha256 does not match {pdf.name} ({digest[:12]}…)")
    for n, item in enumerate(data.get("corrections") or [], 1):
        if not isinstance(item, dict) or not item.get("find") or "replace" not in item:
            problems.append(f"correction {n}: needs 'find' and 'replace'")
        elif item.get("review"):
            problems.append(f"correction {n} ({item['find']}): still marked review: true")
        elif item["find"] == item["replace"]:
            problems.append(f"correction {n} ({item['find']}): replace is the same as find")
        elif item.get("regex"):
            try:
                re.compile(item["find"])
            except re.error as exc:
                problems.append(f"correction {n} ({item['find']}): not a valid regular expression ({exc})")
    for n, item in enumerate(data.get("headings") or [], 1):
        if not isinstance(item, dict) or not item.get("page") or not item.get("text") or item.get("role") not in ("body", "heading"):
            problems.append(f"heading {n}: needs page, text and role body|heading")
        elif item.get("review"):
            problems.append(f"heading {n} ({item['text']}): still marked review: true")
        elif item.get("level") is not None and not 2 <= int(item["level"]) <= 6:
            problems.append(f"heading {n} ({item['text']}): level must be 2-6")
    for n, item in enumerate(data.get("paragraphs") or [], 1):
        if not isinstance(item, dict) or not item.get("page") or not item.get("text") or item.get("action") not in ("break", "join"):
            problems.append(f"paragraph {n}: needs page, text and action break|join")
        elif item.get("review"):
            problems.append(f"paragraph {n} ({item['text']}): still marked review: true")
    for n, item in enumerate(data.get("supplied") or [], 1):
        if not isinstance(item, dict) or not item.get("page") or not isinstance(item.get("lines"), list) or not item.get("basis"):
            problems.append(f"supplied {n}: needs page, lines (a list) and basis")
    for n, item in enumerate(data.get("glyphs") or [], 1):
        if (not isinstance(item, dict) or not item.get("font") or not isinstance(item.get("gid"), int)
                or not isinstance(item.get("text"), str) or not item.get("basis")):
            problems.append(f"glyph {n}: needs font, gid (a number), text (empty drops the glyph) and basis")
    for n, item in enumerate(data.get("checked_pages") or [], 1):
        if not isinstance(item, dict) or not isinstance(item.get("page"), int) or not item.get("basis"):
            problems.append(f"checked page {n}: needs page (a number) and basis")
    return problems


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("suggest")
    s.add_argument("bundle", type=Path)
    s.add_argument("-o", "--output", type=Path, help="draft YAML (default: the bundle's support folder, corrections-draft.yaml)")
    h = sub.add_parser("headings")
    h.add_argument("bundle", type=Path)
    h.add_argument("-o", "--output", type=Path, help="draft YAML (default: the bundle's support folder, headings-draft.yaml)")
    g = sub.add_parser("paragraphs")
    g.add_argument("bundle", type=Path)
    g.add_argument("-o", "--output", type=Path, help="draft YAML (default: the bundle's support folder, paragraphs-draft.yaml)")
    i = sub.add_parser("init")
    i.add_argument("bundle", type=Path)
    i.add_argument("--folder", type=Path, default=ROOT / "config" / "corrections")
    r = sub.add_parser("rebuild")
    r.add_argument("bundle", type=Path)
    r.add_argument("--input", type=Path, action="append", default=[], help="folder(s) holding the source PDF "
                                                                           "(default: input/)")
    r.add_argument("--corrections", type=Path, help="a correction file outside config/corrections")
    c = sub.add_parser("check")
    c.add_argument("file", type=Path)
    c.add_argument("--pdf", type=Path, required=True)
    args = parser.parse_args(argv)
    drafters = {"suggest": (suggest, "corrections", "corrections"), "headings": (headings, "headings", "heading overrides"),
                "paragraphs": (paragraphs, "paragraphs", "paragraph overrides")}
    if args.command in drafters:
        function, key, label = drafters[args.command]
        draft = function(args.bundle)
        out = args.output or support_dir(args.bundle) / f"{key}-draft.yaml"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(yaml.safe_dump(draft, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8",
                       newline="\n")
        print(f"{len(draft[key])} candidate {label} → {out}")
        return 0
    if args.command == "init":
        print(init(args.bundle, args.folder))
        return 0
    if args.command == "rebuild":
        return rebuild(args.bundle, args.input or [ROOT / "input"], args.corrections)
    problems = check(args.file, args.pdf)
    for problem in problems:
        print("PROBLEM", problem)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
