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
    uv run vault.py db                                     # write / update vault.db (SQLite + full-text)
    uv run vault.py layout                                 # llms.txt, INDEX.md, each book's README.md + parts/
    uv run vault.py sql "SELECT title, pages FROM books"   # any read-only SQL on vault.db
    uv run vault.py articles                               # the laws whose articles the books cite
    uv run vault.py articles 120 --law "المعاملات المدنية"    # every passage citing article 120 of that law
    uv run vault.py topics "الضرر المعنوي"                    # sections on a topic, in every book
    uv run vault.py related "Principles" --block b120      # passages elsewhere citing the same articles
    uv run vault.py check                                  # verify every book's hashes and the vault's files

Add --json to any command for machine-readable output. A BOOK is its folder name, English title,
Arabic title, a unique part of any of these, or its number in `list`.

Search ignores diacritics, tatweel, hamza forms (أ إ آ ٱ → ا), ى/ي, ة/ه, punctuation and Markdown
markup. Several words must all appear in one passage (--any: at least one); "quoted words" must
appear together as a phrase. Passages are paragraphs, footnotes, tables, verses and headings.

Every result carries its citation: book, section path, PDF page (and the page number printed on
it), and the Markdown file and lines. Text marked ⟦OCR⟧ or ⟦?⟧, and text on pages whose status is
review or ocr, is flagged "uncertain": check it before quoting. Text marked ⟦TRANSCRIBED⟧ was typed from
the page image (Quran verses as letters only) and is noted as such in the citation.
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
VAULT_FILES = ("catalog.json", "chunks.jsonl", "vault.db", "vault.py", "vault_mcp.py", "START-HERE.md", "AGENTS.md", "CLAUDE.md",
               "AI-INSTRUCTIONS.md", "CASE-ANALYSIS.md", "VAULT-GUIDE.pdf")
UNCERTAIN_STATUS = ("review", "ocr")
UNCERTAIN_MARKERS = ("⟦OCR⟧", "⟦?⟧")  # ⟦TRANSCRIBED⟧ text was typed from the page image: noted, not uncertain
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
            "uncertain": any(m in UNCERTAIN_MARKERS for m in markers) or any(s in UNCERTAIN_STATUS for s in statuses),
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
        why = [f"page status {s}" for s in c["page_status"] if s in UNCERTAIN_STATUS] + [
            m for m in c["markers"] if m in UNCERTAIN_MARKERS]
        text += f" — UNCERTAIN ({', '.join(why)}): check the page image before quoting"
    elif "⟦TRANSCRIBED⟧" in c["markers"]:
        text += " — TRANSCRIBED: typed from the page image (Quran verses letters only, without harakat)"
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

COMMENT = re.compile(r"<!--.*?-->", re.S)
WORD_CHAR = re.compile(r"[^\W_]")


def has_words(text: str) -> bool:
    """At least 3 letters or digits once markers, footnote marks and comments are left out: a lone bullet
    «•», a stray letter «ه» or digit «1» left by the page layout is not a passage worth searching or citing
    (it stays in the book's Markdown)."""
    return len(WORD_CHAR.findall(COMMENT.sub("", FOOTNOTE_REF.sub("", MARKER.sub("", text))))) >= 3


def passages(book: Book):
    """(kind, first line, last line, section, text) for every heading and block, in book order; blocks
    without words (has_words) are left out."""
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
        if not has_words(text):
            continue
        section = book.sections.get(b.get("section_id")) or book.section_at(a)
        items.append((b["kind"], a, z, section, text, b["id"]))
    items.sort(key=lambda x: (x[1], x[0] != "heading"))
    return join_labels(book, items)


LABEL_WORDS = {"التعليق", "الشرح", "النص", "نص المادة", "المصدر", "الحكم", "التحليل", "الخلاصة"}
JOINABLE = {"paragraph", "list", "quote", "table"}


def is_label(text: str) -> bool:
    """A short line that only announces the paragraph after it: «الشرح:», «سلطة المحكمة التقديرية في
    هذه المادة:», «التعليق»."""
    body = re.sub(r"[*_\\]", "", text).strip()
    if "\n" in body or len(body) > 60:
        return False
    return body.endswith((":", "：")) or body.rstrip(" .:") in LABEL_WORDS


def join_labels(book: Book, items: list) -> list:
    """A label paragraph and the block after it in the same section become one passage (lines of the
    label through the end of that block, word for word), so a search result carries its content."""
    out, i = [], 0
    while i < len(items):
        item = items[i]
        nxt = items[i + 1] if i + 1 < len(items) else None
        if (item[0] == "paragraph" and nxt and nxt[0] in JOINABLE and is_label(item[4])
                and (item[3] or {}).get("id") == (nxt[3] or {}).get("id")):
            a, z = item[1], nxt[2]
            text = clean("\n".join(book.lines[a - 1:z])).strip()
            out.append((nxt[0], a, z, item[3], text, item[5]))
            i += 2
            continue
        out.append(item)
        i += 1
    return out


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
           kinds: set[str] | None = None, spans: dict[str, set] | None = None) -> list[dict]:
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
            if spans is not None and (first, last) not in spans.get(book.folder, ()):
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


# ---------------------------------------------------------------- database (vault.db)

DB_NAME = "vault.db"
DB_SCHEMA = 4  # raise when the tables or what goes in them change: every book is written again

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS books (
    book_id INTEGER PRIMARY KEY, folder TEXT UNIQUE NOT NULL, title TEXT, title_en TEXT, kind TEXT,
    source_file TEXT, source_sha256 TEXT, pages INTEGER, sections INTEGER, footnotes INTEGER,
    markdown TEXT, structure TEXT, markdown_sha256 TEXT, fingerprint TEXT);
CREATE TABLE IF NOT EXISTS sections (
    book_id INTEGER NOT NULL, section_id TEXT NOT NULL, parent_id TEXT, level INTEGER, title TEXT,
    title_norm TEXT, path TEXT, first_line INTEGER, last_line INTEGER, pdf_first INTEGER, pdf_last INTEGER,
    citation TEXT, PRIMARY KEY (book_id, section_id));
CREATE TABLE IF NOT EXISTS pages (
    book_id INTEGER NOT NULL, pdf_page INTEGER NOT NULL, printed_label TEXT, status TEXT,
    first_line INTEGER, last_line INTEGER, PRIMARY KEY (book_id, pdf_page));
CREATE TABLE IF NOT EXISTS passages (
    passage_id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL, block_id TEXT, kind TEXT, section_id TEXT,
    section_path TEXT, first_line INTEGER, last_line INTEGER, pdf_first INTEGER, pdf_last INTEGER,
    printed_first TEXT, printed_last TEXT, page_status TEXT, markers TEXT, uncertain INTEGER, text TEXT,
    norm TEXT, citation TEXT);
CREATE INDEX IF NOT EXISTS passages_book ON passages (book_id, first_line);
CREATE TABLE IF NOT EXISTS articles (
    book_id INTEGER NOT NULL, passage_id INTEGER NOT NULL, article INTEGER NOT NULL, label TEXT,
    law TEXT, law_key TEXT, law_resolved TEXT, resolved_from TEXT, raw TEXT);
CREATE INDEX IF NOT EXISTS articles_number ON articles (article, law_resolved);
CREATE INDEX IF NOT EXISTS articles_passage ON articles (passage_id);
CREATE VIRTUAL TABLE IF NOT EXISTS passages_fts USING fts5(
    norm, content='passages', content_rowid='passage_id', tokenize='unicode61 remove_diacritics 0');
