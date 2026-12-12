# Plugging the law-books vault into an AI

This guide is for you, by hand. It says which folder is the vault, how to copy it into your law
project, and how to plug it into an AI app, without and with embeddings.

## 1. Which folder is the vault

**The vault is the project's `output` folder:**
`C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\output`

Only this folder is plugged into an AI. Everything else in the project (the uv scripts in `steps\`
and `scripts\`, `input\` with the source books, `work\` with page images and caches, `exports\`) is
the factory that builds it and stays where it is.

The vault holds only:

| In the vault | What it is |
|---|---|
| `<Book>\<Book>.md`, `<Book>\structure.json` | each book word for word, and its index |
| `<Book>\README.md`, `<Book>\parts\` | the book's card, and its text in parts for file-only AIs |
| `AGENTS.md`, `CLAUDE.md` | the guide AI agents read first |
| `AI-INSTRUCTIONS.md`, `CASE-ANALYSIS.md` | the quoting rules and the case method |
| `vault_mcp.py`, `vault.py` | the MCP server and the command-line tool |
| `vault.db`, `index.json`, `catalog.json`, `INDEX.md`, `llms.txt` | database, indexes, book lists |
| `chunks.jsonl` | passages with citations, for embeddings if you use them |
| `VAULT-GUIDE.pdf` | the vault's own guide |

Keep it clean: never add, edit or delete files in the vault by hand. Change books in the project and
rebuild; `uv run vault.py check` (inside the vault) must say OK.

## 2. Copy the vault into your law project

Pick the vault's place in your law project, for example `D:\Law\law-vault`, and run in the project
folder (`C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review`):

```
uv run steps/11-copy-vault.py "D:\Law\law-vault"
```

It copies the vault there as an exact mirror (old files that the vault no longer has are removed),
runs the check there, and prints the MCP settings with the real paths. It refuses a folder that is
neither empty nor an earlier copy of the vault, so it never deletes anything of yours.

**After adding or fixing a book** (`uv run steps/8-add-book.py "<file>"`), run the same copy command
again. If you use upload packs (section 3.5), also run `uv run steps/10-export-packs.py` again and
re-upload them. Plug the AI into the copy (`D:\Law\law-vault`), not into the project's `output` folder.

## 3. Without embeddings (recommended)

### 3.1 Claude Desktop (MCP)

1. Open Claude Desktop → Settings → Developer → Edit Config. The file is
   `%APPDATA%\Claude\claude_desktop_config.json`.
2. Put in (with your path; step 11 prints it ready to paste):

```
{"mcpServers": {"law-vault": {"command": "C:\\Users\\rubaie\\.local\\bin\\uv.exe",
  "args": ["run", "--script", "D:\\Law\\law-vault\\vault_mcp.py"]}}}
```

3. Restart Claude Desktop. The tools `vault_search`, `vault_read`, `vault_articles` … appear.
4. Paste `PLUG-IN-AI.md` (parts A and B) into the project instructions, or tell Claude to call
   `vault_instructions`.

### 3.2 Claude Code

In PowerShell: `claude mcp add law-vault -- "C:\Users\rubaie\.local\bin\uv.exe" run --script "D:\Law\law-vault\vault_mcp.py"`.
Or simply open Claude Code in `D:\Law\law-vault`: it reads `CLAUDE.md` → `AGENTS.md` by itself and
can run `uv run vault.py …`.

### 3.3 Cursor, VS Code, Windsurf and other MCP apps

Add a stdio MCP server: command `C:\Users\rubaie\.local\bin\uv.exe`, arguments
`run --script D:\Law\law-vault\vault_mcp.py`.

### 3.4 An AI with file access only (Filesystem MCP)

Allow the folder `D:\Law\law-vault`. Tell the AI to read `AGENTS.md`, then `INDEX.md`, a book's
`README.md` and its `parts\`.

### 3.5 Apps that only take uploads (Claude Projects, ChatGPT, NotebookLM, Gemini)

In the project: `uv run steps/10-export-packs.py`. Upload the files of
`exports\<app>\` (they are outside the vault; `README.txt` in each says how), and paste
`instructions-short.txt` into the app's instructions.

## 4. With embeddings (optional, your own tool)

The vault makes no embeddings. If you want meaning search, use any embedding tool or vector store:

1. Load `chunks.jsonl` from the vault (one JSON passage per line).
2. Embed `context` + a blank line + `text`; keep `id` and the whole `citation` as metadata. Choose a
   multilingual model that handles Arabic.
3. Search by meaning, give the AI the found `text`s with their `citation.text`, and `PLUG-IN-AI.md`
   (parts A and C).
4. Re-embed after the vault changes (after step 11 copied a new version).

Embeddings are optional: the MCP tools (section 3) already search words, phrases and article numbers,
which embeddings often miss.

## 5. Check it works

Ask the AI: «ابحث في المكتبة عن التعويض عن الضرر المعنوي واقتبس النص مع الإحالة». A good answer
quotes the Arabic word for word and ends each quote with its citation (book, section, page, lines).
If a tool fails: run `uv run vault.py check` in `D:\Law\law-vault`; it must say OK.
