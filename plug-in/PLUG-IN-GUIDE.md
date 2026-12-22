# Plugging the law-books memory vault into an AI (by hand)

This guide is for you. Nothing in the vault or the project plugs anything in: every step below is
done by you, by hand, when you choose.

## 1. What is the vault, and what is not

**The memory vault** is one folder: the project's `output` folder, or its copy (for example
`law-books-vault`). Its `START-HERE.md` lists everything in it. Only this folder is copied into your law
project and plugged into an AI, always as a whole.

| In the vault (copy all together) | What it is |
|---|---|
| `START-HERE.md` | where people start: what the vault is and what to copy |
| `AGENTS.md`, `CLAUDE.md` | where an AI starts: rules, ways in, workflow |
| `AI-INSTRUCTIONS.md`, `CASE-ANALYSIS.md` | the quoting rules and the case method |
| `INDEX.md`, `llms.txt`, `index.json`, `catalog.json` | book lists and indexes |
| `vault.db` | the search database (keyword indexes, no models) |
| `chunks.jsonl` | every passage with its citation, for your own retrieval tool |
| `vault.py`, `vault_mcp.py` | the vault's search and check tool, and its read-only MCP server |
| `VAULT-GUIDE.pdf` | the vault's own guide |
| one folder per book | `<Book>.md`, `structure.json`, `README.md`, `parts` folder |

**Supporting files, outside the vault** (never copied into it, not needed by the AI): this guide
(`PLUG-IN-GUIDE.pdf` / `.md`), `PLUG-IN-AI.md` (text to paste into an AI app) and
`claude_desktop_config-snippet.json`, kept in a `guides` folder next to the vault. The conversion
project (its scripts, source books and work files) also stays where it is.

Never add, edit or delete anything inside the vault: its check would fail.

## 2. Copy the vault into your law project

Choose where the vault will live, for example a `law-books-vault` folder in your law project. Below,
`<vault folder>` means the full path of that folder.

- **From the conversion project** (keeps the copy an exact mirror; run in the project folder):
  `uv run steps/11-copy-vault.py "<vault folder>"`. It refuses any folder that is neither empty nor an
  earlier copy of the vault, so it never deletes anything of yours.
- **From an existing copy** (another workspace): copy the whole vault folder with File Explorer, or in
  PowerShell: `Copy-Item -Recurse "<old vault folder>" "<vault folder>"`.

Then check it: in `<vault folder>` run `uv run vault.py check`; it must say
`OK: <N> books, hashes match, vault is clean`.

**The full path of the vault folder:** in File Explorer, select the folder, press Shift and right-click,
choose «Copy as path». Paste it wherever this guide says `<vault folder>`. MCP settings need this full
path; the vault's own files never contain it.

## 3. Without embeddings (recommended; this project makes none)

### 3.1 Claude Desktop (MCP)

1. Claude Desktop → Settings → Developer → Edit Config. The file is
   `%APPDATA%\Claude\claude_desktop_config.json`.
2. Inside `"mcpServers"` add the entry from `claude_desktop_config-snippet.json`, with your path:

```
{"mcpServers": {"law-vault": {"command": "uv",
  "args": ["run", "--script", "<vault folder>\\vault_mcp.py"]}}}
```

   In JSON every `\` of the path is written `\\`. If Claude cannot find `uv`, put uv's full path as
   `command` (PowerShell: `(Get-Command uv).Source`).
3. Restart Claude Desktop. The tools `vault_search`, `vault_read`, `vault_cite`, `vault_articles` …
   appear.
4. Paste `PLUG-IN-AI.md` (parts A and B) into the project instructions, or ask Claude to call
   `vault_instructions`.

### 3.2 Claude Code

In PowerShell: `claude mcp add law-vault -- uv run --script "<vault folder>\vault_mcp.py"`.
Or open Claude Code in `<vault folder>`: it reads `CLAUDE.md` → `AGENTS.md` by itself and runs
`uv run vault.py …`.

### 3.3 Cursor, VS Code, Windsurf and other MCP apps

Add a stdio MCP server: command `uv`, arguments `run --script <vault folder>\vault_mcp.py`.

### 3.4 An AI with file access only (Filesystem MCP)

Allow `<vault folder>`. Tell the AI to read `AGENTS.md`, then `INDEX.md`, a book's `README.md` and its
`parts` files.

### 3.5 Apps that only take uploads (Claude Projects, ChatGPT, NotebookLM, Gemini)

In the conversion project: `uv run steps/10-export-packs.py`. Upload the files of `exports\<app>\`
(each has a `README.txt`), and paste `instructions-short.txt` into the app's instructions.

### 3.6 Fast keyword search, no models

`vault_search` with `retrieval: "keyword"` (MCP), or `uv run vault.py search … --retrieval keyword`,
ranks passages by keyword (BM25) straight from `vault.db`, in well under a second. The default
(`exact`) needs every word in one passage. Either way, read the passage before quoting it.

## 4. With embeddings (optional; none is included)

The vault has no embeddings, and this project does not make any. If you already use an embedding tool
or vector store and want meaning search too:

1. Load `chunks.jsonl` from the vault (one JSON passage per line).
2. Embed `context` + a blank line + `text`; keep `id` and the whole `citation` as metadata. Choose a
   multilingual model that handles Arabic.
3. Search by meaning, give the AI the found `text`s with their `citation.text`, and `PLUG-IN-AI.md`
   (parts A and C).
4. Embed again whenever the vault is updated.

The keyword tools (section 3) already find words, phrases and article numbers, which embeddings often
miss: use embeddings as an addition, not a replacement.

## 5. Check it works

Ask the AI: «ابحث في المكتبة عن التعويض عن الضرر المعنوي واقتبس النص مع الإحالة». A good answer
quotes the Arabic word for word and ends each quote with its citation (book, section, page, lines).
If a tool fails: run `uv run vault.py check` in `<vault folder>`; it must say OK.

## 6. After the vault changes

When books are added or fixed in the conversion project, copy the vault again (section 2), restart the
AI app, re-upload any packs (3.5) and re-embed if you use embeddings (4).
