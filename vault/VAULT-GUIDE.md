# Law-Books Vault: Guide

This guide is for people. It explains what the vault folder holds, how to give it to any AI, and
how to find, read and cite a passage yourself, with or without an embedding (semantic) search.
The AI's own rules are in `AI-INSTRUCTIONS.md` in the same folder.

## 1. The vault folder

The vault is the folder `output` of the conversion project. Copy that whole folder wherever you
need it; nothing in it depends on the project.

| File | What it is | Needed for |
|---|---|---|
| `<Title>/<Title>.md` | one book's text, word for word, with page and section anchors | reading and quoting |
| `<Title>/structure.json` | the book's index: sections, pages, paragraphs, footnotes, each with its lines in the `.md` | finding and citing |
| `<Title>/README.md` | the book's card: source, page status, parts, contents, laws it cites | browsing |
| `<Title>/parts/` | the book's text cut into parts of about 10-15 thousand tokens | AIs that read files |
| `catalog.json`, `INDEX.md`, `llms.txt` | the list of all books (JSON, table, AI index) | choosing a book |
| `index.json` | books, sections, parts and the article index in one JSON file | AIs that read files |
| `AGENTS.md` (+ `CLAUDE.md`) | the guide AI agents read first: rules, ways in, SQL recipes | giving to the AI |
| `chunks.jsonl` | the books cut into passages, each with its citation | your own retrieval or embedding tool (optional) |
| `vault.db` | SQLite database of every passage, section, page and article reference, with full-text search | SQL and fast search |
| `vault.py` | search, read, cite and article tool | quick use, by you or an AI |
| `vault_mcp.py` | the same tools as an MCP server | AI apps that take MCP servers |
| `AI-INSTRUCTIONS.md` | the rules an AI must follow | giving to the AI |
| `CASE-ANALYSIS.md` | the method for analysing a legal case with the books | giving to the AI |
| `VAULT-GUIDE.pdf` | this guide | you |

Nothing else belongs in the vault. Page images, draft fixes and the run report stay in the
project (`work/support/`). Do not edit the books: each book's index holds the SHA-256 of its text,
and `vault.py check` reports any change.

## 2. Giving the vault to an AI

Whatever AI you use, it needs two things:

1. **The rules:** give it `AI-INSTRUCTIONS.md` first (paste it, attach it, or set it as the
   system or project instructions).
2. **The books**, in one of these ways:
   - **As an MCP server** (best), when the AI app takes MCP servers (Claude Desktop, Claude Code,
     Cursor, VS Code …): see section 6. The AI then searches, reads and cites through tools.
   - **The whole folder**, when the AI can open files or run commands (a coding assistant, a
     desktop app with file access, a local agent, a Filesystem MCP server). It then uses
     `vault.py`, or reads `INDEX.md`, a book's `README.md` and its `parts/`.
   - **Single books**, when the AI only takes uploads: attach the book's `.md` and its
     `structure.json` together, plus `catalog.json`.
   - **An embedding index**, when you have a retrieval system: load `chunks.jsonl` (section 5).

Ask the AI to quote word for word and to cite the book, section and page. A good answer looks like:

> «... the quoted Arabic sentence ...»
>
> «مبادئ علم القانون» (Principles of Legal Science), النظرية العامة للقانون › القانون وتطوره › القانون,
> PDF p. 7, [Principles of Legal Science/Principles of Legal Science.md: lines 279-288]

## 3. Reading the text

- `⟦OCR⟧ … ⟦/OCR⟧`: read by OCR from the page image. Likely right, but check before you rely on it.
- `⟦?⟧`: ink that could not be read.
- `⟦TRANSCRIBED⟧ … ⟦/TRANSCRIBED⟧`: typed from the page image (covers, calligraphy, Quran verses).
- `[^5-2]` is a footnote reference; the note itself is the line `[^5-2]: …`.
- Page status (in `structure.json` → `pages`): `verified` (OCR agrees with the text layer),
  `unchecked` (text layer, not compared), `review` (low agreement or unreadable ink), `ocr` (no
  usable text layer), `transcribed`, `blank`. Treat `review`, `ocr` and `transcribed` with care.
  A book converted from an OCR scan (an hOCR file) has only `ocr` pages: every citation from it says
  `UNCERTAIN`.
- Numbers are always Western digits (0-9), also where the book prints Arabic-Indic digits. Dates
  and article numbers joined by / . : are written left to right as printed; ranges joined by a hyphen are in reading order («ص 74-77»: pages 74 to 77). Law numbers keep
  their printed form (Algerian law «12-07»: the year 2012 first).
- Most books treat Saudi law; some study another country's law (Algerian, Egyptian…) or compare
  several. A book's introduction says which.

## 4. Without embeddings: find and cite by hand

