# Instructions for an AI using this law-books vault

This folder is a library of Arabic law books. Each book is converted, word for word, from its
source (PDF, Word or Markdown) and indexed so you can find a passage, quote it exactly and cite
where it is printed. Follow these rules whenever you answer from this vault.

## 1. What is in the folder

| File | What it is |
|---|---|
| `catalog.json` | the list of books: Arabic and English title, source file, pages, sections, and the paths of each book's two files |
| `<Title>/<Title>.md` | the book's text in Markdown, in reading order, with page and section anchors |
| `<Title>/structure.json` | the book's index: sections, pages, paragraphs (blocks), footnotes and tables, each with its Markdown line range |
| `chunks.jsonl` | the same text cut into passages, one JSON object per line, each with its full citation (for embedding search) |
| `vault.py` | a tool that searches, reads and cites the books (`uv run vault.py --help`; plain `python vault.py` works too) |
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
   `⟦?⟧` is ink that could not be read; `⟦TRANSCRIBED⟧ … ⟦/TRANSCRIBED⟧` was typed from the page
   image. Pages whose status is `review`, `ocr` or `transcribed` may contain reading errors. When
   you quote such text, say that it is uncertain and should be checked against the page image.
   `vault.py` marks these citations `UNCERTAIN`.
5. **Footnotes** are `[^id]` in the text; their wording is the line `[^id]: …`, printed after the
   paragraphs of the page where the note is printed. Cite a footnote with its own page.
6. **Numbers** are Western digits. Groups joined by `/ . - :` (dates, article numbers) are written
   exactly as printed, left to right.
7. **Never edit the vault.** Each Markdown file's SHA-256 is in its `structure.json`; an edited
   file no longer matches its index (`vault.py check` finds it).

## 3. Without embeddings: search, then read (the default)

Use this when you can run commands or read files. It needs nothing but the folder.

**With `vault.py` (best).** Add `--json` for machine-readable results.

```
uv run vault.py list                                    # the books (numbers, titles)
uv run vault.py search "التعويض عن الضرر المعنوي"          # passages, best first, each with its citation
uv run vault.py search '"حسن النية" التفاوض' --book "Good Faith" --limit 10
uv run vault.py toc  "Principles of Legal Science" --depth 2
uv run vault.py read "Principles of Legal Science" --section h1-h3
uv run vault.py read "Principles of Legal Science" --page 21
uv run vault.py read "Principles of Legal Science" --lines 279-288
uv run vault.py cite "Principles of Legal Science" 281
```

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

Use this when the books are loaded into a vector store or retrieval system.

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

## 5. If something does not fit

- A word you expect is not found: the book may spell it differently, or the page may be OCR with
  errors. Search for a shorter part of the word, or read the section around nearby hits.
- `vault.py check` reports problems: do not use the vault until the books are converted again.
