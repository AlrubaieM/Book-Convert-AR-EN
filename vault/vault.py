# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Search, read and cite the Arabic law-books vault (each book: <Title>.md + structure.json).

Run from anywhere with uv (no packages needed; plain `python vault.py …` works too):

    uv run vault.py list                                   # the books
    uv run vault.py info  "Principles of Legal Science"    # one book: source, pages, quality, how to read
    uv run vault.py toc   "Principles" --depth 3           # its sections, with ids, pages and lines
    uv run vault.py search "التعويض عن الضرر المعنوي"         # every passage, best first, with a citation
    uv run vault.py search "حسن النية" --book "Good Faith" --limit 5
    uv run vault.py read  "Principles" --section h1-h3     # one section's text + citation + its footnotes
    uv run vault.py read  "Principles" --page 21           # one PDF page
    uv run vault.py read  "Principles" --lines 279-288     # exact Markdown lines
    uv run vault.py read  "Principles" --block b120        # one paragraph / footnote / table
    uv run vault.py cite  "Principles" 281                 # the citation for a Markdown line (or 279-288)
    uv run vault.py chunks                                 # rebuild chunks.jsonl (for embeddings)
    uv run vault.py check                                  # verify every book's hashes and the vault's files

Add --json to any command for machine-readable output. A BOOK is its folder name, English title,
Arabic title, a unique part of any of these, or its number in `list`.

Search ignores diacritics, tatweel, hamza forms (أ إ آ ٱ → ا), ى/ي, ة/ه, punctuation and Markdown
markup. Several words must all appear in one passage (--any: at least one); "quoted words" must
appear together as a phrase. Passages are paragraphs, footnotes, tables, verses and headings.

Every result carries its citation: book, section path, PDF page (and the page number printed on
it), and the Markdown file and lines. Text marked ⟦OCR⟧, ⟦?⟧ or ⟦TRANSCRIBED⟧, and text on pages
whose status is review, ocr or transcribed, is flagged "uncertain": check it before quoting.
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from hashlib import sha256
import html
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
VAULT_FILES = ("catalog.json", "chunks.jsonl", "vault.py", "AI-INSTRUCTIONS.md", "VAULT-GUIDE.pdf")
UNCERTAIN_STATUS = ("review", "ocr", "transcribed")
STATUS_RANK = {"blank": 0, "verified": 1, "unchecked": 2, "review": 3, "ocr": 4, "transcribed": 5}
MARKER = re.compile(r"⟦/?(?:OCR|TRANSCRIBED)⟧|⟦\?⟧")
ANCHOR = re.compile(r'<a id="[^"]*"(?: [^>]*)?></a>')
FOOTNOTE_REF = re.compile(r"\[\^([^\]\s]+)\]")
FOOTNOTE_DEF = re.compile(r"^\[\^([^\]\s]+)\]:\s?")
ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!<>&|~=])")
DIACRITICS = set(range(0x0610, 0x061B)) | set(range(0x064B, 0x0660)) | {0x0670, 0x0640} | set(range(0x06D6, 0x06EE))
LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
                         "ک": "ك", "ی": "ي", "ھ": "ه",
                         **{d: str(i) for i, d in enumerate("٠١٢٣٤٥٦٧٨٩")},  # the books use Western digits
                         **{d: str(i) for i, d in enumerate("۰۱۲۳۴۵۶۷۸۹")}})
TAG = re.compile(r"(?<!\\)<(/?)([A-Za-z][A-Za-z0-9]*)[^>]*>")


# ---------------------------------------------------------------- text

def _tag(match: re.Match) -> str:
    closing, name = match.group(1), match.group(2).lower()
    if name == "br" or (closing and name in ("tr", "p", "li", "table")):
        return "\n"
    return " | " if closing and name in ("td", "th") else ""