CREATE VIRTUAL TABLE IF NOT EXISTS passages_tri USING fts5(
    norm, content='passages', content_rowid='passage_id', tokenize='trigram');
CREATE VIEW IF NOT EXISTS v_passages AS
    SELECT p.passage_id, b.folder AS book, b.title, b.title_en, p.kind, p.block_id, p.section_path,
           p.pdf_first, p.pdf_last, p.printed_first, p.printed_last, p.first_line, p.last_line,
           p.uncertain, p.text, p.citation
    FROM passages p JOIN books b USING (book_id);
CREATE VIEW IF NOT EXISTS v_articles AS
    SELECT a.article, a.label, a.law, a.law_key, a.law_resolved, a.resolved_from, a.raw, b.folder AS book, b.title, p.passage_id, p.kind,
           p.pdf_first, p.first_line, p.last_line, p.uncertain, p.citation, p.text
    FROM articles a JOIN passages p USING (passage_id) JOIN books b ON b.book_id = a.book_id;
CREATE VIEW IF NOT EXISTS v_sections AS
    SELECT b.folder AS book, b.title, b.title_en, s.section_id, s.level, s.title AS section, s.path,
           s.pdf_first, s.pdf_last, s.first_line, s.last_line, s.citation
    FROM sections s JOIN books b USING (book_id);
"""

# -- article references («المادة (12) من نظام …»): read on lightly folded text that keeps brackets
LIGHT = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ـ": None, "‏": None,
                       "‎": None, **{d: str(i) for i, d in enumerate("٠١٢٣٤٥٦٧٨٩")},
                       **{d: str(i) for i, d in enumerate("۰۱۲۳۴۵۶۷۸۹")}, "﴾": "(", "﴿": ")",
                       **{chr(c): None for c in DIACRITICS}})
UNITS = {"الاول": 1, "الاولي": 1, "الحادي": 1, "الحاديه": 1, "الثاني": 2, "الثانيه": 2, "الثالث": 3,
         "الثالثه": 3, "الرابع": 4, "الرابعه": 4, "الخامس": 5, "الخامسه": 5, "السادس": 6, "السادسه": 6,
         "السابع": 7, "السابعه": 7, "الثامن": 8, "الثامنه": 8, "التاسع": 9, "التاسعه": 9, "العاشر": 10,
         "العاشره": 10}
TENS = {"العشرون": 20, "العشرين": 20, "الثلاثون": 30, "الثلاثين": 30, "الاربعون": 40, "الاربعين": 40,
        "الخمسون": 50, "الخمسين": 50, "الستون": 60, "الستين": 60, "السبعون": 70, "السبعين": 70,
        "الثمانون": 80, "الثمانين": 80, "التسعون": 90, "التسعين": 90}
HUNDREDS = {"الماىه": 100, "المايه": 100, "المائه": 100, "المئه": 100, "المائتين": 200, "المايتين": 200,
            "المئتين": 200, "المائتان": 200, "الثلاثمائه": 300, "الثلاثمايه": 300, "الاربعمائه": 400,
            "الاربعمايه": 400, "الخمسمائه": 500, "الخمسمايه": 500, "الستمائه": 600, "الستمايه": 600,
            "السبعمائه": 700, "السبعمايه": 700, "الثمانمائه": 800, "الثمانمايه": 800, "التسعمائه": 900,
            "التسعمايه": 900, "الالف": 1000}
ARTICLE_WORD = re.compile(r"(?<![\w])(?:و|ف)?(?:ب|ل|ك)?(?:ال|ل)?(ماده|مواد)(?![\w])")
ORDINAL_WORD = r"(?:و?ال\w+|عشره|عشر|بعد)"
ITEM = re.compile(r"\s*(?:رقم\s*:?\s*)?(?:[()\[\]]{1,2}\s*([^()\[\]\n]{1,90}?)\s*[()\[\]]{1,2}"
                  r"|(\d{1,4}(?:\s*/\s*(?:\d{1,4}|[ء-ي](?!\w)))*)(?![\d\w])"
                  rf"|({ORDINAL_WORD}(?:\s+{ORDINAL_WORD}){{0,7}}))")
LIST_SEP = re.compile(r"\s*(?:،|,|-|–|و|او|الى|إلى)\s*")
LAW = re.compile(r"\s*(?:\S+\s+){0,4}?(?:من|في|ب)\s*((?:هذا|ذلك|هذه|تلك)\s+(?:النظام|القانون|اللائحه|الماده)"
                 r"|(?:ال)?(?:نظام|قانون|لائحه|دستور|مدونه|اتفاقيه|قواعد|ادله|مرسوم|امر|قرار|انظمه|لوائح)"
                 r"[^،.؛:\n()\[\]\"“”«»؟!]{0,80})")
LAW_STOP = re.compile(r"\s(?:الصادر|الصادره|وتاريخ|بتاريخ|رقم|المعدل|و?الماده|و?المواد|و?بالماده|حيث|التي|الذي|"
                      r"والتي|والذي|ان|علي|عن|مع|في|اذ|اذا|بان|سالف|السالف|المشار|انف|انفا|الا|اما|فقد|وقد|قد|"
                      r"لا|لم|كما|ثم|وهو|وهي|هو|هي|فان|لعام|عام|لسنه|سنه|ص|و?نصت|و?نص|و?نصها|نصه|ما|المتضمن|"
                      r"المتضمنه|الفقره|فقره|لاجل|بحقه|وتقابل|حاليا|وذلك|ذلك|بشان|المذكور|المذكوره|السابق|"
                      r"الملغي|قبل|بعد|تقرير|لتقرير|جاء|ينص|تنص|يقضي|تقضي|فيما|بما|بموجب|و?يقابلها|و?تقابلها|مثلا|انه|انها)"
                      r"(?=\s|$)")
SAME_LAW = re.compile(r"^\s*منه(?![\w])")


def ordinal_value(words: list[str]) -> int | None:
    """«الثالثه والاربعون بعد المائه» → 143 (words already lightly folded)."""
    total, seen, after = 0, False, False
    for word in words:
        w = word[1:] if word.startswith("و") and word[1:] in {**UNITS, **TENS, **HUNDREDS} else word
        if w == "بعد":
            after = True
            continue
        if w in ("عشر", "عشره") and seen:
            total += 10
        elif w in UNITS and not after:
            total += UNITS[w]
            seen = True
        elif w in TENS and not after:
            total += TENS[w]
            seen = True
        elif w in HUNDREDS:
            total += HUNDREDS[w]
            seen = True
        else:
            return None
    return total or None


def _numbers(content: str) -> list[tuple[int, str]]:
    """The article numbers in a bracket or after the word: «41-40-39», «14/30», «السابعه والستين»."""
    content = content.strip()
    one = r"\d{1,4}(?:\s*/\s*(?:\d{1,4}|[ء-ي](?!\w)))*"  # 12, 14/30, 1/8/ب
    if re.fullmatch(rf"{one}(?:\s*(?:[،,\-–».؛]|و|او)\s*{one})*", content):
        labels = [re.sub(r"\s+", "", m) for m in re.findall(one, content)]
        return [(int(label.split("/")[0]), label) for label in labels]
    value = ordinal_value(content.split())
    return [(value, content)] if value else []


def find_articles(text: str) -> list[dict]:
    """Article references in a passage: [{article, label, law, raw}]. `law` is as written («نظام
    المعاملات المدنيه», «هذا النظام»), «منه» when the text says «منه» (the law named just before), or None."""
    t = re.sub(r"[ \t]+", " ", MARKER.sub(" ", FOOTNOTE_REF.sub("", text)).translate(LIGHT))
    found = []
    for m in ARTICLE_WORD.finditer(t):
        plural, pos, items = m.group(1) == "مواد", m.end(), []
        while True:
            item = ITEM.match(t, pos)
            if not item:
                break
            if item.group(3) is not None:  # words: only ordinals count
                words = item.group(3).split()
                value = None
                for n in range(len(words), 0, -1):  # longest run of words that reads as an ordinal
                    value = ordinal_value(words[:n])
                    if value:
                        words = words[:n]
                        break
                if not value:
                    break
                items.append((value, " ".join(words)))
                pos = item.start(3) + len(" ".join(words)) if t.startswith(" ".join(words), item.start(3)) \
                    else item.end()
            else:
                numbers = _numbers(item.group(1) if item.group(1) is not None else item.group(2))
                if not numbers:
                    break
                items += numbers
                pos = item.end()
            if not plural:
                more = re.match(r"\s*(?:و|او)\s*(?=[()\[\]])", t[pos:])  # «المادة (502) و(547)»
                if not more:
                    break
                pos += more.end()
                continue
            sep = LIST_SEP.match(t, pos)
            if not sep or not ITEM.match(t, sep.end()):
                break
            pos = sep.end()
        if not items:
            continue
        rest = t[pos:pos + 140]
        law = None
        if SAME_LAW.match(rest):
            law = "منه"
        else:
            lm = LAW.match(rest)
            if lm:
                name = lm.group(1).strip()
                this = re.match(r"(?:هذا|ذلك|هذه|تلك)\s+\S+", name)  # «من ذلك النظام»: keep as written
                law = this.group(0) if this else law_name(LAW_STOP.split(" " + name + " ")[0])
        raw = t[m.start():pos].strip()
        for value, label in items:
            if 0 < value < 5000:
                found.append({"article": value, "label": label, "law": law, "raw": raw})
    return found


NAME_LINKS = {"امام", "ديوان", "مجلس", "شوري", "هيئه", "هييه"}  # words inside law names that lack «ال»
NAME_STOPS = {"الي", "التي", "الذي", "الا", "الان", "المورخ", "المؤرخ", "المذكور", "المذكوره", "المشار", "السالف",
              "الصادر", "الصادره", "المعدل", "المعدله", "الاتي", "الاسباب"}


def law_name(text: str) -> str | None:
    """A law's name from the words after «من»: the head word («نظام», «القانون», «اللائحه التنفيذيه …»)
    and the words that belong to the name, which (after the first) start with «ال», «وال», «لل» or «ل…»
    («لنظام»), or are linking nouns («امام ديوان»); the first word may also be a construct noun or a
    number (Algerian «القانون 90 10»). It stops at the first word that is not part of a name."""
    words = text.split()
    if not words:
        return None
    out = [words[0]]
    for i, w in enumerate(words[1:8], 1):
        if w in NAME_STOPS:
            break
        definite = re.match(r"(?:و?ال|لل|ل(?=نظام|قانون|لايحه|لائحه))\w", w)
        number = re.fullmatch(r"\d{1,4}", w) and (i == 1 or out[-1].isdigit())
        # after a word without «ال» (the head «نظام», or «مكافحه» in «نظام مكافحه غسل الاموال») comes its
        # construct partner, which may lack «ال» too, but is not a particle-prefixed word («ونصها»)
        construct = (not re.match(r"(?:و?ال|لل)", out[-1]) and not out[-1].isdigit()
                     and not re.match(r"[وفبكل]", w) and not w.isdigit())
        if definite or w in NAME_LINKS or number or construct:
            out.append(w)
        else:
            break
    return " ".join(out)


def law_key(law: str | None) -> str | None:
    if not law:
        return None
    key = normalize(law)
    return re.sub(r"\s+(?:السعودي|السعوديه|الجديد|الحالي)$", "", key) or None


GENERIC_LAWS = {"هذا النظام", "ذلك النظام", "هذه اللايحه", "تلك اللايحه", "هذا القانون", "ذلك القانون", "النظام",
                "القانون", "اللايحه", "نظام", "قانون", "لايحه", "منه", "هذه الماده", "تلك الماده", "هذا الماده"}
LAW_IN_TITLE = re.compile(r"(?:ال)?(?:نظام|قانون|لائحه|اللائحه التنفيذيه ل(?:ل|)نظام)\s+[^،.؛:\n()\[\]\"“”«»؟!›]{2,80}")


def law_in(text: str) -> str | None:
    """The first law named in a heading or title: «… في نظام المعاملات المدنية السعودي» → its key."""
    m = LAW_IN_TITLE.search(text.translate(LIGHT))
    if not m:
        return None
    key = law_key(law_name(LAW_STOP.split(" " + m.group(0).strip() + " ")[0]))
    return key if key and key not in GENERIC_LAWS else None


def resolve_law(ref: dict, path: list[str], title: str) -> tuple[str | None, str | None]:
    """(law key, where it came from): the law the text names; for «هذا النظام», «منه» or no name, the
    law named in the nearest section heading, else in the book's title (marked so)."""
    key = law_key(ref["law"])
    if key and key not in GENERIC_LAWS:
        return key, "text"
    for heading in reversed(path):
        found = law_in(heading)
        if found:
            return found, "section heading"
    found = law_in(title)
    return (found, "book title") if found else (None, None)


