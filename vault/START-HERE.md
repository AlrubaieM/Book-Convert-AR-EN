# START HERE: how to use this law-books vault

This folder is a complete, read-only library of 30+ Arabic law books (studies and commentaries, not
official law texts), converted word for word. Every passage comes with a ready-made citation (book,
section, PDF page, printed page, Markdown lines). Nothing here needs the conversion project, the
source PDFs or an internet connection.

## 1. Copy it to a new workspace

Copy this whole folder, with everything in it, and nothing else:

```powershell
Copy-Item -Recurse "<this folder>" "<new workspace>\law-books-vault"
```

What the folder holds (all of it is needed):

| Item | What it is |
|---|---|
| `START-HERE.md` | this file: how to use the vault |
| `AGENTS.md`, `CLAUDE.md` | the guide an AI reads first (rules, ways in) |
| `AI-INSTRUCTIONS.md` | the full rules: quote word for word, cite, flag uncertain text |
| `CASE-ANALYSIS.md` | the method for analysing a legal case with the books |
| `INDEX.md`, `llms.txt` | list of the books, for people and AI |
| `index.json`, `catalog.json` | the same as JSON: books, sections, article index, hashes |
| `vault.db` | SQLite database with full-text search (no embeddings) |
| `chunks.jsonl` | every passage with its citation, one per line |
| `vault.py` | command tool: search, read, cite, check |
| `vault_mcp.py` | read-only MCP server, only for when you plug the vault in yourself |
| `VAULT-GUIDE.pdf` | the guide for people |
| `<Book>\` (one folder per book) | `<Book>.md` (full text), `structure.json`, `README.md`, `parts\` |

Never edit, add or remove anything inside the folder: `check` would fail.

## 2. Check the copy

It needs [uv](https://docs.astral.sh/uv/) (or Python 3.12). In the new place:

```powershell
uv run --script vault.py check
```

It must print `OK: <N> books, hashes match, vault is clean`.

## 3. Use it

**Yourself, from a terminal** (inside the folder):

```powershell
uv run --script vault.py list
uv run --script vault.py search "التعويض عن الضرر الأدبي"
uv run --script vault.py articles 176 --law "نظام المعاملات المدنية"
uv run --script vault.py read "<Book>" --lines 120-160
uv run --script vault.py cite "<Book>" 120-160
uv run --script vault.py --help
```

**With an AI that reads files** (Claude Code, Codex, Cursor and the like): open the AI in this folder
and tell it: «Read AGENTS.md and answer only from this vault, quoting word for word with citations.»
It finds `AGENTS.md` / `CLAUDE.md` on its own and uses `vault.py`.

**With an AI chat app that takes instructions**: paste the rules from `AI-INSTRUCTIONS.md` into the
project instructions and give it the files it needs (`INDEX.md`, then the books' `parts\`).

**Plugging in (MCP)** is optional and always done by you, by hand: the vault never plugs itself into
any app. The server is `vault_mcp.py`, started with `uv run --script <full path to vault_mcp.py>`;
its tools are read-only (`vault_search`, `vault_read`, `vault_cite`, `vault_articles`, …).

## 4. Keep in mind

- The books are studies and commentaries, not the official text of any law; an article quoted in them
  may have been amended. Check the official text before relying on it. This is not legal advice.
- Most books treat Saudi law; some study another country's law. Check a book's `README.md` first.
- Numbers are always Western digits (0-9).
- Text marked `⟦OCR⟧`, `⟦?⟧` or `UNCERTAIN` must be checked against the page; `⟦TRANSCRIBED⟧` text
  was typed from the page image.

## 5. Updating

The vault is built by the conversion project, never by hand here. To add or fix a book, use that
project's steps, then copy the vault again (its step 11 mirrors it) and run `check`.
