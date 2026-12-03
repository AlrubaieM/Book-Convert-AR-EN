# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=2.3,<3", "fastembed>=0.7,<1", "numpy>=1.26"]
# ///
"""MCP server for the Arabic law-books vault: search, read, cite and find articles from any MCP client
(Claude Desktop, Claude Code, Cursor, VS Code, …). Read-only; it never changes the vault.

    uv run vault_mcp.py                      # stdio server for the vault folder this file is in
    uv run vault_mcp.py --vault "D:/Vault"   # another vault folder

Claude Desktop (claude_desktop_config.json) or any client that takes the same JSON:

    {"mcpServers": {"law-vault": {"command": "uv",
        "args": ["run", "--script", "C:/path/to/vault/vault_mcp.py"]}}}

Claude Code:  claude mcp add law-vault -- uv run --script "C:/path/to/vault/vault_mcp.py"

The tools are the same as `vault.py`'s commands (it is imported from this folder); every passage
they return carries its citation, and uncertain text (OCR, unreadable, transcribed) is flagged.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Annotated

from pydantic import Field
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # never leave __pycache__ in the vault


def _load_vault_module():
    spec = importlib.util.spec_from_file_location("vault", HERE / "vault.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V = _load_vault_module()
ROOT = Path(os.environ.get("LAW_VAULT_DIR") or HERE)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

INSTRUCTIONS = """Arabic law books, converted word for word, with an index of sections, pages, paragraphs and
footnotes. Rules: answer only from the vault when asked about these books; quote word for word (the
`text` the tools return); cite every quote and claim with the `citation.text` the tool gives (book,
section, PDF page and printed page, Markdown lines); when `citation.uncertain` is true, say the text
may hold reading errors and should be checked against the page image. Start with vault_search (or
vault_articles for «المادة N من نظام …», vault_topics for a subject), then vault_read the section or
lines around a hit before quoting. vault_instructions returns the full rules and the case-analysis method."""

mcp = MCPServer("law-vault", instructions=INSTRUCTIONS)


def vault():
    try:
        return V.Vault(ROOT)
    except V.VaultError as exc:
        raise ToolError(str(exc)) from None


def _call(fn, *args, **kwargs):
    """vault.py errors become messages that tell the model what to do next."""
    try:
        return fn(*args, **kwargs)
    except V.VaultError as exc:
        raise ToolError(f"{exc}. Use vault_list_books for book names, vault_toc for section ids.") from None


BookName = Annotated[str, Field(description="Book: its English title, Arabic title, folder name, a unique part of "
                                            "one of these, or its number from vault_list_books")]
Books = Annotated[list[str] | None, Field(description="Only these books (names as for `book`); omit for all")]


@mcp.tool(annotations=READ_ONLY)
def vault_list_books() -> list[dict]:
    """List the books in the vault: number, English and Arabic title, kind, pages, sections, footnotes."""
    return [{"number": b.number, "title_en": b.title_en, "title": b.title, "folder": b.folder,
             "kind": b.entry.get("kind"), "pages": b.entry.get("pages"), "sections": b.entry.get("sections"),
             "footnotes": b.entry.get("footnotes")} for b in vault().books]


@mcp.tool(annotations=READ_ONLY)
def vault_book_info(book: BookName) -> dict:
    """One book: source file, pages by reading status (verified, unchecked, review, ocr …), what each
    status means, and the laws whose articles it cites."""
    v = vault()
    b = _call(v.find, book)
    d = b.data
    laws = V._laws_by_book(v).get(b.folder, []) if V.db_path(v).is_file() else []
    return {"title_en": b.title_en, "title": b.title, "folder": b.folder, "authors": d["document"].get("authors"),
            "source": d["document"]["source"], "markdown": b.markdown_file,
            "quality": (d.get("quality") or {}).get("summary"), "how_to_read": (d.get("quality") or {}).get("how_to_read"),
            "laws_cited": [{"law": law or "(law not named)", "references": r, "articles": a} for law, r, a in laws]}


@mcp.tool(annotations=READ_ONLY)
def vault_toc(book: BookName,
              depth: Annotated[int, Field(ge=0, le=9, description="Deepest heading level (0: all)")] = 0) -> list[dict]:
    """A book's table of contents: section id, level, title, PDF pages and Markdown lines (use the id with vault_read)."""
    b = _call(vault().find, book)
    rows = []
    for s in b.data.get("sections", []):
        if depth and s["level"] > depth:
            continue
        c = b.citation(*s["markdown_lines"], section=s, text="")
        rows.append({"id": s["id"], "level": s["level"], "title": V.plain_title(s.get("title")),
                     "pdf_pages": c["pdf_pages"], "markdown_lines": s["markdown_lines"]})
    return rows


