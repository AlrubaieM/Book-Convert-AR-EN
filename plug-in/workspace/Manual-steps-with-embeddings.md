# Manual steps: plug in the law-books memory vault, with embeddings

For you, by hand, and optional: search by meaning, on top of the exact keyword search. No embedding index is
included, and this workspace makes none: a chat platform makes its own from the upload packs, or your own
tool makes one from `chunks.jsonl`. Quotes always come from the vault's text, never from the index. Copy
settings from `START-HERE.md`, not from this PDF, which breaks long lines.

## What you need

- This workspace folder: {{WORKSPACE}}
- Either a chat platform that indexes the files you upload, or your own embedding tool or vector store with
  a multilingual model that handles Arabic.

## Option 1. A chat platform (Claude Projects, ChatGPT, Gemini Gems, NotebookLM)

1. Create a project in the app.
2. Upload the files of `{{PACKS_NAME}}\<app>\`, `00-INSTRUCTIONS` first: all of them except `README.txt`,
   `instructions-short.txt` and `.export-pack`. The platform indexes them by itself; the folder's
   `README.txt` gives the app's limits.
3. Paste `instructions-short.txt` into the project's instructions.

## Option 2. Your own embedding tool or vector store

1. Load the vault's `chunks.jsonl`, one JSON passage per line ({{PASSAGES}} passages):

   ```text
   {{CHUNKS}}
   ```

2. For each line, embed `context` + a blank line + `text`; store `id` and the whole `citation` as metadata.
3. Keep the index outside the vault folder: the vault must stay exactly as it is.
4. Give the AI `HOWTOUSE\AI-instructions-with-embeddings.md` as its instructions.
5. Best: connect the vault's MCP server as well (`Manual-steps-without-embeddings.pdf`, step 3B or 3C), so
   the AI reads each passage in its book and finds the exact words and article numbers that embeddings miss.

## Test it

Ask by meaning, for example: «ما أثر الإخلال بحسن النية في مرحلة التفاوض على العقد؟». A good answer quotes
the Arabic word for word with each passage's citation, and flags UNCERTAIN passages.

## Keep it current

When the vault is rebuilt (the conversion project's step 12 remakes this workspace), embed `chunks.jsonl`
again, or upload the packs again: an old index cites old lines.
