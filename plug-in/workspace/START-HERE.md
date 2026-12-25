# START HERE — the law-books memory vault

A word-for-word, citable library of {{BOOKS}} Arabic law books ({{PASSAGES}} passages, each with its citation),
ready for any AI to search, read, quote and apply in a legal case. **Nothing is plugged in:** you connect it
yourself with section 4.

## 1. What this source is, and how to quote it

{{SOURCE_AND_QUOTING}}

## 2. What is in this folder

This workspace folder is:

```text
{{WORKSPACE}}
```

If you move it, make it again in the new place (section 7), or write the new path wherever this one appears
in the settings you added.

```text
START-HERE.md, START-HERE.pdf   this guide
law-books-vault/                THE VAULT: connect AI or MCP only here; never edit it
    START-HERE.md               what the vault holds (all of it is copied together)
    AGENTS.md, CLAUDE.md        the AI's guide: rules, ways in, workflow (read first)
    AI-INSTRUCTIONS.md          the full quoting and citing rules
    CASE-ANALYSIS.md            the method for analysing a legal case
    INDEX.md, llms.txt          the book list
    index.json, catalog.json    books, sections, pages and the article index (JSON)
    vault.db                    SQLite: every passage, its citation, keyword indexes
    chunks.jsonl                every passage with its citation (for embeddings)
    vault.py, vault_mcp.py      search, read, cite, check; the read-only MCP server
    VAULT-GUIDE.pdf             the vault's own guide for people
    <Book>/                     <Book>.md, structure.json, README.md, parts/
Upload-packs/                   the books as upload files for chat projects, per app
HOWTOUSE/                       step-by-step guides, without and with embeddings
```

It holds no conversion scripts, no source PDF or DOCX, and no installation: `vault.py` and `vault_mcp.py` are
the vault's own tools and need only uv (https://docs.astral.sh/uv/). To use it in another workspace, copy
these items together.

## 3. The path to connect

```text
{{VAULT}}
```

Do not point an AI or MCP at the folder above it, at HOWTOUSE or at {{PACKS_NAME}}. The MCP server is
`vault_mcp.py` in that folder. An SQL tool, if you use one, opens this file read-only:

```text
{{VAULT_DB}}
```

## 4. What to add on the AI side

Choose the one that fits your AI. Add it yourself; nothing here changes a setting for you. Copy the blocks
from START-HERE.md, not from the PDF, which breaks long lines.

### A. An AI agent that opens files (Claude Code, Codex, Cursor): recommended

Paste this into the instruction file of your case project (CLAUDE.md for Claude Code, AGENTS.md for Codex
and others):

```text
## Law-books memory vault (professional sources, not official law texts)
{{BOOKS}} Arabic law books (studies and commentaries, mostly on Saudi law), word for word.
Folder: {{VAULT_FWD}}
Before any answer that uses it, read AGENTS.md in that folder and follow it exactly:
quote word for word only what you have read there, cite each quote with the citation
the vault gives, flag UNCERTAIN text, and never present a book as the official text
of a law. Fast search, no models:
uv run --script "{{VAULT_PY_FWD}}" search "<words>" --retrieval keyword
Never edit that folder, and never run vault.py chunks, db or layout (they rewrite it).
```

For Claude Code, when the case project is another folder, also add this to the project's
`.claude/settings.json` (merged with what is there). It lets Claude read the vault and blocks its editing
tools there:

```json
{
  "permissions": {
    "additionalDirectories": ["{{VAULT_FWD}}"],
    "deny": ["Edit({{VAULT_RULE}})"]
  }
}
```

### B. The vault's own MCP server (Claude Desktop, Claude Code, Cursor, VS Code)

`vault_mcp.py` gives the AI 11 read-only tools: `vault_search`, `vault_read`, `vault_cite`, `vault_articles`,
`vault_topics`, `vault_related`, `vault_toc`, `vault_sql`, `vault_list_books`, `vault_book_info` and
`vault_instructions`. None of them can change a file. Its first start downloads the Python packages it needs
(internet needed once); later starts work offline.