def _book_fingerprint(book: Book) -> str:
    digest = sha256(f"schema {DB_SCHEMA}\n".encode())
    digest.update(book.markdown_path.read_bytes())
    digest.update(book.structure_path.read_bytes())
    digest.update(json.dumps(book.entry, sort_keys=True, ensure_ascii=False).encode())
    return digest.hexdigest()


def db_path(vault: Vault) -> Path:
    return vault.root / DB_NAME


def open_db(vault: Vault, *, write: bool = False):
    import sqlite3
    path = db_path(vault)
    if write:
        con = sqlite3.connect(path)
        con.execute("PRAGMA journal_mode=DELETE")
        con.executescript(SCHEMA_SQL)
        return con
    if not path.is_file():
        raise VaultError(f"{path.name} not found: build it with `vault.py db`")
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)


def _write_book(con, book: Book, book_id: int) -> int:
    data = book.data
    con.execute("INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        book_id, book.folder, book.title, book.title_en, book.entry.get("kind"),
        book.entry.get("source_file") or data["document"]["source"].get("file_name"),
        book.entry.get("source_sha256"), book.entry.get("pages"), book.entry.get("sections"),
        book.entry.get("footnotes"), book.markdown_file, book.entry["structure"], data["markdown"]["sha256"],
        _book_fingerprint(book)))
    for s in data.get("sections", []):
        c = book.citation(*s["markdown_lines"], section=s, text="")
        title = plain_title(s.get("title"))
        con.execute("INSERT INTO sections VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            book_id, s["id"], s.get("parent_id"), s["level"], title, normalize(title), " › ".join(c["section_path"]),
            *s["markdown_lines"], *(c["pdf_pages"] or (None, None)), c["text"]))
    for p in data.get("pages", []):
        lines = p.get("markdown_lines") or (None, None)
        con.execute("INSERT INTO pages VALUES (?,?,?,?,?,?)", (book_id, p["pdf_page"], p.get("printed_label"),
                                                              p.get("status"), *lines))
    count = 0
    for item in passages(book):
        kind, first, last, section, text = item[:5]
        if not text.strip():
            continue
        c = book.citation(first, last, section=section, text=text)
        pdf = c["pdf_pages"] or (None, None)
        printed = c["printed_pages"] or (None, None)
        cur = con.execute("INSERT INTO passages (book_id, block_id, kind, section_id, section_path, first_line,"
                          " last_line, pdf_first, pdf_last, printed_first, printed_last, page_status, markers,"
                          " uncertain, text, norm, citation) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                              book_id, item[5] if len(item) > 5 else None, kind, c["section_id"],
                              PATH_SEP.join(c["section_path"]), first, last, *pdf, *printed,
                              ",".join(c["page_status"]), ",".join(c["markers"]), int(c["uncertain"]),
                              text, normalize(text), c["text"]))
        count += 1
        for ref in find_articles(text):
            resolved, source = resolve_law(ref, c["section_path"][:-1] if kind == "heading" else c["section_path"],
                                           book.title)
            con.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?)", (
                book_id, cur.lastrowid, ref["article"], ref["label"], ref["law"], law_key(ref["law"]), resolved,
                source, ref["raw"]))
    return count


