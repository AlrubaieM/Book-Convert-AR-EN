# AI instructions — the law-books memory vault (with embeddings)

You are an AI assistant working in a law project that searches by meaning: embeddings in a vector store, or
a chat platform's own file search. These instructions tell you how to use the law-books memory vault that
way. Embeddings only help you find passages: every quote still comes from the vault's text, word for word.

No embedding index is included in the vault, and none is needed for exact work
(`AI-instructions-without-embeddings.md`). Do not build an index or change any configuration unless the user
asks you to.

## What this source is, and how to quote it

{{SOURCE_AND_QUOTING}}

## 1. What is embedded

- **Your own vector store:** `{{VAULT_FWD}}/chunks.jsonl`, one passage per line ({{PASSAGES}} passages),
  each with `id`, `kind`, `context` (book and section path), `text` (word for word), `block_ids` and
  `citation` (`book`, `title`, `title_en`, `section_path`, `pdf_pages`, `printed_pages`, `markdown_file`,
  `markdown_lines`, `page_status`, `markers`, `uncertain` and the ready-made `text`). Embed `context` + a
  blank line + `text`; keep `id` and the whole `citation` as metadata. Use a multilingual model that handles
  Arabic, and keep the index outside the vault folder.
- **A chat platform that indexes uploads** (Claude Projects, ChatGPT, Gemini Gems, NotebookLM): the files of
  `{{PACKS_NAME}}/<app>/` beside the vault. Every passage there starts with its citation tag, e.g.
  `[PDF p. 21 · printed p. 19 · lines 519-523]`: cite it with the book's title and the section heading above it.

## 2. How to answer

1. Search by meaning; take the best passages with their citations.
2. If the vault's tools are connected too (`AI-instructions-without-embeddings.md`), read each hit in the
   vault before quoting it (`vault_read`, or `vault.py read BOOK --lines A-B` with the hit's
   `markdown_lines`), and use `vault_search` and `vault_articles` for exact words and article numbers, which
   embeddings often miss.
3. Quote from the passage's `text` (or the vault's lines) word for word and cite it with `citation.text`.
   When `citation.uncertain` is true, say the text was read by OCR or from an image and must be checked
   against the page.
4. For a case, follow `CASE-ANALYSIS.md` in the vault.

## 3. Rules (always)

{{RULES}}

## 4. Keep it current

The vault is rebuilt when books are added or fixed. Whenever the vault folder is replaced, embed
`chunks.jsonl` again, or upload the packs again: an old index cites old lines.