The same entry works in every app below. If the file already has an `"mcpServers"` part, add only the
`"{{SERVER}}"` entry to it.

```json
{
  "mcpServers": {
    "{{SERVER}}": {
      "command": "{{UV_JSON}}",
      "args": ["run", "--script", "{{MCP_JSON}}"]
    }
  }
}
```

Where the entry goes:

- **Claude Desktop:** `%APPDATA%\Claude\claude_desktop_config.json` (Settings → Developer → Edit Config opens
  it); then quit the app completely and start it again.
- **Claude Code:** `.mcp.json` in the case project's folder, or the one command below.
- **Cursor:** `.cursor\mcp.json` in the case project, or in your user folder for every project.
- **VS Code (GitHub Copilot):** `.mcp.json` at the root of the case project.

Claude Code as one command, run in the case project's folder (add `--scope user` to have it in every
project):

```text
claude mcp add {{SERVER}} -- "{{UV}}" run --script "{{MCP_PATH}}"
```

### C. Codex through MCP

Add this to `config.toml` in the `.codex` folder of your user folder (or of the case project):

```toml
[mcp_servers.{{SERVER}}]
command = {{UV_TOML}}
args = ["run", "--script", {{MCP_TOML}}]
```

### D. A chat project (Claude Projects, ChatGPT, Gemini Gems, NotebookLM)

1. Open the app's folder in `{{PACKS_NAME}}`: `claude-projects`, `chatgpt-projects`, `gemini-gems` or
   `notebooklm`.
2. Upload its files, `00-INSTRUCTIONS` first: all of them except `README.txt`, `instructions-short.txt` and
   `.export-pack`. The folder's `README.txt` gives the app's limits.
3. Paste `instructions-short.txt` into the project's instructions.

Every passage there carries its citation tag, e.g. `[PDF p. 21 · printed p. 19 · lines 519-523]`.

## 5. Which guide

- **By hand, without embeddings (recommended):** HOWTOUSE/Manual-steps-without-embeddings.pdf
- **By hand, with embeddings (optional):** HOWTOUSE/Manual-steps-with-embeddings.pdf
- **For an AI, without embeddings:** HOWTOUSE/AI-instructions-without-embeddings.md
- **For an AI, with embeddings:** HOWTOUSE/AI-instructions-with-embeddings.md

No embedding index is included, and none is needed: keyword search over `vault.db` works at once, with no
models. Write `--retrieval keyword` in a request to ask for it by name.

## 6. If you are an AI reading this

1. Read `{{VAULT_NAME}}/AGENTS.md` and follow it.
2. Find with `vault_search` or `vault.py search` (`--retrieval keyword` ranks fast), `vault_articles` for
   «المادة N من نظام …», `vault_topics` for section headings.
3. Read each passage (`vault_read` or `vault.py read`) before quoting it; then quote and cite as section 1 says.
4. If nothing covers the point, say so. Never write a book's text from memory.
5. Do not edit the vault, and do not change any MCP or AI configuration unless the user asks you to.

## 7. Check, update, keep in mind

- **Check:** `uv run --script "{{VAULT_PY}}" check` must say `OK: {{BOOKS}} books, hashes match, vault is clean`.
  Then ask the AI: «ابحث في المكتبة عن التعويض عن الضرر المعنوي واقتبس النص مع الإحالة». A good answer quotes
  the Arabic word for word and ends each quote with its citation.
- **Update or move:** never edit files inside `{{VAULT_NAME}}/`. The vault is rebuilt by the conversion
  project, whose step 12 (`uv run steps/12-make-workspace.py "<workspace folder>"`) remakes this whole
  workspace, with the paths here written for the folder it is given.
- A book whose `README.md` lists only `ocr` pages was read by OCR from a scan: every citation from it says
  UNCERTAIN. Prefer another book for the same point.
- Most books treat Saudi law; some study another country's law: check a book's `README.md` before applying it.
- Numbers are always Western digits (0-9). This is a research aid, not legal advice.