PATH_SEP = " › "
CITATION_COLUMNS = ("b.folder, b.title, b.title_en, b.markdown, p.section_id, p.section_path, p.pdf_first, p.pdf_last,"
                    " p.printed_first, p.printed_last, p.first_line, p.last_line, p.page_status, p.markers,"
                    " p.uncertain, p.citation")


def row_citation(row) -> dict:
    """The citation dict (as Book.citation gives it) from the CITATION_COLUMNS of a passages row."""
    (book, title, title_en, md, section_id, path, pdf_a, pdf_b, pr_a, pr_b, first, last, statuses, markers,
     uncertain, text) = row
    return {"book": book, "title": title, "title_en": title_en, "section_id": section_id,
            "section_path": path.split(PATH_SEP) if path else [],
            "pdf_pages": [pdf_a, pdf_b] if pdf_a is not None else None,
            "printed_pages": [pr_a, pr_b] if pr_a is not None else None, "markdown_file": md,
            "markdown_lines": [first, last], "page_status": statuses.split(",") if statuses else [],
            "markers": markers.split(",") if markers else [], "uncertain": bool(uncertain), "text": text}


def build_db(vault: Vault, only: list[Book] | None = None, *, everything: bool = False) -> dict:
    """Write or update vault.db: one row per book, section, page and passage (with its citation),
    full-text indexes and the article references. Books whose files did not change are kept.
    A database with an older layout (DB_SCHEMA), or one that cannot be read, is written anew."""
    import sqlite3
    path = db_path(vault)
    if path.is_file():
        try:
            old = sqlite3.connect(path)
            try:
                schema = old.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            finally:
                old.close()
        except sqlite3.Error:
            schema = None
        if not schema or schema[0] != str(DB_SCHEMA):
            path.unlink()
    con = open_db(vault, write=True)
    try:
        stored = {row[1]: (row[0], row[2]) for row in con.execute("SELECT book_id, folder, fingerprint FROM books")}
        schema = dict(con.execute("SELECT key, value FROM meta")).get("schema")
        everything = everything or schema != str(DB_SCHEMA)
        wanted = {b.folder for b in vault.books}
        changed, kept, removed = [], [], []
        with con:
            for folder, (book_id, _) in stored.items():
                if folder not in wanted or everything:
                    for table in ("articles", "passages", "pages", "sections", "books"):
                        con.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))
                    if folder not in wanted:
                        removed.append(folder)
            stored = {} if everything else {f: v for f, v in stored.items() if f in wanted}
            next_id = max((v[0] for v in stored.values()), default=0) + 1
            for book in vault.books:
                if only is not None and book.folder not in {b.folder for b in only} and book.folder in stored:
                    kept.append(book.folder)
                    continue
                old = stored.get(book.folder)
                if old and old[1] == _book_fingerprint(book):
                    kept.append(book.folder)
                    continue
                if old:
                    book_id = old[0]
                    for table in ("articles", "passages", "pages", "sections", "books"):
                        con.execute(f"DELETE FROM {table} WHERE book_id = ?", (book_id,))
                else:
                    book_id, next_id = next_id, next_id + 1
                _write_book(con, book, book_id)
                changed.append(book.folder)
            if changed or removed or everything:
                con.execute("INSERT INTO passages_fts(passages_fts) VALUES ('rebuild')")
                con.execute("INSERT INTO passages_tri(passages_tri) VALUES ('rebuild')")
            con.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(DB_SCHEMA),))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('normalize', ?)",
                        ("vault.py normalize(): no diacritics or tatweel; أ إ آ ٱ → ا, ى → ي, ة → ه, ؤ → و, ئ → ي;"
                         " punctuation → space; lower case",))
        if changed or removed:
            con.execute("VACUUM")
        counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                  for t in ("books", "sections", "pages", "passages", "articles")}
    finally:
        con.close()
    return {"file": str(db_path(vault)), "written": changed, "kept": len(kept), "removed": removed, **counts}


def db_problems(vault: Vault) -> list[str]:
    """vault.db must hold exactly the vault's books, each written from its current files."""
    path = db_path(vault)
    if not path.is_file():
        return [f"{DB_NAME}: missing from the vault (run `vault.py db`)"]
    try:
        con = open_db(vault)
        try:
            stored = dict(con.execute("SELECT folder, fingerprint FROM books"))
            schema = dict(con.execute("SELECT key, value FROM meta")).get("schema")
        finally:
            con.close()
    except Exception as exc:  # noqa: BLE001  (a broken database is a problem to report, not a crash)
        return [f"{DB_NAME}: cannot be read ({exc}); run `vault.py db --all`"]
    problems = [] if schema == str(DB_SCHEMA) else [f"{DB_NAME}: old layout; run `vault.py db --all`"]
    for book in vault.books:
        if book.folder not in stored:
            problems.append(f"{DB_NAME}: {book.folder} is not in it (run `vault.py db`)")
        elif stored[book.folder] != _book_fingerprint(book):
            problems.append(f"{DB_NAME}: {book.folder} changed since it was written (run `vault.py db`)")
    problems += [f"{DB_NAME}: {f} is no longer in the vault (run `vault.py db`)"
                 for f in stored if f not in {b.folder for b in vault.books}]
    return problems


def db_fresh(vault: Vault) -> bool:
    """vault.db exists and is newer than catalog.json and every book's files (cheap; check() is exact)."""
    path = db_path(vault)
    if not path.is_file():
        return False
    built = path.stat().st_mtime
    files = [vault.root / "catalog.json"] + [f for b in vault.books for f in (b.markdown_path, b.structure_path)]
    return all(f.is_file() and f.stat().st_mtime <= built for f in files)


def db_search(vault: Vault, query: str, books: list[Book], *, any_word: bool = False, limit: int = 20,
              kinds: set[str] | None = None) -> list[dict]:
    """The same results as search(), found through vault.db's indexes (fast on large vaults)."""
    phrases, words = parse_query(query)
    if not phrases and not words:
        raise VaultError("empty query")
    con = open_db(vault)
    try:
        quote = lambda s: '"' + s.replace('"', '""') + '"'  # noqa: E731
        parts = [quote(t) for t in phrases if len(t) >= 3]  # a phrase must always appear
        if any_word:  # one of the words is enough: filter only when every word is indexable
            if words and all(len(w) >= 3 for w in words):
                parts.append("(" + " OR ".join(quote(w) for w in words) + ")")
        else:
            parts += [quote(w) for w in words if len(w) >= 3]
        match = " AND ".join(parts) or None
        sql = "SELECT p.passage_id FROM passages p JOIN books b USING (book_id) WHERE 1=1"
        params: list = []
        if match:
            sql += " AND p.passage_id IN (SELECT rowid FROM passages_tri WHERE passages_tri MATCH ?)"
            params.append(match)
        folders = {b.folder for b in books}
        if len(folders) != len(vault.books):
            sql += f" AND b.folder IN ({','.join('?' * len(folders))})"
            params += sorted(folders)
        ids = {r[0] for r in con.execute(sql, params)}
        rows = con.execute(f"SELECT b.folder, p.first_line, p.last_line, p.block_id FROM passages p JOIN books b"
                           f" USING (book_id) WHERE p.passage_id IN ({','.join('?' * len(ids))})", sorted(ids)) \
            if ids else []
        wanted = {(f, a, z) for f, a, z, _ in rows}
    finally:
        con.close()
    by_folder = {}
    for folder, first, last in wanted:
        by_folder.setdefault(folder, set()).add((first, last))
    chosen = [b for b in books if b.folder in by_folder]
    return [h for h in search(vault, query, chosen, any_word=any_word, limit=0, kinds=kinds,
                              spans=by_folder)][:limit or None]