def clean(text: str) -> str:
    """Markdown → the book's words: no anchors, no HTML tags or entities (table cells become « | »),
    no backslash escapes, no bold/italic markers."""
    text = ANCHOR.sub("", text)
    if "<" in text or "&" in text:
        text = TAG.sub(_tag, text)
        text = re.sub(r"(?<!\\)&(#?\w+);", lambda m: html.unescape(m.group(0)), text)
        text = re.sub(r"[ \t]*\|[ \t]*\n", "\n", text)
    text = re.sub(r"(?<!\\)\*\*|(?<!\\)__", "", text)
    return ESCAPE.sub(r"\1", text)


def plain_title(text: str | None) -> str:
    text = FOOTNOTE_REF.sub("", clean(text or ""))
    return re.sub(r"\s+", " ", MARKER.sub("", text)).strip(" :–-")


def _fold(ch: str) -> str:
    if ord(ch) in DIACRITICS:
        return ""
    ch = ch.translate(LETTERS).lower()
    return ch if ch.isalnum() else " "


def normalize(text: str) -> str:
    """Search form: no diacritics, unified letters, punctuation as spaces, single spaces."""
    text = MARKER.sub(" ", FOOTNOTE_REF.sub(" ", clean(text)))
    return re.sub(r"\s+", " ", "".join(_fold(c) for c in text)).strip()


def fold_map(text: str) -> tuple[str, list[int]]:
    """normalize() plus, for each character of the result, its index in `text` (for snippets)."""
    out, where, space = [], [], True
    for i, ch in enumerate(text):
        f = _fold(ch)
        if not f:
            continue
        if f == " ":
            if space:
                continue
            space = True
        else:
            space = False
        out.append(f)
        where.append(i)
    while out and out[-1] == " ":
        out.pop(), where.pop()
    return "".join(out), where


def parse_query(query: str) -> tuple[list[str], list[str]]:
    """(phrases, words), both normalized: "quoted text" is a phrase, the rest are single words."""
    phrases = [normalize(a or b) for a, b in re.findall(r'"([^"]+)"|«([^»]+)»', query)]
    rest = re.sub(r'"[^"]+"|«[^»]+»', " ", query)
    return [p for p in phrases if p], [w for w in normalize(rest).split() if w]


# ---------------------------------------------------------------- vault and books

class VaultError(Exception):
    pass