You need Python 3.10+ or [uv](https://docs.astral.sh/uv/). Open a terminal in the vault folder.

### 4.1 With vault.py

| To | Run |
|---|---|
| list the books | `uv run vault.py list` |
| see a book's details | `uv run vault.py info "Principles"` |
| see its contents | `uv run vault.py toc "Principles" --depth 2` |
| search all books | `uv run vault.py search "الضرر المعنوي"` |
| search one book | `uv run vault.py search "حسن النية" --book "Good Faith"` |
| search a phrase | `uv run vault.py search '"عقد البيع"'` |
| fast keyword search, no models | `uv run vault.py search التعويض الضرر --retrieval keyword` |
| read a section | `uv run vault.py read "Principles" --section h1-h3` |
| read a PDF page | `uv run vault.py read "Principles" --page 21` |
| read lines | `uv run vault.py read "Principles" --lines 279-288` |
| get a citation | `uv run vault.py cite "Principles" 281` |
| list the laws the books cite | `uv run vault.py articles` |
| find every passage citing an article | `uv run vault.py articles 120 --law "المعاملات المدنية"` |
| find sections on a subject | `uv run vault.py topics "الضرر المعنوي"` |
| compare with other books | `uv run vault.py related "Statutory Presumptions" --line 847` |
| run SQL on the database | `uv run vault.py sql "SELECT title, pages FROM books"` |
| check the vault | `uv run vault.py check` |

A book can be named by its English title, its Arabic title, part of either, or its number in
`list`. Search ignores diacritics and the usual spelling variants (أ إ آ → ا, ى/ي, ة/ه). Every
result ends with its citation; copy it under your quote. A citation that ends with
`UNCERTAIN` points at a page or text that must be checked against the page image.

### 4.2 With the files only

1. Open `catalog.json` and find the book.
2. Open the book's `.md` in a text editor that shows line numbers (VS Code, Notepad++), and search
   for the words.
3. Note the line number. In `structure.json`, find the entry under `pages` whose `markdown_lines`
   contain that line: its `pdf_page` is the page, `printed_label` the number printed on it.
4. Under `sections`, the entry whose `markdown_lines` contain the line (the deepest one) is the
   section; its `parent_id` leads to the chapter.
5. Cite: «Arabic title» (English title), section path, PDF page (printed page), file and lines.

## 5. With embeddings: semantic search

Semantic search finds passages by meaning, not only by exact words. The vault builds no
embeddings itself; if you use an embedding tool or vector database, it can load `chunks.jsonl`.

1. **Load** `chunks.jsonl`: one JSON object per line.
2. **Embed** for each line the text `context` + a blank line + `text`. Choose an embedding model
   that handles Arabic well (a multilingual model).
3. **Store** the vector with the line's `id` and its `citation` object as metadata.
4. **Search:** embed the question, take the closest chunks (5 to 10 is a good start).
5. **Answer:** give the AI the retrieved `text`s with their `citation.text`, and
   `AI-INSTRUCTIONS.md`. It quotes from the texts and cites with the citations.
6. **Check:** open the cited lines in the `.md` (or `vault.py read … --lines …`) to confirm the
   quote and its context.

Each chunk is one or more whole paragraphs of a single section (at most about 2,500 characters);
footnotes and tables are chunks of their own. Rebuild after the books change:
`uv run vault.py chunks`, then embed again.

Keyword search (section 4) and semantic search work well together: semantic search finds the
topic, keyword search finds every place a term is used.

## 6. Connecting an AI app with MCP

`vault_mcp.py` is a read-only MCP server; it needs [uv](https://docs.astral.sh/uv/), which
fetches its one package the first time. Use the full path of the file in your vault folder.

- **Claude Desktop:** Settings → Developer → Edit Config, and add to `claude_desktop_config.json`:
  `{"mcpServers": {"law-vault": {"command": "uv", "args": ["run", "--script", "<vault folder>/vault_mcp.py"]}}}`
  then restart Claude Desktop.
- **Claude Code:** `claude mcp add law-vault -- uv run --script "<vault folder>/vault_mcp.py"`
- **Other apps** (Cursor, VS Code, Windsurf …): add a stdio server with command `uv` and
  arguments `run --script <vault folder>/vault_mcp.py`.
- **Files only:** any Filesystem MCP server pointed at the vault folder also works; the AI then
  reads `INDEX.md`, the books' `README.md` and `parts/`.

Then ask, for example: «ابحث في المكتبة عن التعويض عن الضرر المعنوي واقتبس النص مع الإحالة», or
«Analyse this case with the vault, following CASE-ANALYSIS.md: …».

## 7. Upload packs (apps that only take files)

For Claude Projects, ChatGPT Projects or GPTs, NotebookLM and Gemini Gems, run in the project
`uv run steps/10-export-packs.py`. It writes `exports/<app>/` outside the vault: the books word for
word, with a citation tag before every passage (`[PDF p. 21 · printed p. 19 · lines 519-523]`,
`UNCERTAIN` for OCR text), cut or grouped to the app's file limits, plus `00-INSTRUCTIONS`,
`instructions-short.txt` (paste into the app's instructions) and `README.txt` (how to upload). The
limits are in `config/export-packs.json`; change them there if an app changes them.

## 8. Keeping the vault clean

- Convert or correct books in the project, never in the vault. The project's steps rebuild the
  vault files (`uv run steps/7-build-vault.py`, also run by steps 0 and 6).
- To add one new book, run in the project: `uv run steps/8-add-book.py "<book file>" --title-en "English Title"`.
  It converts that book only, checks it and rebuilds the vault files (database and indexes included).
- `uv run steps/9-check-search.py --mcp` asks the test questions in `config/search-eval.json`
  and calls the MCP server; add a question for each new book.
- `uv run vault.py check` must print `OK`. It lists any file that does not belong.
- To move the vault, copy the whole folder; keep each book's `.md` and `structure.json` together.
