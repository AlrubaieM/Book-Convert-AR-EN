# HOW TO USE — the law-books memory vault

Start with `START-HERE.md`, beside this folder: it says what each item is, how strong this source is, how to
quote it, and which settings to add to your AI. These guides give the steps. They are supporting files, not
part of the vault, and nothing here connects anything by itself.

**The vault is one folder**, and the only path to give an AI or an MCP server:

```text
{{VAULT_FWD}}
```

| You are | Without embeddings (recommended) | With embeddings (optional) |
| --- | --- | --- |
| **An AI** setting up or using the vault | [AI-instructions-without-embeddings.md](AI-instructions-without-embeddings.md) | [AI-instructions-with-embeddings.md](AI-instructions-with-embeddings.md) |
| **A person** doing it by hand | [Manual-steps-without-embeddings.pdf](Manual-steps-without-embeddings.pdf) | [Manual-steps-with-embeddings.pdf](Manual-steps-with-embeddings.pdf) |

- **Without embeddings** is the most exact way and works at once: the AI finds passages by their words with
  the vault's own tools (`--retrieval keyword` ranks them fast; the default exact search needs every word),
  reads them in the books and quotes them with their citations. No models.
- **With embeddings** adds search by meaning. No embedding index is included: a chat platform makes its own
  from `{{PACKS_NAME}}`, or your own tool from `{{VAULT_NAME}}/chunks.jsonl`. Quotes still come from the
  vault, never from the index.
- **With SQL:** `{{VAULT_NAME}}/vault.db` (SQLite; open it read-only). The tables and ready queries are in
  `{{VAULT_NAME}}/AGENTS.md`.
