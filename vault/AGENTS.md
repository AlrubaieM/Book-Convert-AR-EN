# AGENTS.md: Arabic law-books vault

This folder is a read-only library of Arabic law books, converted word for word from their sources,
for AI agents that read, quote, cite and apply them (legal research and case analysis). This file is
the agent guide. The full rules are in [AI-INSTRUCTIONS.md](AI-INSTRUCTIONS.md) and the case method
is in [CASE-ANALYSIS.md](CASE-ANALYSIS.md). People, and anyone moving the vault to another workspace,
start at [START-HERE.md](START-HERE.md): it lists everything that must be copied together.

## Rules (always)

1. **Answer from the vault only** about these books; say so when the vault does not cover a point.
2. **Quote word for word**: copy the Arabic exactly; drop only Markdown markup (`<a id=…></a>`,
   `**`, backslash escapes). Never paraphrase inside quotation marks. Numbers are always Western
   digits (0-9), even where the book prints Arabic-Indic digits; quote them as the vault has them.
3. **Cite every quote and claim**: «Arabic title» (English title), section path, PDF page (printed
   page), Markdown file and lines. Every tool here returns this citation ready-made (`citation.text`).
4. **Flag uncertain text**: `⟦OCR⟧…⟦/OCR⟧` (read by OCR), `⟦?⟧` (unreadable), and pages with status
   `review` or `ocr`. Citations of such text say `UNCERTAIN`; tell the user to check the page image.
   `⟦TRANSCRIBED⟧…` text was typed from the page image (Quran verses as letters only): say so.
   A whole book can be OCR of a scan (its `README.md` lists only `ocr` pages): every quote from it is
   uncertain; prefer another book for the same point, and say so when you must quote it.
5. **The books are studies and commentaries, not the official text of any law.** An article quoted in
   a book may have been amended since; say so, and say the analysis is not legal advice.
   **Check each book's country**: most treat Saudi law, but some study another country's law (Algerian,
   Egyptian…) or compare several. Read the book's title, abstract or introduction (its `README.md` and
   first section) before applying one of its articles to a Saudi case, and name the country when you cite.
6. **Never edit anything here.** `uv run vault.py check` verifies every file against its hash.

## Ways in (pick what your environment allows)

| You can… | Use |
|---|---|
| call MCP tools | `vault_mcp.py` (read-only): `vault_search`, `vault_read`, `vault_cite`, `vault_articles`, `vault_topics`, `vault_related`, `vault_toc`, `vault_sql`, `vault_list_books`, `vault_book_info`, `vault_instructions` |
| run commands | `uv run vault.py --help` (or `python vault.py`): `list`, `search`, `read`, `cite`, `toc`, `articles`, `topics`, `related`, `sql`, `check`; add `--json` |
| search fast, no models | `search … --retrieval keyword` (MCP: `vault_search(retrieval="keyword")`): BM25 keyword ranking in `vault.db`, any of the words; the default `exact` needs all of them |
| run SQL | `vault.db` (SQLite, open read-only); recipes below |
| read files only | `index.json` (books, sections, parts, article index), `INDEX.md`, each book's `README.md`, then `parts/part-NNN.md` |
| load passages into your own retrieval | `chunks.jsonl` (one passage per line, with its citation) |

## Workflow for a question

1. Find: `search` for words (diacritics and hamza/ى/ة forms are ignored), `articles N --law "…"` for
   «المادة N من نظام …», `topics` for section headings on a subject.
2. Read: `read BOOK --section ID` or `--lines A-B` around each hit, with its footnotes, before quoting.
3. Compare: `related BOOK --block bNN` for other books citing the same article.
4. Answer with verbatim quotes and their citations; follow CASE-ANALYSIS.md for a case.

## Files

| File | What it is |
|---|---|
| `<Title>/<Title>.md` | the book's text in reading order; `<a id="page-N" data-printed-page="M">` starts PDF page N |
| `<Title>/structure.json` | the book's index: sections, pages, blocks (paragraphs, footnotes, tables), each with Markdown lines |
| `<Title>/README.md`, `<Title>/parts/` | the book's card and its text in parts of about 10-15k tokens |
| `catalog.json` | the books: titles, source files, paths |
| `index.json` | one-file index: books → sections (id, level, title, lines, PDF pages, part file); `articles`: law → article → citing passages |
| `vault.db` | SQLite: all of the above plus every passage with its citation and full-text indexes |
| `chunks.jsonl` | passages grouped by section, each with its citation |
| `llms.txt`, `INDEX.md` | the book list for browsing |

## SQL recipes (`vault.db`, read-only)

Tables: `books`, `sections`, `pages`, `passages` (`text` verbatim, `norm` normalized, `citation`,
`uncertain`, `first_line`, `last_line`, `pdf_first`), `articles` (`article`, `label`, `law`,
`law_resolved`, `resolved_from`); views `v_passages`, `v_articles`, `v_sections`. Full-text tables
`passages_tri` (any part of a word, 3+ letters) and `passages_fts` (whole words) index `norm`, so write
the query normalized: no diacritics; أ إ آ ٱ → ا, ى → ي, ة → ه, ؤ → و, ئ → ي.

```sql
-- passages containing a phrase, with citations
SELECT book, citation, text FROM v_passages
WHERE passage_id IN (SELECT rowid FROM passages_tri WHERE passages_tri MATCH '"الضرر المعنوي"') LIMIT 20;

-- every passage citing article 120 of the Civil Transactions Law
SELECT book, citation, text FROM v_articles
WHERE article = 120 AND law_resolved LIKE '%المعاملات المدنيه%';

-- sections whose heading mentions a subject
SELECT book, path, citation FROM v_sections WHERE section LIKE '%التعويض%';

-- how sure is a book's text: pages by status
SELECT b.title_en, p.status, count(*) FROM pages p JOIN books b USING (book_id) GROUP BY 1, 2;
```

`resolved_from` tells where a law name came from: `text` (named in the passage), `section heading`
or `book title` (the passage said «هذا النظام», «منه» or no name): check the latter before relying on it.