class Book:
    def __init__(self, vault: Path, entry: dict, number: int):
        self.vault, self.entry, self.number = vault, entry, number
        self.folder = entry["folder"]
        self.title = entry.get("title") or self.folder
        self.title_en = entry.get("title_en") or self.folder
        self.markdown_path = vault / entry["markdown"]
        self.structure_path = vault / entry["structure"]
        self._data = self._lines = None

    @property
    def data(self) -> dict:
        if self._data is None:
            self._data = json.loads(self.structure_path.read_text(encoding="utf-8"))
            pages = sorted((p for p in self._data.get("pages", []) if p.get("markdown_lines")),
                           key=lambda p: p["markdown_lines"][0])
            self._page_starts = [p["markdown_lines"][0] for p in pages]
            self._pages = pages
            self.sections = {s["id"]: s for s in self._data.get("sections", [])}
            self.blocks = sorted(self._data.get("blocks", []), key=lambda b: b["markdown_lines"][0])
            self.block_by_id = {b["id"]: b for b in self.blocks}
            self.page_by_number = {p["pdf_page"]: p for p in self._data.get("pages", [])}
            notes = [o for o in self._data.get("objects", []) if o.get("kind") == "footnote"]
            self.footnotes = {o["id"]: o for o in notes}
        return self._data

    @property
    def lines(self) -> list[str]:
        if self._lines is None:
            self._lines = self.markdown_path.read_text(encoding="utf-8").split("\n")
        return self._lines

    @property
    def markdown_file(self) -> str:
        return self.entry["markdown"]

    # -- lookups
    def page_at(self, line: int) -> dict | None:
        self.data
        i = bisect_right(self._page_starts, line) - 1
        if i >= 0 and self._pages[i]["markdown_lines"][0] <= line <= self._pages[i]["markdown_lines"][1]:
            return self._pages[i]
        return None

    def section_at(self, line: int) -> dict | None:
        best = None
        for s in self.data.get("sections", []):
            a, b = s["markdown_lines"]
            if a <= line <= b and (best is None or s["level"] > best["level"]
                                   or (s["level"] == best["level"] and a >= best["markdown_lines"][0])):
                best = s
        return best

    def section_path(self, section: dict | None) -> list[str]:
        path, seen = [], set()
        while section and section["id"] not in seen:
            seen.add(section["id"])
            path.append(plain_title(section.get("title")))
            section = self.sections.get(section.get("parent_id"))
        return list(reversed(path))

    def pages_between(self, first: int, last: int) -> list[dict]:
        self.data
        return [p for p in self._pages if p["markdown_lines"][0] <= last and p["markdown_lines"][1] >= first]

    # -- citation
    @property
    def total_lines(self) -> int:
        return len(self.lines) - (self.lines[-1] == "")

    def check_range(self, first: int, last: int) -> None:
        if not 1 <= first <= last <= self.total_lines:
            raise VaultError(f"{self.folder}: lines {first}-{last} are outside 1-{self.total_lines}")

    def citation(self, first: int, last: int, *, section: dict | None = None, text: str | None = None) -> dict:
        first, last = max(1, first), max(first, last)
        pages = self.pages_between(first, last)
        if not pages:  # a line between two pages: the page it continues
            page = self.page_at(first)
            pages = [page] if page else []
        section = section or self.section_at(first)
        statuses = sorted({p["status"] for p in pages}, key=lambda s: STATUS_RANK.get(s, 9))
        if text is None:
            text = "\n".join(self.lines[first - 1:last])
        markers = sorted({m for m in ("⟦OCR⟧", "⟦?⟧", "⟦TRANSCRIBED⟧") if m in text})
        pdf = [p["pdf_page"] for p in pages]
        printed = [p.get("printed_label") for p in pages if p.get("printed_label")]
        cite = {
            "book": self.folder, "title": self.title, "title_en": self.title_en,
            "section_id": section["id"] if section else None, "section_path": self.section_path(section),
            "pdf_pages": [min(pdf), max(pdf)] if pdf else None,
            "printed_pages": [printed[0], printed[-1]] if printed else None,
            "markdown_file": self.markdown_file, "markdown_lines": [first, last],
            "page_status": statuses, "markers": markers,
            "uncertain": bool(markers) or any(s in UNCERTAIN_STATUS for s in statuses),
        }
        cite["text"] = cite_text(cite)
        return cite


def cite_text(c: dict) -> str:
    """«Arabic title» (English title), section path, PDF p. N (printed p. M) [file: lines]."""
    parts = [f"«{c['title']}» ({c['title_en']})"]
    if c["section_path"]:
        parts.append(" › ".join(c["section_path"]))
    if c["pdf_pages"]:
        a, b = c["pdf_pages"]
        page = f"PDF p. {a}" if a == b else f"PDF pp. {a}-{b}"
        if c["printed_pages"]:
            x, y = c["printed_pages"]
            page += f" (printed p. {x})" if x == y else f" (printed pp. {x}-{y})"
        parts.append(page)
    a, b = c["markdown_lines"]
    parts.append(f"[{c['markdown_file']}: line {a}]" if a == b else f"[{c['markdown_file']}: lines {a}-{b}]")
    text = ", ".join(parts)
    if c["uncertain"]:
        why = [f"page status {s}" for s in c["page_status"] if s in UNCERTAIN_STATUS] + c["markers"]
        text += f" — UNCERTAIN ({', '.join(why)}): check the page image before quoting"
    return text


