# START HERE: the law-books memory vault

Start here. This folder is the memory vault: a complete, read-only library of Arabic law books
(studies and commentaries, not official law texts), converted word for word, with every passage
ready to cite (book, section, PDF page, printed page, Markdown lines). It works wherever it is kept:
it needs no conversion project, no source PDFs, no embeddings and no internet connection.

## 1. The memory vault: copy this whole folder, all together

The vault is this folder and everything in it. Copy it as one folder into the workspace or law
project where you will use it, with nothing left out, nothing added and nothing edited. A missing,
extra or changed file makes the vault's check fail.

**Files at the top of the folder**

| File | What it is | Who reads it |
|---|---|---|
| `START-HERE.md` | this page: what the vault is, what to copy, where to start | people |
| `AGENTS.md` | the guide an AI reads first: rules, ways in, workflow | AI |
| `CLAUDE.md` | the same guide for Claude (points to `AGENTS.md`) | AI |
| `AI-INSTRUCTIONS.md` | the full rules: quote word for word, cite, flag uncertain text | AI |
| `CASE-ANALYSIS.md` | the method for analysing a legal case with the books | AI |
| `INDEX.md` | every book with its status | people and AI |
| `llms.txt` | a short map of the vault | AI |
| `index.json` | books, sections, pages and the article index in one file | AI and tools |
| `catalog.json` | the books: titles, sources, hashes | AI and tools |
| `vault.db` | the search database: every passage with its citation and keyword indexes (no models) | AI and tools |
| `chunks.jsonl` | every passage with its citation, one per line, for your own retrieval tool | tools |
| `vault.py` | the vault's search, read, cite and check tool | AI and tools |
| `vault_mcp.py` | the vault's read-only MCP server, used only if you plug the vault in yourself | AI apps |
| `VAULT-GUIDE.pdf` | the guide for people | people |

**One folder per book** (the list is in `INDEX.md`), each holding:

| Item | What it is |
|---|---|
| `<Book>.md` | the book's full text, word for word |
| `structure.json` | its sections, pages, paragraphs, footnotes and citations |
| `README.md` | the book's card: titles, source, pages, contents |
| `parts` folder | the same text in smaller files, for AIs that read files only |

## 2. Where to start

- **An AI** starts at `AGENTS.md` (Claude reads it through `CLAUDE.md`), then `INDEX.md`.
- **A person** starts here, then `VAULT-GUIDE.pdf`.
- **To search fast with no models**, the vault uses keyword retrieval over `vault.db` (`AGENTS.md`
  says how; the search option is called `--retrieval keyword`).

## 3. Supporting files: outside the vault, not copied with it

These help a person set things up. The AI does not need them, and they are never put inside the vault:

| Supporting file | What it is for |
|---|---|
| `PLUG-IN-GUIDE.pdf` | step-by-step guide, by hand: copy the vault, plug it into an AI app (MCP), with or without embeddings |
| `PLUG-IN-GUIDE.md` | the same guide as text |
| `PLUG-IN-AI.md` | instructions to paste into an AI app's project settings |
| `claude_desktop_config-snippet.json` | the MCP entry for Claude Desktop, with a placeholder for the vault's place |

They sit in a `guides` folder next to the vault. The conversion project that builds the vault, its
source books and its scripts also stay outside.

## 4. Plugging in

Nothing here plugs the vault into any app. Plugging in (MCP or file access) is always done by you, by
hand, with `PLUG-IN-GUIDE.pdf`.

## 5. Embeddings

The vault has no embeddings and needs none: keyword retrieval and the database cover search. If you
want meaning search, `chunks.jsonl` is ready for your own embedding tool; `PLUG-IN-GUIDE.pdf` says how.

## 6. Keep in mind

- The books are studies and commentaries, not the official text of any law; an article quoted in them
  may have been amended. Check the official text before relying on it. This is not legal advice.
- Most books treat Saudi law; some study another country's law. Check a book's `README.md` first.
- Numbers are always Western digits (0-9).
- A book whose `README.md` lists only `ocr` pages was converted from an OCR scan: all its citations say
  `UNCERTAIN`.
- Text marked `⟦OCR⟧`, `⟦?⟧` or `UNCERTAIN` must be checked against the page; `⟦TRANSCRIBED⟧` text
  was typed from the page image.

## 7. Updating

The vault is rebuilt by the conversion project, never edited here. After an update, copy the whole
folder again, replacing the old copy.
