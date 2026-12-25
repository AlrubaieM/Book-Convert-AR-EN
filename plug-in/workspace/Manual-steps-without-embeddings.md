# Manual steps: plug in the law-books memory vault, without embeddings

For you, by hand. Nothing in this workspace connects anything by itself. This is the recommended way: exact
keyword search with the vault's own tools, no models. Copy every setting from `START-HERE.md` (beside the
HOWTOUSE folder), not from this PDF, which breaks long lines.

## What you need

- This workspace folder: {{WORKSPACE}}
- uv, which runs the vault's tools (https://docs.astral.sh/uv/). In PowerShell, `uv --version` shows that it
  is there.
- The AI app you use for the case.

## Step 1. Check the vault

In PowerShell:

```text
uv run --script "{{VAULT_PY}}" check
```

It must say `OK: {{BOOKS}} books, hashes match, vault is clean`. If it does not, make the workspace again
(step 6).

## Step 2. Choose how the AI reaches the vault

| Your AI | The way in | In START-HERE.md |
|---|---|---|
| Claude Code, Codex or Cursor (agents that open files) | an instruction file and file access | 4A |
| Claude Desktop, Claude Code, Cursor or VS Code | the vault's MCP server | 4B |
| Codex | the vault's MCP server | 4C |
| Claude Projects, ChatGPT, Gemini Gems or NotebookLM | upload packs | 4D |

## Step 3A. An agent that opens files

1. Open your case project's folder.
2. Open, or create, `CLAUDE.md` (Claude Code) or `AGENTS.md` (Codex, Cursor and others) there, and paste
   block 4A.
3. Claude Code only: open, or create, `.claude\settings.json` in the case project and add the `permissions`
   block of 4A, merged with what is there. It lets Claude read the vault and blocks edits there.
4. Start a new session and ask the test question (step 4).

## Step 3B. MCP in Claude Desktop

1. Claude Desktop → Settings → Developer → Edit Config. This opens `claude_desktop_config.json`.
2. Put the entry of block 4B inside `"mcpServers"` (add that part if the file has none). Keep the double
   backslashes in the paths: JSON needs them.
3. Save the file, quit Claude Desktop completely (also from the system tray), and start it again.
4. In a new chat, the vault's tools (`vault_search`, `vault_read`, `vault_cite` …) are listed under the
   tools button.
5. Paste `HOWTOUSE\AI-instructions-without-embeddings.md` into the project's instructions, or ask Claude to
   call `vault_instructions` first.

## Step 3C. MCP in Claude Code, Cursor, VS Code or Codex

- **Claude Code:** in PowerShell, in the case project's folder, run the `claude mcp add …` line of 4B. Then
  `claude mcp list` shows the server and whether it is connected.
- **Cursor:** put block 4B in `.cursor\mcp.json` in the case project (or in your user folder), then check in
  Cursor that the server is listed and turned on.
- **VS Code:** put block 4B in `.mcp.json` at the case project's root, then start the server from the list of
  MCP servers.
- **Codex:** add block 4C to `config.toml` in the `.codex` folder of your user folder.

The first start downloads the Python packages the server needs (internet needed once); after that it
starts offline.

## Step 3D. A chat project

1. Create a project in the app (Claude Projects, ChatGPT, Gemini Gems or NotebookLM).
2. Upload the files of `{{PACKS_NAME}}\<app>\`, `00-INSTRUCTIONS` first: all of them except `README.txt`,
   `instructions-short.txt` and `.export-pack`. The folder's `README.txt` gives the app's limits.
3. Paste `instructions-short.txt` into the project's instructions.

## Step 4. Test it

Ask: «ابحث في المكتبة عن التعويض عن الضرر المعنوي واقتبس النص مع الإحالة». A good answer quotes the Arabic
word for word, ends each quote with its citation (book, section, page, lines), and says that the books are not
the official text of any law.

## Step 5. If something fails

| Problem | What to do |
|---|---|
| The vault's tools do not appear | check the paths in the entry, then quit and restart the app; the entry already uses uv's full path |
| `uv` is not found | install uv and open a new terminal; if it is installed elsewhere, put its full path, from `(Get-Command uv).Source`, in the entry |
| The check does not say OK | a file was changed or is missing: make the workspace again (step 6) |
| The AI quotes without citations | paste the AI instructions again, or start with: "Read AGENTS.md in the vault folder and follow it." |

## Step 6. Update or move

The vault is rebuilt in the conversion project when books are added or fixed. There,
`uv run steps/12-make-workspace.py "<workspace folder>"` remakes this workspace (the vault, the upload packs
and these guides) with the paths of the folder it is given, also after a move. Then restart the AI app, and
upload the packs again if you use a chat project.