@mcp.tool(annotations=READ_ONLY)
def vault_search(
        query: Annotated[str, Field(description='Arabic words (all must appear in one passage); "quoted words" or '
                                                '«…» must appear together. Diacritics, hamza forms, ى/ي and ة/ه are ignored.')],
        books: Books = None,
        any_word: Annotated[bool, Field(description="A passage needs only one of the words")] = False,
        kinds: Annotated[list[str] | None, Field(description="Only these passage kinds: heading, paragraph, "
                                                             "footnote, table, verse, list …")] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        offset: Annotated[int, Field(ge=0)] = 0) -> dict:
    """Find passages, best first. Each hit has a snippet and its full citation; read the passage with
    vault_read(book, lines=…) before quoting it."""
    v = vault()
    chosen = _call(v.select, books)
    finder = V.db_search if V.db_fresh(v) else V.search
    hits = _call(finder, v, query, chosen, any_word=any_word, limit=0, kinds=set(kinds) if kinds else None)
    page = hits[offset:offset + limit]
    return {"total": len(hits), "offset": offset, "returned": len(page),
            "has_more": offset + len(page) < len(hits), "hits": page}


@mcp.tool(annotations=READ_ONLY)
def vault_read(book: BookName,
               section: Annotated[str | None, Field(description="A section id from vault_toc")] = None,
               page: Annotated[str | None, Field(description="A PDF page or range, e.g. '21' or '21-23'")] = None,
               lines: Annotated[str | None, Field(description="Markdown lines, e.g. '279-288'")] = None,
               block: Annotated[str | None, Field(description="A block id, e.g. 'b120'")] = None,
               raw: Annotated[bool, Field(description="The exact Markdown (anchors, escapes) instead of clean text")] = False
               ) -> dict:
    """Read the exact text of a section, PDF page(s), Markdown line range or block (give exactly one),
    with its citation and the footnotes it refers to."""
    if sum(x is not None for x in (section, page, lines, block)) != 1:
        raise ToolError("give exactly one of section, page, lines or block")
    b = _call(vault().find, book)
    return _call(V.read, b, SimpleNamespace(section=section, page=page, lines=lines, block=block, raw=raw,
                                            no_footnotes=False))


@mcp.tool(annotations=READ_ONLY)
def vault_cite(book: BookName,
               lines: Annotated[str, Field(description="A Markdown line or range, e.g. '281' or '279-288'")]) -> dict:
    """The full citation for a Markdown line or line range: book, section path, PDF and printed page, lines, certainty."""
    b = _call(vault().find, book)
    first, last = _call(V.parse_range, lines)
    _call(b.check_range, first, last)
    return b.citation(first, last)


@mcp.tool(annotations=READ_ONLY)
def vault_articles(
        article: Annotated[int | None, Field(ge=1, description="The article number; omit to list the laws cited")] = None,
        law: Annotated[str | None, Field(description="Part of the law's name, e.g. 'المعاملات المدنية' or 'الإثبات'")] = None,
        books: Books = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 50) -> dict:
    """Article references («المادة (120) من نظام المعاملات المدنية»). Without `article`: the laws whose
    articles the books cite, with counts. With it: every passage citing that article (of laws matching
    `law`). A law marked «(from the book title)» or «(from the section heading)» was not named in the text."""
    v = vault()
    return _call(V.articles, v, article=article, law=law, books=_call(v.select, books) if books else None, limit=limit)