class Vault:
    def __init__(self, root: Path):
        self.root = root.resolve()
        catalog = self.root / "catalog.json"
        if not catalog.is_file():
            raise VaultError(f"{catalog} not found: give the vault folder with --vault")
        data = json.loads(catalog.read_text(encoding="utf-8"))
        entries = [e for e in data.get("books", []) if e.get("markdown") and e.get("structure")]
        self.books = [Book(self.root, e, i) for i, e in enumerate(entries, 1)]

    def find(self, name: str) -> Book:
        if name.isdigit() and 1 <= int(name) <= len(self.books):
            return self.books[int(name) - 1]
        key, akey = name.casefold().strip(), normalize(name)
        exact = [b for b in self.books if key in (b.folder.casefold(), b.title_en.casefold())
                 or akey == normalize(b.title)]
        if len(exact) == 1:
            return exact[0]
        partial = exact or [b for b in self.books if key in b.folder.casefold() or key in b.title_en.casefold()
                            or (akey and akey in normalize(b.title))]
        if len(partial) == 1:
            return partial[0]
        if not partial:
            raise VaultError(f"no book matches «{name}»; run `vault.py list`")
        raise VaultError(f"«{name}» matches {len(partial)} books: " + "; ".join(b.folder for b in partial))

    def select(self, names: list[str] | None) -> list[Book]:
        return [self.find(n) for n in names] if names else self.books


# ---------------------------------------------------------------- passages (search units and chunks)

def passages(book: Book):
    """(kind, first line, last line, section, text) for every heading and block, in book order."""
    data = book.data
    items = []
    for s in data.get("sections", []):
        line = s.get("heading_line") or s["markdown_lines"][0]
        items.append(("heading", line, line, s, plain_title(s.get("title"))))
    for b in book.blocks:
        if b["kind"] == "heading":
            continue
        a, z = b["markdown_lines"]
        text = clean("\n".join(book.lines[a - 1:z])).strip()
        section = book.sections.get(b.get("section_id")) or book.section_at(a)
        items.append((b["kind"], a, z, section, text, b["id"]))
    items.sort(key=lambda x: (x[1], x[0] != "heading"))
    return items


def snippet(text: str, needles: list[str], width: int = 110) -> str:
    blank = lambda m: " " * len(m.group(0))  # noqa: E731  (same length: indexes stay valid)
    folded, where = fold_map(MARKER.sub(blank, FOOTNOTE_REF.sub(blank, text)))
    hits = [folded.find(n) for n in needles if n and folded.find(n) >= 0]
    if not hits or not where:
        body = re.sub(r"\s+", " ", text).strip()
        return body[:2 * width] + ("…" if len(body) > 2 * width else "")
    at = where[min(hits)]
    a, b = max(0, at - width), min(len(text), at + width)
    body = re.sub(r"\s+", " ", text[a:b]).strip()
    return ("…" if a else "") + body + ("…" if b < len(text) else "")


def search(vault: Vault, query: str, books: list[Book], *, any_word: bool = False, limit: int = 20,
           kinds: set[str] | None = None) -> list[dict]:
    phrases, words = parse_query(query)
    if not phrases and not words:
        raise VaultError("empty query")
    whole = normalize(re.sub(r'["«»]', " ", query))
    results = []
    for book in books:
        for item in passages(book):
            kind, first, last, section, text = item[:5]
            if kinds and kind not in kinds:
                continue
            folded = normalize(text)
            if not folded or any(p not in folded for p in phrases):
                continue
            found = [w for w in words if w in folded]
            if words and (not found if any_word else len(found) < len(words)):
                continue
            score = sum(folded.count(w) for w in found) + 3 * sum(folded.count(p) for p in phrases)
            if whole and whole in folded:
                score += 10
            if kind == "heading":
                score += 5
            score += sum(1 for w in found if re.search(rf"(?<!\S){re.escape(w)}(?!\S)", folded))  # whole words
            cite = book.citation(first, last, section=section, text=text)
            results.append({"score": score, "kind": kind, "block_id": item[5] if len(item) > 5 else None,
                            "snippet": snippet(text, phrases + found), "citation": cite})
    order = {b.folder: b.number for b in vault.books}
    results.sort(key=lambda r: (-r["score"], order[r["citation"]["book"]], r["citation"]["markdown_lines"][0]))
    return results[:limit] if limit else results


