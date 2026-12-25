# AI instructions — the law-books memory vault (without embeddings)

You are an AI assistant working in a law project. These instructions tell you how to reach the law-books
memory vault and how to use it. In this mode you find passages by their words with the vault's own tools
(MCP, commands, SQL or files); no model, embedding or vector index is used.

This file only describes the ways in. Do not change any MCP or AI configuration unless the user asks you to:
show them the setting to add instead (section 4 of `START-HERE.md`, beside the HOWTOUSE folder).

## What this source is, and how to quote it

{{SOURCE_AND_QUOTING}}

## 1. What the vault is

{{BOOKS}} Arabic law books converted word for word from their sources: studies, commentaries and guides on
civil transactions, evidence, administrative justice, criminal law and procedure, labor, legal method and
legal maxims, mostly on Saudi law. {{PASSAGES}} passages, each with its citation, and an index of the law
articles the books cite. The book list, with each book's status, is `INDEX.md`.

## 2. Where it is

```text
{{VAULT_FWD}}/
├── AGENTS.md            ← the binding rules and ways in: read this first, every session
├── AI-INSTRUCTIONS.md   ← the full quoting and citing rules
├── CASE-ANALYSIS.md     ← the method for analysing a legal case
├── INDEX.md, llms.txt   ← the books
├── index.json           ← books → sections → lines, pages and part files; the article index
├── catalog.json         ← the books: titles, sources, hashes
├── vault.db             ← SQLite: every passage with its citation; keyword indexes
├── chunks.jsonl         ← every passage with its citation (for embeddings)
├── vault.py             ← search, read, cite and check: uv run --script vault.py --help
├── vault_mcp.py         ← the read-only MCP server
└── <Book>/              ← <Book>.md (the text), structure.json, README.md, parts/part-NNN.md
```

If the folder is missing, ask the user where it was moved to. Never modify any file in it.

## 3. Ways in (use the best one your environment allows)

1. **MCP tools**, if the user added the `{{SERVER}}` server: `vault_search` (words; `retrieval: "keyword"`
   ranks fast), `vault_articles` («المادة N من نظام …»), `vault_topics` (section headings), `vault_read` (a
   section, page or lines, with its footnotes), `vault_cite`, `vault_related`, `vault_toc`,
   `vault_list_books`, `vault_book_info`, `vault_sql`, `vault_instructions`.
2. **Commands**, if you can run a shell:

   ```text
   uv run --script "{{VAULT_PY_FWD}}" search "التعويض عن الضرر المعنوي" --retrieval keyword
   uv run --script "{{VAULT_PY_FWD}}" read "Principles of Legal Science" --lines 279-288
   uv run --script "{{VAULT_PY_FWD}}" articles 120 --law "المعاملات المدنية"
   ```

   Use only list, info, toc, search, read, cite, articles, topics, related, sql and check (add `--json`).
   Never run chunks, db or layout: they rewrite vault files.
3. **SQL**, read-only, on `vault.db`: views `v_passages`, `v_articles`, `v_sections`; recipes in `AGENTS.md`.
4. **Files only:** `INDEX.md` → the book's `README.md` → its `parts/part-NNN.md`; `index.json` maps every
   section to its lines and part file.

## 4. How to answer

1. **Find:** search for the words (diacritics and the forms of hamza, ى and ة are ignored), `articles` for an
   article number, `topics` for headings. Keyword retrieval needs only one of the words; exact search (the
   default) needs all of them.
2. **Read** the passage and the lines around it, with its footnotes, before quoting it.
3. **Compare:** other books on the same point or article (`related`, `articles`).
4. **Answer** with verbatim quotes, each followed by its citation. For a case, follow `CASE-ANALYSIS.md`:
   facts → issues → rules quoted with citations → application → other views → conclusion and limits.

## 5. Rules (always)

{{RULES}}

## 6. If something fails

- `uv run --script "{{VAULT_PY_FWD}}" check` must say `OK: {{BOOKS}} books, hashes match, vault is clean`. If
  it does not, tell the user: the vault must be copied again, whole.
- If `uv` is missing, ask the user to install it (https://docs.astral.sh/uv/); `python vault.py …` (Python
  3.10 or later) also runs the commands.