RETRIEVALS = ("exact", "keyword")


def keyword_search(vault: Vault, query: str, books: list[Book], *, limit: int = 20,
                   kinds: set[str] | None = None) -> list[dict]:
    """Fast keyword retrieval, no models: SQLite FTS5 over vault.db, ranked by BM25. A passage needs
    any of the words (whole words first; parts of words if nothing matches); "quoted" or «…» text
    must appear as a phrase. Hits have the same shape as search(); score is the BM25 rank (higher is
    better). Use it to find candidates quickly, then read each passage before quoting it."""
    phrases, words = parse_query(query)
    if not phrases and not words:
        raise VaultError("empty query")
    quote = lambda t: '"' + t.replace('"', '""') + '"'  # noqa: E731
    con = open_db(vault)
    try:
        folders = sorted({b.folder for b in books})
        where, params = "", []
        if len(folders) != len(vault.books):
            where += f" AND b.folder IN ({','.join('?' * len(folders))})"
            params += folders
        if kinds:
            where += f" AND p.kind IN ({','.join('?' * len(kinds))})"
            params += sorted(kinds)
        rows = []
        for table, terms in (("passages_fts", [w for w in words]), ("passages_tri", [w for w in words if len(w) >= 3])):
            parts = [quote(t) for t in phrases if table == "passages_fts" or len(t) >= 3]
            match = " AND ".join(parts + (["(" + " OR ".join(quote(t) for t in terms) + ")"] if terms else []))
            if not match:
                continue
            rows = con.execute(
                f"SELECT bm25({table}) AS rank, p.kind, p.block_id, p.text, {CITATION_COLUMNS} FROM {table}"
                f" JOIN passages p ON p.passage_id = {table}.rowid JOIN books b USING (book_id)"
                f" WHERE {table} MATCH ?{where} ORDER BY rank LIMIT ?",
                [match, *params, limit or -1]).fetchall()
            if rows:
                break
    finally:
        con.close()
    return [{"score": round(-r[0], 3), "kind": r[1], "block_id": r[2], "snippet": snippet(r[3], phrases + words),
             "citation": row_citation(r[4:]), "retrieval": "keyword"} for r in rows]


def query_sql(vault: Vault, sql: str, limit: int = 200) -> dict:
    """Run one read-only SELECT on vault.db."""
    if not re.match(r"\s*(?:SELECT|WITH|PRAGMA\s+table_info|EXPLAIN)\b", sql, re.I):
        raise VaultError("only SELECT (or WITH …) queries are allowed; the vault is read-only")
    con = open_db(vault)
    try:
        cur = con.execute(sql)
        columns = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(limit + 1)
    except Exception as exc:  # noqa: BLE001
        raise VaultError(f"SQL error: {exc}") from None
    finally:
        con.close()
    return {"columns": columns, "rows": [list(r) for r in rows[:limit]], "truncated": len(rows) > limit}


# ---------------------------------------------------------------- legal index (articles, topics, related)