def build_chunks(vault: Vault, max_chars: int = 2500):
    """Embedding chunks: consecutive passages of one section (never split), up to max_chars each;
    footnotes and tables are chunks of their own kind. Headings are not chunks: each chunk carries
    its section path in `context` and `citation`."""
    for book in vault.books:
        current: list = []

        def flush():
            if not current:
                return None
            first, last = current[0][1], current[-1][2]
            section = current[0][3]
            text = "\n\n".join(p[4] for p in current if p[4])
            cite = book.citation(first, last, section=section, text=text)
            kind = current[0][0] if current[0][0] in ("footnote", "table") else "text"
            ids = [p[5] for p in current if len(p) > 5]
            context = f"«{book.title}» ({book.title_en})" + (f" › {' › '.join(cite['section_path'])}"
                                                             if cite["section_path"] else "")
            current.clear()
            return {"id": f"{book.folder}#{ids[0] if ids else first}" + (f"-{ids[-1]}" if len(ids) > 1 else ""),
                    "kind": kind, "context": context, "text": text, "block_ids": ids, "citation": cite}

        for item in passages(book):
            kind, text = item[0], item[4]
            if kind == "heading":
                chunk = flush()
                if chunk:
                    yield chunk
                continue
            group = "note" if kind == "footnote" else "table" if kind == "table" else "text"
            prev = current[-1] if current else None
            prev_group = None if prev is None else ("note" if prev[0] == "footnote" else
                                                    "table" if prev[0] == "table" else "text")
            size = sum(len(p[4]) for p in current)
            if prev is not None and (prev[3] is not item[3] or prev_group != group or group == "table"
                                     or size + len(text) > max_chars):
                chunk = flush()
                if chunk:
                    yield chunk
            current.append(item)
        chunk = flush()
        if chunk:
            yield chunk


# ---------------------------------------------------------------- reading

def parse_range(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d+)\s*(?:[-–:]\s*(\d+))?\s*", value)
    if not m:
        raise VaultError(f"not a number or range: {value!r}")
    a = int(m.group(1))
    return a, int(m.group(2) or a)


def read(book: Book, args) -> dict:
    data = book.data
    section = None
    if args.section:
        section = book.sections.get(args.section)
        if not section:
            raise VaultError(f"{book.folder}: no section {args.section!r} (see `vault.py toc`)")
        first, last = section["markdown_lines"]
    elif args.block:
        block = book.block_by_id.get(args.block)
        if not block:
            raise VaultError(f"{book.folder}: no block {args.block!r}")
        first, last = block["markdown_lines"]
    elif args.page:
        a, z = parse_range(args.page)
        pages = [book.page_by_number[n] for n in range(a, z + 1) if n in book.page_by_number]
        spans = [p["markdown_lines"] for p in pages if p.get("markdown_lines")]
        if not spans:
            raise VaultError(f"{book.folder}: no text on PDF page(s) {args.page}" if data.get("pages") else
                             f"{book.folder} has no PDF pages (it is a {data['document']['source']['kind']} book)")
        first, last = min(s[0] for s in spans), max(s[1] for s in spans)
    elif args.lines:
        first, last = parse_range(args.lines)
        book.check_range(first, last)
    else:
        raise VaultError("say what to read: --section, --page, --lines or --block")
    first, last = max(1, first), min(last, book.total_lines)
    raw = book.lines[first - 1:last]
    text = "\n".join(raw) if args.raw else clean("\n".join(raw)).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    notes = []
    if not args.no_footnotes:  # the footnotes the passage refers to, wherever they are printed
        shown = {FOOTNOTE_DEF.match(l).group(1) for l in raw if FOOTNOTE_DEF.match(l)}
        for ref in dict.fromkeys(FOOTNOTE_REF.findall("\n".join(l for l in raw if not FOOTNOTE_DEF.match(l)))):
            note = book.footnotes.get(ref)
            if ref in shown or not note or not note.get("markdown_lines"):
                continue
            a, z = note["markdown_lines"]
            body = "\n".join(book.lines[a - 1:z])
            notes.append({"id": ref, "text": body if args.raw else clean(body).strip(),
                          "citation": book.citation(a, z, text=body)})
    return {"citation": book.citation(first, last, section=section, text="\n".join(raw)), "text": text,
            "footnotes": notes}


