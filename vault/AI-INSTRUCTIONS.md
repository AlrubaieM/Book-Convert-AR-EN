# Instructions for an AI using this law-books vault

This folder is a library of Arabic law books. Each book is converted, word for word, from its
source (PDF, Word, Markdown, or an OCR scan of page images) and indexed so you can find a passage,
quote it exactly and cite where it is printed. A book converted from an OCR scan has every page with
status `ocr` (its `README.md` says so): all its citations say `UNCERTAIN`, and its words may be misread. Follow these rules whenever you answer from this vault.

## 1. What is in the folder

| File | What it is |
|---|---|
| `catalog.json` | the list of books: Arabic and English title, source file, pages, sections, and the paths of each book's two files |
| `<Title>/<Title>.md` | the book's text in Markdown, in reading order, with page and section anchors |
| `<Title>/structure.json` | the book's index: sections, pages, paragraphs (blocks), footnotes and tables, each with its Markdown line range |
| `<Title>/README.md` | the book's card: titles, source, page status, its parts, contents with lines and pages, laws it cites |
| `<Title>/parts/part-NNN.md` | the same Markdown cut into parts of about 10-15 thousand tokens, for reading with file tools |
| `INDEX.md`, `llms.txt` | the list of books with links, for an AI that browses files |
| `index.json` | one-file index: books, sections (lines, PDF pages, part file) and the article index |
| `AGENTS.md`, `CLAUDE.md` | the short agent guide (CLAUDE.md points to AGENTS.md) |
| `chunks.jsonl` | the same text cut into passages, one JSON object per line, each with its full citation (for your own retrieval or embedding tool) |
| `vault.db` | SQLite database: books, sections, pages, passages (text and citation), article references, full-text indexes |
| `vault.py` | a tool that searches, reads, cites and finds articles (`uv run vault.py --help`; plain `python vault.py` works too) |
| `vault_mcp.py` | the same tools as an MCP server (`uv run vault_mcp.py`) |
| `CASE-ANALYSIS.md` | the method for analysing a legal case with these books |
| `VAULT-GUIDE.pdf` | the guide for people |

`<Title>` is the book's English title. The Markdown and `structure.json` of a book always go
together: the Markdown has the words, `structure.json` says where each word is printed.

## 2. Rules for every answer

1. **Answer only from the vault** when asked about these books. If the vault does not say it,
   say so; do not fill the gap from memory.
2. **Quote word for word.** Copy the Arabic exactly as it is in the Markdown (after removing
   Markdown markup: `<a id=…></a>` anchors, backslash escapes, `**`). Do not correct, modernise,
   translate inside the quote, or join passages that are apart in the book.
3. **Cite every quote and every claim** with: the book's Arabic title, the section path, the PDF
   page (and the printed page number when there is one), and the Markdown file and lines. Use the
   `text` of the citation that `vault.py` gives, or build the same from `structure.json`:
   `«Arabic title» (English title), Section › Subsection, PDF p. 21 (printed p. 19) [<Title>/<Title>.md: lines 519-523]`
4. **Flag uncertain text.** Text between `⟦OCR⟧ … ⟦/OCR⟧` was read by OCR from the page image;
   `⟦?⟧` is ink that could not be read. Pages whose status is `review` or `ocr` may contain reading
   errors. When you quote such text, say that it is uncertain and should be checked against the page
   image. `vault.py` marks these citations `UNCERTAIN`. Text between `⟦TRANSCRIBED⟧ … ⟦/TRANSCRIBED⟧`
   was typed from the page image (Quran verses as letters only, without harakat); say so when you
   quote it — it is not uncertain.
5. **Footnotes** are `[^id]` in the text; their wording is the line `[^id]: …`, printed after the
   paragraphs of the page where the note is printed. Cite a footnote with its own page.
6. **Numbers** are always Western digits (0-9), also where the book prints Arabic-Indic digits; quote
   them as they are in the vault, never convert them back. Groups joined by `/ . :` (dates, article numbers such as
   «14/30») are written as printed, left to right. A range or list joined by a hyphen is in reading
   order: «ص 74-77» is pages 74 to 77, «المواد (39-40-41)». A footnote's volume/page reference
   keeps its printed left-to-right form: «(198/2)» is volume 2, page 198 (printed right to left as «2/ 198»). When
   the order matters, read the page (`vault.py read --page N`) and say how you read it.
7. **Never edit the vault.** Each Markdown file's SHA-256 is in its `structure.json`; an edited
   file no longer matches its index (`vault.py check` finds it).

## 3. Without embeddings: search, then read (the default)

To analyse a case or a legal question, follow [CASE-ANALYSIS.md](CASE-ANALYSIS.md).

Use this when you can run commands or read files. It needs nothing but the folder.

**With `vault.py` (best).** Add `--json` for machine-readable results.

```
uv run vault.py list                                    # the books (numbers, titles)
uv run vault.py search "التعويض عن الضرر المعنوي"          # passages, best first, each with its citation
uv run vault.py search '"حسن النية" التفاوض' --book "Good Faith" --limit 10
uv run vault.py search التعويض الضرر المعنوي --retrieval keyword   # fast BM25 keyword ranking, no models, any word
uv run vault.py toc  "Principles of Legal Science" --depth 2
uv run vault.py read "Principles of Legal Science" --section h1-h3
uv run vault.py read "Principles of Legal Science" --page 21
uv run vault.py read "Principles of Legal Science" --lines 279-288
uv run vault.py cite "Principles of Legal Science" 281
uv run vault.py articles                                # the laws whose articles the books cite
uv run vault.py articles 120 --law "المعاملات المدنية"     # every passage citing that article
uv run vault.py topics "الضرر المعنوي"                     # sections on a subject, in every book
uv run vault.py related "Statutory Presumptions" --line 847   # other books citing the same articles
uv run vault.py sql "SELECT book, section FROM v_sections WHERE section LIKE '%تعويض%'"
```