@mcp.tool(annotations=READ_ONLY)
def vault_topics(query: Annotated[str, Field(description="Words that must all be in a section heading")],
                 books: Books = None, limit: Annotated[int, Field(ge=1, le=200)] = 50) -> dict:
    """Sections on a subject in every book (headings holding all the words), with citations. Some books
    have few or no headings: when nothing is found, use vault_search."""
    v = vault()
    rows = _call(V.topics, v, query, _call(v.select, books) if books else None, limit)
    return {"count": len(rows), "sections": rows}


@mcp.tool(annotations=READ_ONLY)
def vault_related(book: BookName,
                  block: Annotated[str | None, Field(description="The passage's block id (from a search hit)")] = None,
                  line: Annotated[int | None, Field(ge=1, description="Or a Markdown line inside the passage")] = None,
                  limit: Annotated[int, Field(ge=1, le=100)] = 20) -> dict:
    """Passages elsewhere that cite the same articles as one passage, and sections in other books with a
    similar heading: for comparing what different books say."""
    if (block is None) == (line is None):
        raise ToolError("give exactly one of block or line")
    v = vault()
    return _call(V.related, v, _call(v.find, book), block=block, line=line, limit=limit)


@mcp.tool(annotations=READ_ONLY)
def vault_sql(query: Annotated[str, Field(description="One read-only SELECT on vault.db. Tables: books, sections, "
                                                      "pages, passages (text, norm, citation …), articles; views "
                                                      "v_passages, v_articles, v_sections; full-text: passages_fts, "
                                                      "passages_tri (MATCH on normalized text)")],
              limit: Annotated[int, Field(ge=1, le=1000)] = 200) -> dict:
    """Run one read-only SQL query on the vault database (for counts, lists and joins the other tools do not give)."""
    return _call(V.query_sql, vault(), query, limit)


_EMBED = None


def embedder():
    """vault_embed.py, loaded on first use (meaning search needs vectors.db and a local model)."""
    global _EMBED
    if _EMBED is None:
        spec = importlib.util.spec_from_file_location("vault_embed", HERE / "vault_embed.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _EMBED = module
    return _EMBED


@mcp.tool(annotations=READ_ONLY)
def vault_semantic_search(
        question: Annotated[str, Field(description="A question or description in Arabic or English; the words "
                                                   "need not appear in the books")],
        books: Books = None,
        mode: Annotated[str, Field(description="hybrid (meaning + words, best), semantic (meaning only) or words",
                                   pattern="^(hybrid|semantic|words)$")] = "hybrid",
        k: Annotated[int, Field(ge=1, le=30)] = 8) -> dict:
    """Find passages by meaning, also when they use other words than the question (needs vectors.db:
    `uv run vault_embed.py build`). Each hit is a chunk of whole paragraphs with its citation; read the
    cited lines with vault_read before quoting. Use vault_search for exact words and vault_articles for
    article numbers."""
    if not (ROOT / "vectors.db").is_file():
        raise ToolError("meaning search is not set up for this vault (no vectors.db): run "
                        "`uv run vault_embed.py build` in the vault folder, or use vault_search")
    e = embedder()
    try:
        hits = e.search(ROOT, question, mode=mode, books=books, k=k)
    except V.VaultError as exc:
        raise ToolError(str(exc)) from None
    return {"returned": len(hits), "hits": hits}


@mcp.tool(annotations=READ_ONLY)
def vault_instructions() -> dict:
    """The vault's full rules for quoting and citing (AI-INSTRUCTIONS.md) and the method for analysing a
    legal case with it (CASE-ANALYSIS.md)."""
    out = {}
    for name in ("AI-INSTRUCTIONS.md", "CASE-ANALYSIS.md"):
        path = ROOT / name
        out[name] = path.read_text(encoding="utf-8") if path.is_file() else None
    return out


def main(argv=None) -> None:
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", type=Path, help="the vault folder (default: this file's folder)")
    args = parser.parse_args(argv)
    if args.vault:
        ROOT = args.vault.resolve()
    if not (ROOT / "catalog.json").is_file():
        sys.exit(f"vault_mcp.py: no catalog.json in {ROOT}; give the vault folder with --vault")
    mcp.run("stdio")


if __name__ == "__main__":
    main()