# ---------------------------------------------------------------- check

def check(vault: Vault) -> list[str]:
    problems = []
    for book in vault.books:
        if not book.markdown_path.is_file() or not book.structure_path.is_file():
            problems.append(f"{book.folder}: Markdown or structure.json missing")
            continue
        data = book.data
        raw = book.markdown_path.read_bytes()
        if sha256(raw).hexdigest() != data["markdown"]["sha256"]:
            problems.append(f"{book.folder}: the Markdown does not match structure.json (sha256): it was edited")
        for b in book.blocks:
            a, z = b["markdown_lines"]
            if sha256("\n".join(book.lines[a - 1:z]).encode("utf-8")).hexdigest() != b["sha256"]:
                problems.append(f"{book.folder}: block {b['id']} text does not match its sha256")
                break
        extra = sorted(p.name for p in (vault.root / book.folder).iterdir()
                       if p.name not in (book.markdown_path.name, "structure.json"))
        if extra:
            problems.append(f"{book.folder}: files that do not belong in the vault: {', '.join(extra)}")
    folders = {b.folder for b in vault.books}
    for p in sorted(vault.root.iterdir()):
        if p.name not in folders and p.name not in VAULT_FILES:
            problems.append(f"{p.name}: does not belong in the vault")
    for name in VAULT_FILES:
        if not (vault.root / name).is_file():
            problems.append(f"{name}: missing from the vault")
    sources: dict[str, list[str]] = {}
    for book in vault.books:
        sources.setdefault(book.entry.get("source_sha256") or book.folder, []).append(book.folder)
    for same in sources.values():
        if len(same) > 1:
            problems.append(f"the same source file is in {len(same)} books: {', '.join(same)} (keep one)")
    return problems


# ---------------------------------------------------------------- output