def article_number(text: str) -> int:
    """An article number from «76», «المادة 76», «المادة (76)» or «م 76» (Arabic-Indic digits too)."""
    digits = re.sub(r"\D", "", str(text).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")))
    if not digits:
        raise argparse.ArgumentTypeError(f"not an article number: {text!r} (give e.g. 76 or «المادة 76»)")
    return int(digits)


def articles(vault: Vault, *, article: int | None = None, law: str | None = None, books: list[Book] | None = None,
             limit: int = 50) -> dict:
    """Without `article`: the laws and how often their articles are cited. With it: every passage
    that cites that article (of laws matching `law`, a part of the law's name), with its citation."""
    con = open_db(vault)
    try:
        where, params = [], []
        if books is not None and len(books) != len(vault.books):
            where.append(f"b.folder IN ({','.join('?' * len(books))})")
            params += [b.folder for b in books]
        if law:
            where.append("a.law_resolved LIKE ?")
            params.append(f"%{normalize(law)}%")
        if article is None:
            sql = ("SELECT coalesce(a.law_resolved, '(law not named)'), count(*), count(DISTINCT a.article),"
                   " count(DISTINCT b.folder) FROM articles a JOIN books b USING (book_id)"
                   + (" WHERE " + " AND ".join(where) if where else "")
                   + " GROUP BY 1 ORDER BY 2 DESC LIMIT ?")
            rows = con.execute(sql, [*params, limit]).fetchall()
            return {"laws": [{"law": r[0], "references": r[1], "articles": r[2], "books": r[3]} for r in rows]}
        where.append("a.article = ?")
        params.append(article)
        sql = (f"SELECT DISTINCT a.label, coalesce(a.law_resolved || CASE WHEN a.resolved_from != 'text' THEN"
               f" ' (from the ' || a.resolved_from || ')' ELSE '' END, a.law), p.kind, p.text, {CITATION_COLUMNS}"
               " FROM articles a JOIN passages p USING (passage_id) JOIN books b ON b.book_id = a.book_id"
               " WHERE " + " AND ".join(where) + " ORDER BY b.book_id, p.first_line LIMIT ?")
        rows = con.execute(sql, [*params, limit]).fetchall()
    finally:
        con.close()
    return {"article": article, "law": law, "passages": [
        {"label": r[0], "law": r[1], "kind": r[2], "snippet": snippet(r[3], [normalize(r[0])]),
         "citation": row_citation(r[4:])} for r in rows]}


def topics(vault: Vault, query: str, books: list[Book] | None = None, limit: int = 50) -> list[dict]:
    """Sections whose heading holds every word of the query, in every book."""
    words = normalize(query).split()
    if not words:
        raise VaultError("empty query")
    con = open_db(vault)
    try:
        sql = ("SELECT b.folder, s.section_id, s.level, s.title, s.path, s.citation FROM sections s"
               " JOIN books b USING (book_id) WHERE " + " AND ".join("s.title_norm LIKE ?" for _ in words))
        params = [f"%{w}%" for w in words]
        if books is not None and len(books) != len(vault.books):
            sql += f" AND b.folder IN ({','.join('?' * len(books))})"
            params += [b.folder for b in books]
        rows = con.execute(sql + " ORDER BY b.book_id, s.first_line LIMIT ?", [*params, limit]).fetchall()
    finally:
        con.close()
    return [{"book": r[0], "section_id": r[1], "level": r[2], "title": r[3], "path": r[4], "citation": r[5]}
            for r in rows]


def related(vault: Vault, book: Book, *, block: str | None = None, line: int | None = None,
            limit: int = 20) -> dict:
    """Passages elsewhere in the vault that cite the same articles as one passage, then sections in
    other books whose heading matches this passage's section heading."""
    con = open_db(vault)
    try:
        if block:
            row = con.execute("SELECT p.passage_id, p.section_id FROM passages p JOIN books b USING (book_id)"
                              " WHERE b.folder = ? AND p.block_id = ?", (book.folder, block)).fetchone()
        else:
            row = con.execute("SELECT p.passage_id, p.section_id FROM passages p JOIN books b USING (book_id)"
                              " WHERE b.folder = ? AND p.first_line <= ? AND p.last_line >= ? AND p.kind != 'heading'"
                              " ORDER BY p.last_line - p.first_line LIMIT 1", (book.folder, line, line)).fetchone()
        if not row:
            raise VaultError(f"{book.folder}: no passage {'block ' + block if block else 'at line ' + str(line)}")
        pid, section_id = row
        refs = con.execute("SELECT DISTINCT article, law_resolved, label FROM articles WHERE passage_id = ?",
                           (pid,)).fetchall()
        same = []
        for number, key, label in refs:
            sql = (f"SELECT DISTINCT a.law_resolved, p.text, {CITATION_COLUMNS} FROM articles a"
                   " JOIN passages p USING (passage_id) JOIN books b ON b.book_id = a.book_id"
                   " WHERE a.article = ? AND p.passage_id != ?")
            params: list = [number, pid]
            if key:
                sql += " AND a.law_resolved = ?"
                params.append(key)
            for r in con.execute(sql + " LIMIT ?", [*params, limit]):
                same.append({"article": label, "law": r[0], "snippet": snippet(r[1], [normalize(label)]),
                             "citation": row_citation(r[2:])})
        heading = con.execute("SELECT title_norm FROM sections s JOIN books b USING (book_id)"
                              " WHERE b.folder = ? AND s.section_id = ?", (book.folder, section_id)).fetchone()
        near = []
        if heading and heading[0]:
            words = [w for w in heading[0].split() if len(w) > 2][:6]
            if words:
                near = [r for r in topics(vault, " ".join(words), limit=limit) if r["book"] != book.folder]
    finally:
        con.close()
    return {"articles": [{"article": r[2], "law": r[1]} for r in refs], "same_articles": same[:limit],
            "similar_sections": near}


# ---------------------------------------------------------------- browsing files (llms.txt, INDEX.md, README.md, parts/)

PART_BYTES = 60_000  # a part is about 10-15 thousand tokens: one read for an AI with file access only
PAGE_ANCHOR = re.compile(r'<a id="page-(\d+)"')
LAYOUT_ROOT = ("llms.txt", "INDEX.md", "index.json")
BOOK_FILES = ("README.md", "parts")


def part_spans(book: Book, limit: int = PART_BYTES) -> list[tuple[int, int]]:
    """Cut the book's Markdown into consecutive line ranges of at most `limit` bytes (one line longer
    than that stays whole), cutting before a top-level heading, else before a page anchor, else at a
    blank line, whichever is nearest the limit."""
    lines, data = book.lines[:book.total_lines], book.data
    heads = {s.get("heading_line") or s["markdown_lines"][0] for s in data.get("sections", []) if s["level"] <= 2}
    pages = {i for i, line in enumerate(lines, 1) if PAGE_ANCHOR.match(line)}
    spans, start, size = [], 1, 0
    for i, line in enumerate(lines, 1):
        size += len(line.encode("utf-8")) + 1
        if size <= limit or i == start:
            continue
        cut = None
        for kind in (heads, pages):  # the latest good place to cut in this part, not in its first quarter
            options = [n for n in kind if start + (i - start) // 4 < n <= i]
            if options:
                cut = max(options)
                break
        if cut is None:
            blanks = [n for n in range(i, start, -1) if not lines[n - 1].strip()]
            cut = blanks[0] + 1 if blanks else i
        spans.append((start, cut - 1))
        start = cut
        size = sum(len(l.encode("utf-8")) + 1 for l in lines[start - 1:i])
    spans.append((start, len(lines)))
    return [s for s in spans if s[0] <= s[1]]


def _md_link(path: str) -> str:
    return "<" + path + ">" if " " in path else path


def _book_card(book: Book, spans: list[tuple[int, int]], laws: list[tuple]) -> str:
    d = book.data
    src = d["document"]["source"]
    q = d.get("quality", {}).get("summary") or {}
    md = Path(book.markdown_file).name
    out = [f"# {book.title_en}", "", f"**«{book.title}»**", ""]
    if d["document"].get("authors"):
        out += [f"Authors: {', '.join(map(str, d['document']['authors']))}", ""]
    out += [f"- Source: `{src.get('file_name')}` ({src.get('kind')}"
            + (f", {src.get('page_count')} pages)" if src.get("page_count") else ")"),
            f"- Text: [{md}]({_md_link(md)}) — the whole book, word for word "
            f"({book.total_lines} lines); index: [structure.json](structure.json)",
            f"- Sections {q.get('sections', len(d.get('sections', [])))}, footnotes {q.get('footnotes', 0)}"]
    if q.get("status"):
        out.append("- Pages by reading status: " + ", ".join(f"{k} {v}" for k, v in q["status"].items())
                   + " (review, ocr and transcribed pages may hold reading errors: say so when quoting them)")
    out.append("- Part of the law-books vault: start at [START-HERE.md](../START-HERE.md); this folder "
               "works only together with the rest of the vault")
    out += ["", "## How to read this book with file tools", "",
            "The text is also cut into parts of about 10-15 thousand tokens, at headings or page breaks. "
            "Every part starts with a line saying which lines of the book it holds. Inside the text, "
            '`<a id="page-21" data-printed-page="19"></a>` marks where PDF page 21 (printed page 19) begins: '
            "cite the page of the nearest anchor above a passage. Quote the words exactly; leave out the "
            "anchors, `**` and backslashes.", "", "| Part | Book lines | PDF pages | Starts with |", "|---|---|---|---|"]
    for n, (a, z) in enumerate(spans, 1):
        pages = book.pages_between(a, z)
        pdf = f"{pages[0]['pdf_page']}-{pages[-1]['pdf_page']}" if pages else "-"
        section = book.section_at(a) or book.section_at(z)
        out.append(f"| [part-{n:03}](parts/part-{n:03}.md) | {a}-{z} | {pdf} | "
                   f"{plain_title(section.get('title')) if section else '-'} |".replace("|  |", "| - |"))
    out += ["", "## Contents", ""]
    shown = [s for s in d.get("sections", []) if s["level"] <= 3]
    top = min((s["level"] for s in shown), default=1)
    for s in shown:
        line = s.get("heading_line") or s["markdown_lines"][0]
        part = next((n for n, (a, z) in enumerate(spans, 1) if a <= line <= z), 1)
        page = book.page_at(line)
        out.append(f"{'  ' * (s['level'] - top)}- {plain_title(s.get('title'))} — line {line}"
                   + (f", PDF p. {page['pdf_page']}" if page else "") + f", [part-{part:03}](parts/part-{part:03}.md)")
    if laws:
        out += ["", "## Laws whose articles this book cites", "",
                "Found by `vault.py articles`; «from the book title / section heading» means the text said "
                "«هذا النظام» or gave no law name.", "", "| Law | References | Articles |", "|---|---|---|"]
        out += [f"| {law or '(law not named)'} | {refs} | {arts} |" for law, refs, arts in laws]
    return "\n".join(out) + "\n"


def _part_text(book: Book, n: int, count: int, a: int, z: int) -> str:
    pages = book.pages_between(a, z)
    where = f", PDF pp. {pages[0]['pdf_page']}-{pages[-1]['pdf_page']}" if pages else ""
    head = (f"<!-- Part {n} of {count} of «{book.title}» ({book.title_en}): lines {a}-{z} of "
            f"{Path(book.markdown_file).name}{where}. Line L of this part is line L+{a - 3} of the book. -->\n\n")
    return head + "\n".join(book.lines[a - 1:z]) + "\n"


def _write_if_changed(path: Path, text: str) -> bool:
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


def _laws_by_book(vault: Vault) -> dict[str, list[tuple]]:
    if not db_path(vault).is_file():
        return {}
    con = open_db(vault)
    try:
        rows = con.execute("SELECT b.folder, coalesce(a.law_resolved || CASE WHEN a.resolved_from != 'text' THEN"
                           " ' (from the ' || a.resolved_from || ')' ELSE '' END, NULL), count(*),"
                           " count(DISTINCT a.article) FROM articles a JOIN books b USING (book_id)"
                           " GROUP BY 1, 2 ORDER BY 1, 3 DESC").fetchall()
    finally:
        con.close()
    out: dict[str, list[tuple]] = {}
    for folder, law, refs, arts in rows:
        out.setdefault(folder, []).append((law, refs, arts))
    return {k: v[:15] for k, v in out.items()}


def build_layout(vault: Vault) -> dict:
    """Write the files an AI with file access only can browse: llms.txt and INDEX.md at the top, and
    for each book README.md (its card, parts and contents) and parts/part-NNN.md (its text in parts)."""
    laws, written, parts_total = _laws_by_book(vault), 0, 0
    rows = []
    for book in vault.books:
        folder = vault.root / book.folder
        spans = part_spans(book)
        parts_total += len(spans)
        wanted = {f"part-{n:03}.md": _part_text(book, n, len(spans), a, z) for n, (a, z) in enumerate(spans, 1)}
        for name, text in wanted.items():
            written += _write_if_changed(folder / "parts" / name, text)
        for old in (folder / "parts").glob("*"):
            if old.name not in wanted:
                old.unlink()
                written += 1
        written += _write_if_changed(folder / "README.md", _book_card(book, spans, laws.get(book.folder, [])))
        q = book.data.get("quality", {}).get("summary") or {}
        rows.append((book, len(spans), q))
    index = ["# Arabic law-books vault: index", "",
             "Every book here is converted word for word from its source, with an index of its sections, "
             "pages, paragraphs and footnotes. People: start at [START-HERE.md](START-HERE.md) (what must be copied "
             "together, how to check and use it). Agents: read [AGENTS.md](AGENTS.md) first. "
             "[AI-INSTRUCTIONS.md](AI-INSTRUCTIONS.md) has the full rules: how to "
             "quote and cite, and how to flag uncertain text. [CASE-ANALYSIS.md](CASE-ANALYSIS.md) is the "
             "method for analysing a legal case with these books.", "",
             "Ways in: `vault.py` (search, read, cite, articles, topics: `uv run vault.py --help`), `vault.db` "
             "(SQLite with full-text search; tables books, sections, pages, passages, articles), "
             "`vault_mcp.py` (the same as an MCP server), `index.json` (books, sections, article index), "
             "`chunks.jsonl` (passages with citations), or plain files: each book's `README.md`, then its `parts/`.", "",
             "| # | Book | Arabic title | Source | Pages | Sections | Parts | Page status |",
             "|---|---|---|---|---|---|---|---|"]
    for book, parts, q in rows:
        status = ", ".join(f"{k} {v}" for k, v in (q.get("status") or {}).items()) or "-"
        index.append(f"| {book.number} | [{book.title_en}]({_md_link(book.folder + '/README.md')}) | {book.title} "
                     f"| {book.entry.get('kind')} | {book.entry.get('pages') or '-'} | {book.entry.get('sections')} "
                     f"| {parts} | {status} |")
    llms = ["# Arabic law-books vault", "",
            "> Arabic law books converted word for word, each with an index of sections, pages, paragraphs and "
            "footnotes, for exact quotation with citations (book, section, PDF and printed page, Markdown lines).",
            "", "Rules: quote word for word, cite every quote, flag text marked ⟦OCR⟧, ⟦?⟧ or ⟦TRANSCRIBED⟧.", "",
            "## Start here", "",
            "- [START-HERE.md](START-HERE.md): for people: what to copy, how to check and use the vault",
            "- [AGENTS.md](AGENTS.md): the agent guide: rules, ways in (MCP, commands, SQL, files), SQL recipes",
            "- [AI-INSTRUCTIONS.md](AI-INSTRUCTIONS.md): how to search, quote and cite",
            "- [CASE-ANALYSIS.md](CASE-ANALYSIS.md): method for analysing a legal case with the vault",
            "- [INDEX.md](INDEX.md): every book with its status", "- [catalog.json](catalog.json): the same as JSON",
            "- [index.json](index.json): books, sections, parts and the article index in one JSON file",
            "", "## Books", ""]
    llms += [f"- [{b.title_en}]({_md_link(b.folder + '/README.md')}): «{b.title}», "
             f"{b.entry.get('kind')}{', ' + str(b.entry.get('pages')) + ' pages' if b.entry.get('pages') else ''}, "
             f"{parts} part(s)" for b, parts, _ in rows]
    llms += ["", "## Optional", "",
             "- [vault.db](vault.db): SQLite with full-text search (`uv run vault.py sql \"SELECT …\"`)",
             "- [chunks.jsonl](chunks.jsonl): passages with citations, for your own retrieval tools",
             "- [vault.py](vault.py): search / read / cite / articles / topics tool",
             "- [vault_mcp.py](vault_mcp.py): MCP server over the same tools"]
    written += _write_if_changed(vault.root / "INDEX.md", "\n".join(index) + "\n")
    written += _write_if_changed(vault.root / "llms.txt", "\n".join(llms) + "\n")
    written += _write_if_changed(vault.root / "index.json", json.dumps(json_index(vault), ensure_ascii=False,
                                                                        indent=1) + "\n")
    return {"books": len(rows), "parts": parts_total, "files_written": written}


def json_index(vault: Vault) -> dict:
    """index.json: one file an AI can load to find anything without SQL or tools: every book, its
    sections (id, level, title, PDF pages, Markdown lines, the part file that holds the heading) and,
    from vault.db, the article index (law → article → the passages citing it)."""
    books = []
    for book in vault.books:
        spans = part_spans(book)
        sections = []
        for s in book.data.get("sections", []):
            line = s.get("heading_line") or s["markdown_lines"][0]
            part = next((n for n, (a, z) in enumerate(spans, 1) if a <= line <= z), 1)
            pages = book.pages_between(*s["markdown_lines"])
            sections.append({"id": s["id"], "parent": s.get("parent_id"), "level": s["level"],
                             "title": plain_title(s.get("title")), "lines": s["markdown_lines"],
                             "pdf_pages": [pages[0]["pdf_page"], pages[-1]["pdf_page"]] if pages else None,
                             "part": f"parts/part-{part:03}.md"})
        q = book.data.get("quality", {}).get("summary") or {}
        books.append({"number": book.number, "folder": book.folder, "title": book.title, "title_en": book.title_en,
                      "kind": book.entry.get("kind"), "source_file": book.entry.get("source_file"),
                      "pages": book.entry.get("pages"), "page_status": q.get("status"),
                      "markdown": book.markdown_file, "structure": book.entry["structure"],
                      "readme": f"{book.folder}/README.md",
                      "parts": [{"file": f"{book.folder}/parts/part-{n:03}.md", "lines": [a, z]}
                                for n, (a, z) in enumerate(spans, 1)],
                      "sections": sections})
    laws: dict = {}
    if db_path(vault).is_file():
        con = open_db(vault)
        try:
            rows = con.execute("SELECT coalesce(a.law_resolved, '(law not named)'), a.resolved_from, a.article,"
                               " a.label, b.folder, p.first_line, p.last_line, p.pdf_first, p.uncertain"
                               " FROM articles a JOIN passages p USING (passage_id) JOIN books b ON b.book_id = a.book_id"
                               " ORDER BY 1, a.article, b.book_id, p.first_line").fetchall()
        finally:
            con.close()
        for law, source, number, label, folder, a, z, pdf, uncertain in rows:
            refs = laws.setdefault(law, {}).setdefault(str(number), [])
            ref = {"book": folder, "lines": [a, z], "pdf_page": pdf, "as_written": label}
            if source and source != "text":
                ref["law_from"] = source
            if uncertain:
                ref["uncertain"] = True
            if ref not in refs:
                refs.append(ref)
    return {"schema": "law-vault-index/1",
            "about": "Every book, its sections and parts, and the article index (law → article → passages). "
                     "Lines are the book's Markdown lines; read them, quote word for word and cite "
                     "(see AI-INSTRUCTIONS.md). law_from: the text did not name the law; it was taken from "
                     "the section heading or the book title.",
            "books": books, "articles": laws}


def layout_problems(vault: Vault) -> list[str]:
    """Each book's parts must be its Markdown, cut without loss or change."""
    problems = [f"{name}: missing from the vault (run `vault.py layout`)" for name in LAYOUT_ROOT
                if not (vault.root / name).is_file()]
    for book in vault.books:
        folder = vault.root / book.folder
        if not (folder / "README.md").is_file():
            problems.append(f"{book.folder}: README.md missing (run `vault.py layout`)")
        files = sorted((folder / "parts").glob("part-*.md"))
        spans = part_spans(book)
        if len(files) != len(spans) or any(f.name != f"part-{n:03}.md" for n, f in enumerate(files, 1)):
            problems.append(f"{book.folder}: parts/ does not match the book (run `vault.py layout`)")
            continue
        for n, (f, (a, z)) in enumerate(zip(files, spans), 1):
            if f.read_text(encoding="utf-8") != _part_text(book, n, len(spans), a, z):
                problems.append(f"{book.folder}: parts/{f.name} differs from the book's lines {a}-{z}")
                break
    return problems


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
                       if p.name not in (book.markdown_path.name, "structure.json", *BOOK_FILES))
        if extra:
            problems.append(f"{book.folder}: files that do not belong in the vault: {', '.join(extra)}")
    folders = {b.folder for b in vault.books}
    for p in sorted(vault.root.iterdir()):
        if p.name not in folders and p.name not in VAULT_FILES + LAYOUT_ROOT:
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
    if (vault.root / DB_NAME).is_file():  # a missing database is already reported above
        problems += db_problems(vault)
    problems += layout_problems(vault)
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
    p.add_argument("--scan", action="store_true", help="read the books instead of vault.db (same results, slower)")
    p.add_argument("--retrieval", choices=RETRIEVALS, default="exact",
                   help="exact (default): every word must appear, best first; keyword: fast BM25 ranking in "
                        "vault.db, any of the words, no models")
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
    p = command("db", "write or update vault.db (SQLite: books, sections, pages, passages, articles, full-text)")
    p.add_argument("--book", action="append", help="only this book (repeat for several); others are kept")
    p.add_argument("--all", action="store_true", help="write every book again")
    command("layout", "write llms.txt, INDEX.md and each book's README.md and parts/ (for AIs with file access only)")
    p = command("sql", "run one read-only SELECT on vault.db (tables: books, sections, pages, passages, articles;"
                       " views: v_passages, v_articles, v_sections)")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=200)
    p = command("articles", "article references: the laws cited, or every passage citing one article")
    p.add_argument("article", nargs="?", type=article_number,
                   help="the article number, e.g. 76 or «المادة 76» (omit: the list of laws)")
    p.add_argument("--law", help="part of the law's name, e.g. «المعاملات المدنية»")
    p.add_argument("--book", action="append")
    p.add_argument("--limit", type=int, default=50)
    p = command("topics", "sections whose heading holds these words, in every book")
    p.add_argument("query", nargs="+")
    p.add_argument("--book", action="append")
    p.add_argument("--limit", type=int, default=50)
    p = command("related", "passages elsewhere citing the same articles, and similar sections in other books")
    p.add_argument("book")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--block")
    g.add_argument("--line", type=int)
    p.add_argument("--limit", type=int, default=20)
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
            if args.retrieval == "keyword":
                hits = keyword_search(vault, " ".join(args.query), vault.select(args.book), limit=args.limit,
                                      kinds=set(args.kind) if args.kind else None)
            else:
                finder = search if args.scan or not db_fresh(vault) else db_search
                hits = finder(vault, " ".join(args.query), vault.select(args.book), any_word=args.any,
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
        elif args.command == "db":
            result = build_db(vault, vault.select(args.book) if args.book else None, everything=args.all)
            emit(args, result, f"{result['books']} books, {result['sections']} sections, {result['pages']} pages, "
                               f"{result['passages']} passages, {result['articles']} article references → "
                               f"{result['file']} (written {len(result['written'])}, unchanged {result['kept']}"
                               + (f", removed {len(result['removed'])}" if result["removed"] else "") + ")")
        elif args.command == "layout":
            result = build_layout(vault)
            emit(args, result, f"{result['books']} books in {result['parts']} parts; "
                               f"{result['files_written']} files written (llms.txt, INDEX.md, README.md, parts/)")
        elif args.command == "sql":
            result = query_sql(vault, args.query, args.limit)
            body = ["\t".join(result["columns"])] + ["\t".join("" if v is None else str(v) for v in r)
                                                    for r in result["rows"]]
            emit(args, result, "\n".join(body) + ("\n… (more rows: raise --limit)" if result["truncated"] else ""))
        elif args.command == "articles":
            result = articles(vault, article=args.article, law=args.law,
                              books=vault.select(args.book) if args.book else None, limit=args.limit)
            if args.article is None:
                text = "\n".join(f"{r['references']:>5} references, {r['articles']:>4} articles, {r['books']:>2} books"
                                 f"  {r['law']}" for r in result["laws"])
            else:
                text = "\n\n".join(f"{i}. [{h['label']}{' — ' + h['law'] if h['law'] else ''}] {h['snippet']}\n"
                                    f"   {h['citation']['text']}" for i, h in enumerate(result["passages"], 1)) \
                    or "no passage cites this article"
            emit(args, result, text or "no article references")
        elif args.command == "topics":
            rows = topics(vault, " ".join(args.query), vault.select(args.book) if args.book else None, args.limit)
            emit(args, rows, "\n".join(f"{r['book']} [{r['section_id']}]: {r['path']}\n   {r['citation']}"
                                       for r in rows) or "no section heading matches")
        elif args.command == "related":
            result = related(vault, vault.find(args.book), block=args.block, line=args.line, limit=args.limit)
            text = ["articles cited here: " + (", ".join(f"{a['article']} ({a['law'] or 'law not named'})"
                                                         for a in result["articles"]) or "none")]
            text += [f"- [{h['article']}] {h['snippet']}\n  {h['citation']['text']}" for h in result["same_articles"]]
            text += ["similar sections:"] + [f"- {r['book']}: {r['path']}\n  {r['citation']}"
                                             for r in result["similar_sections"]]
            emit(args, result, "\n".join(text))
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