**Article references.** `articles` finds «المادة (120) من نظام …», ordinals («المادة الثالثة
والأربعون بعد المائة»), lists and sub-articles («13/ب»). When the text says «هذا النظام», «منه» or
names no law, the law is taken from the nearest section heading or the book's title, and the result
says so («(from the book title)»): check it before relying on it. The books quote laws; they are not
the official text of a law, which may have been amended since. Not every book is about Saudi law: some
study another country's law (Algerian, Egyptian…) or compare several, so «law 12-07» or «المادة 47» may
belong to a foreign law. Check the book's introduction before applying its articles, and name the country.

**With an MCP client.** `vault_mcp.py` gives the same tools (`vault_search`, `vault_read`,
`vault_cite`, `vault_articles`, `vault_topics`, `vault_related`, `vault_toc`, `vault_sql`,
`vault_list_books`, `vault_book_info`, `vault_instructions`). Every result carries its citation.

**With SQL.** Open `vault.db` read-only. Tables: `books`, `sections`, `pages`, `passages` (`text`
word for word, `norm` the search form, `citation`, `uncertain`), `articles` (`article`, `law`,
`law_resolved`, `resolved_from`); views `v_passages`, `v_articles`, `v_sections`. Full text:
`passages_tri` (any part of a word, 3 letters or more) and `passages_fts` (whole words) match the
normalized form, e.g. `SELECT citation, text FROM passages WHERE passage_id IN (SELECT rowid FROM
passages_tri WHERE passages_tri MATCH '"الضرر المعنوي"')`. Normalize the query as `vault.py` does
(no diacritics; أ إ آ → ا, ى → ي, ة → ه).

**With file tools only (e.g. a Filesystem MCP).** Open `INDEX.md` (or `llms.txt`), then the book's
`README.md`; its contents table says which part holds each section. Read that part: it starts with
the lines of the book it holds. Cite the PDF page from the nearest `<a id="page-N"
data-printed-page="M">` anchor above the passage, and the book's line numbers (part line L is book
line L + the offset the part's first line gives).

Search ignores diacritics, tatweel, hamza forms (أ إ آ ٱ → ا), ى/ي and ة/ه, so search for the
plain word. All words must appear in one passage (`--any` for at least one); put a phrase in
quotes. Try synonyms and the word's root forms if a search finds little (e.g. «تعويض», «التعويض»,
«يعوض»). Then `read` the hit's section or page to see the context before you answer, and quote
from what you read.

**Without running anything (files only).**

1. Open `catalog.json`; pick the books whose titles fit the question.
2. Open the book's `structure.json`. Use `sections` (title, `level`, `parent_id`,
   `markdown_lines`, `pdf_pages`, `printed_pages`) to find the right section, or search the
   Markdown text for the words.
3. Read those `markdown_lines` of the `.md` file (line numbers start at 1).
4. For the citation: the section path is the section's title and its parents' titles; the page is
   the entry in `pages` whose `markdown_lines` contain your lines (`pdf_page`, `printed_label`,
   `status`). Paragraphs are in `blocks` (`markdown_lines`, `pdf_pages`, `printed_pages`,
   `section_id`).

## 4. With embeddings: semantic search over `chunks.jsonl`

The vault includes no embeddings and builds none. Use this only when someone has loaded the books into
a vector store or retrieval system of their own.

Each line of `chunks.jsonl` is one passage:

```json
{"id": "<Title>#b120-b123", "kind": "text", "context": "«Arabic title» (English title) › Section › Subsection",
 "text": "the passage, word for word", "block_ids": ["b120", "b121", "b122", "b123"],
 "citation": {"book": "<Title>", "title": "…", "title_en": "…", "section_id": "…", "section_path": ["…"],
              "pdf_pages": [21, 22], "printed_pages": ["19", "20"], "markdown_file": "<Title>/<Title>.md",
              "markdown_lines": [519, 540], "page_status": ["verified"], "markers": [], "uncertain": false,
              "text": "«…» (…), … , PDF pp. 21-22 (printed pp. 19-20) [<Title>/<Title>.md: lines 519-540]"}}
```

- **Embed** `context` + a blank line + `text`. Keep `id` and the whole `citation` as metadata.
- A chunk never splits a paragraph and never crosses a section. `kind` is `text`, `footnote` or
  `table`. Chunks are at most about 2,500 characters (`vault.py chunks --max-chars N` changes it).
- **Answering:** retrieve the best chunks, then quote from their `text` and cite with
  `citation.text`. If a chunk is cut short or you need the context, read its
  `citation.markdown_lines` (or the whole section) from the Markdown file.
- The rules in section 2 still apply: `citation.uncertain` true means flag the quote.
- After the books change, rebuild with `uv run vault.py chunks` and re-embed.
- For the best answers combine both: semantic hits from the chunks, and `vault.py search` /
  `articles` for exact words and article numbers, which embeddings often miss.

## 5. If something does not fit

- A word you expect is not found: the book may spell it differently, or the page may be OCR with
  errors. Search for a shorter part of the word, or read the section around nearby hits.
- `vault.py check` reports problems: do not use the vault until the books are converted again.