def emit(args, value, text: str) -> None:
    if args.json:
        print(json.dumps(value, ensure_ascii=False, indent=2))
    else:
        print(text)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Arabic on a Windows console
        if os.name == "nt" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", type=Path, default=HERE, help="the vault folder (default: this script's folder)")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--json", action="store_true", help="machine-readable output")
        return p

    command("list", "the books in the vault")
    p = command("info", "one book: source, pages, quality, how to read its markers")
    p.add_argument("book")
    p = command("toc", "a book's sections")
    p.add_argument("book")
    p.add_argument("--depth", type=int, default=0, help="deepest heading level to show (default: all)")
    p = command("search", "find passages; every hit carries its citation")
    p.add_argument("query", nargs="+")
    p.add_argument("--book", action="append", help="only this book (repeat for several)")
    p.add_argument("--any", action="store_true", help="a passage needs only one of the words")
    p.add_argument("--kind", action="append", help="only these passage kinds: heading, paragraph, footnote, table …")
    p.add_argument("--limit", type=int, default=20, help="most hits to show (0: all; default 20)")
    p = command("read", "a section, page, line range or block, with its citation and footnotes")
    p.add_argument("book")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--section")
    g.add_argument("--page", help="a PDF page or range, e.g. 21 or 21-23")
    g.add_argument("--lines", help="Markdown lines, e.g. 279-288")
    g.add_argument("--block")
    p.add_argument("--raw", action="store_true", help="the exact Markdown lines (anchors, escapes)")
    p.add_argument("--no-footnotes", action="store_true")
    p = command("cite", "the citation for a Markdown line or line range")
    p.add_argument("book")
    p.add_argument("lines")
    p = command("chunks", "write chunks.jsonl: passages with citations, ready for any embedding tool")
    p.add_argument("--out", type=Path, help="default: <vault>/chunks.jsonl")
    p.add_argument("--max-chars", type=int, default=2500)
    command("check", "verify hashes and that the vault holds only vault files")
    args = parser.parse_args(argv)

    try:
        vault = Vault(args.vault)
        if args.command == "list":
            rows = [{"number": b.number, "folder": b.folder, "title": b.title, "title_en": b.title_en,
                     "kind": b.entry.get("kind"), "pages": b.entry.get("pages"), "sections": b.entry.get("sections"),
                     "footnotes": b.entry.get("footnotes"), "markdown": b.markdown_file,
                     "structure": b.entry["structure"]} for b in vault.books]
            emit(args, rows, "\n".join(f"{r['number']:>3}. {r['title_en']}  «{r['title']}»  "
                                       f"({r['kind']}, {r['pages'] or '-'} pages, {r['sections']} sections)"
                                       for r in rows))
        elif args.command == "info":
            book = vault.find(args.book)
            d = book.data
            info = {"folder": book.folder, "title": book.title, "title_en": book.title_en,
                    "authors": d["document"].get("authors"), "source": d["document"]["source"],
                    "markdown": book.markdown_file, "structure": book.entry["structure"],
                    "quality": d.get("quality", {}).get("summary"),
                    "how_to_read": d.get("quality", {}).get("how_to_read")}
            q = info["quality"] or {}
            lines = [f"{book.title_en}  «{book.title}»", f"source: {info['source'].get('file_name')} "
                     f"({info['source'].get('kind')}, {info['source'].get('page_count') or '-'} pages)",
                     f"files: {book.markdown_file}, {book.entry['structure']}",
                     f"pages by status: {q.get('status')}", f"sections {q.get('sections')}, footnotes {q.get('footnotes')}"]
            lines += [f"  {k}: {v}" for k, v in (info["how_to_read"] or {}).items()]
            emit(args, info, "\n".join(lines))
        elif args.command == "toc":
            book = vault.find(args.book)
            rows = []
            for s in book.data.get("sections", []):
                if args.depth and s["level"] > args.depth:
                    continue
                c = book.citation(*s["markdown_lines"], section=s, text="")
                rows.append({"id": s["id"], "level": s["level"], "title": plain_title(s.get("title")),
                             "pdf_pages": c["pdf_pages"], "markdown_lines": s["markdown_lines"]})
            emit(args, rows, "\n".join(f"{'  ' * (r['level'] - 1)}{r['title']}  [{r['id']}"
                                       + (f", p. {r['pdf_pages'][0]}" if r["pdf_pages"] else "")
                                       + f", lines {r['markdown_lines'][0]}-{r['markdown_lines'][1]}]" for r in rows))
        elif args.command == "search":
            hits = search(vault, " ".join(args.query), vault.select(args.book), any_word=args.any,
                          limit=args.limit, kinds=set(args.kind) if args.kind else None)
            emit(args, hits, "\n\n".join(f"{i}. [{h['kind']}] {h['snippet']}\n   {h['citation']['text']}"
                                         for i, h in enumerate(hits, 1)) or "no passage found")
        elif args.command == "read":
            result = read(vault.find(args.book), args)
            text = [result["citation"]["text"], "", result["text"]]
            for note in result["footnotes"]:
                text += ["", note["text"], f"   {note['citation']['text']}"]
            emit(args, result, "\n".join(text))
        elif args.command == "cite":
            book = vault.find(args.book)
            first, last = parse_range(args.lines)
            book.check_range(first, last)
            c = book.citation(first, last)
            emit(args, c, c["text"])
        elif args.command == "chunks":
            out = args.out or vault.root / "chunks.jsonl"
            count = 0
            with open(out, "w", encoding="utf-8", newline="\n") as handle:
                for chunk in build_chunks(vault, args.max_chars):
                    handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
                    count += 1
            emit(args, {"file": str(out), "chunks": count}, f"{count} chunks → {out}")
        elif args.command == "check":
            problems = check(vault)
            emit(args, {"ok": not problems, "books": len(vault.books), "problems": problems},
                 "\n".join(problems) if problems else f"OK: {len(vault.books)} books, hashes match, vault is clean")
            return 1 if problems else 0
    except VaultError as exc:
        print(f"vault.py: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as exc:  # a book listed in catalog.json is missing or unreadable
        print(f"vault.py: cannot read the vault: {exc!r} (rebuild it with the project's steps/7-build-vault.py)",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
