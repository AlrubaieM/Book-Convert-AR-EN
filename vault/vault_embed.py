# /// script
# requires-python = ">=3.10"
# dependencies = ["fastembed>=0.7,<1", "numpy>=1.26"]
# ///
"""Meaning (semantic) search over the law-books vault, with a free model that runs on this computer.

    uv run vault_embed.py build                          # embed chunks.jsonl into vectors.db (first time: downloads the model)
    uv run vault_embed.py search "ما حكم التعويض عن الضرر النفسي؟"
    uv run vault_embed.py search "Is moral damage compensated?" --mode semantic --k 5
    uv run vault_embed.py check                          # vectors.db matches chunks.jsonl

Nothing leaves the computer: the model runs locally (ONNX, no GPU needed). `build` embeds only new
or changed chunks, so run it again after adding a book (steps/7-build-vault.py does that by itself
once vectors.db exists). Search modes:
    hybrid    (default) meaning search and word search (vault.py) fused by reciprocal rank: best overall
    semantic  meaning only: finds passages that use other words (also for questions in English)
    words     vault.py's word search, grouped into the same chunks
Every hit is a chunk of chunks.jsonl (whole paragraphs of one section) with its citation; read the
cited lines with `vault.py read` before quoting.

The model is set in vectors.db when it is built (default below; --model to choose another of
fastembed's models). Models are kept in LAW_VAULT_MODELS (default: ~/.cache/law-vault-models).
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True  # never leave __pycache__ in the vault
VECTORS = "vectors.db"
DEFAULT_MODEL = "intfloat/multilingual-e5-large"
MODEL_CACHE = Path(os.environ.get("LAW_VAULT_MODELS") or Path.home() / ".cache" / "law-vault-models")
RRF_K = 60  # reciprocal rank fusion constant


def _load_vault():
    spec = importlib.util.spec_from_file_location("vault", HERE / "vault.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V = _load_vault()


# ---------------------------------------------------------------- model

def prefixes(model: str) -> tuple[str, str]:
    """(query prefix, passage prefix) the model was trained with."""
    name = model.lower()
    if "e5" in name:
        return "query: ", "passage: "
    if "qwen3-embedding" in name:
        return "Instruct: Given a question about law, retrieve Arabic book passages that answer it\nQuery: ", ""
    return "", ""


_MODELS: dict = {}


def load_model(name: str):
    if name not in _MODELS:
        from fastembed import TextEmbedding  # imported here: word search and check need no model
        MODEL_CACHE.mkdir(parents=True, exist_ok=True)
        _MODELS[name] = TextEmbedding(name, cache_dir=str(MODEL_CACHE))
    return _MODELS[name]


def embed(model: str, texts: list[str], *, query: bool = False, batch: int = 16):
    import numpy as np
    pre = prefixes(model)[0 if query else 1]
    vectors = np.array(list(load_model(model).embed([pre + t for t in texts], batch_size=batch)), dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def chunk_input(chunk: dict) -> str:
    """What is embedded for a chunk: its book and section path, then its words (no ⟦OCR⟧ markers)."""
    return chunk["context"] + "\n\n" + V.MARKER.sub(" ", chunk["text"])


def chunk_sha(model: str, chunk: dict) -> str:
    return sha256((model + "\n" + chunk_input(chunk)).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- store

def read_chunks(vault: Path) -> list[dict]:
    path = vault / "chunks.jsonl"
    if not path.is_file():
        raise V.VaultError("chunks.jsonl not found: build the vault first (vault.py chunks)")
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def open_store(vault: Path, *, write: bool = False) -> sqlite3.Connection:
    path = vault / VECTORS
    if not write:
        if not path.is_file():
            raise V.VaultError(f"{VECTORS} not found: run `uv run vault_embed.py build` first")
        return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=DELETE")
    con.executescript("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);"
                      "CREATE TABLE IF NOT EXISTS vectors (chunk_id TEXT PRIMARY KEY, sha TEXT NOT NULL,"
                      " book TEXT, vector BLOB NOT NULL);")
    return con


def stored_model(con) -> str | None:
    row = con.execute("SELECT value FROM meta WHERE key = 'model'").fetchone()
    return row[0] if row else None


def build(vault: Path, model: str | None = None, *, everything: bool = False, progress=print) -> dict:
    """Embed the chunks that are new or changed; drop vectors of chunks that are gone."""
    chunks = read_chunks(vault)
    con = open_store(vault, write=True)
    try:
        current = stored_model(con)
        model = model or current or DEFAULT_MODEL
        if current and current != model:
            everything = True  # vectors of two models cannot be compared
        if everything:
            con.execute("DELETE FROM vectors")
        stored = dict(con.execute("SELECT chunk_id, sha FROM vectors"))
        wanted = {c["id"]: (c, chunk_sha(model, c)) for c in chunks}
        todo = [c for cid, (c, sha) in wanted.items() if stored.get(cid) != sha]
        gone = [cid for cid in stored if cid not in wanted]
        with con:
            con.executemany("DELETE FROM vectors WHERE chunk_id = ?", [(g,) for g in gone])
        done = 0
        for start in range(0, len(todo), 64):  # commit as it goes: an interrupted build resumes
            batch = todo[start:start + 64]
            vectors = embed(model, [chunk_input(c) for c in batch])
            with con:
                con.executemany("INSERT OR REPLACE INTO vectors VALUES (?,?,?,?)",
                                [(c["id"], wanted[c["id"]][1], c["citation"]["book"], v.tobytes())
                                 for c, v in zip(batch, vectors)])
            done += len(batch)
            if progress:
                progress(f"  embedded {done}/{len(todo)} chunks")
        with con:
            for key, value in (("model", model), ("dim", str(vectors.shape[1]) if todo else
                                                   dict(con.execute("SELECT key, value FROM meta")).get("dim", "")),
                               ("prefixes", json.dumps(prefixes(model), ensure_ascii=False))):
                con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
        if todo or gone:
            con.execute("VACUUM")
        total = con.execute("SELECT count(*) FROM vectors").fetchone()[0]
    finally:
        con.close()
    return {"file": str(vault / VECTORS), "model": model, "embedded": len(todo), "removed": len(gone),
            "chunks": total}


def problems(vault: Path) -> list[str]:
    """vectors.db must hold one vector of the stored model for every chunk, each of the chunk's current text."""
    if not (vault / VECTORS).is_file():
        return []
    try:
        con = open_store(vault)
        try:
            model = stored_model(con)
            stored = dict(con.execute("SELECT chunk_id, sha FROM vectors"))
        finally:
            con.close()
    except sqlite3.Error as exc:
        return [f"{VECTORS}: cannot be read ({exc}); run `vault_embed.py build --all`"]
    if not model:
        return [f"{VECTORS}: no model recorded; run `vault_embed.py build --all`"]
    chunks = read_chunks(vault)
    stale = sum(stored.get(c["id"]) != chunk_sha(model, c) for c in chunks)
    extra = len(set(stored) - {c["id"] for c in chunks})
    return ([f"{VECTORS}: {stale} chunks have no current vector (run `vault_embed.py build`)"] if stale else []) + \
           ([f"{VECTORS}: {extra} vectors of chunks that are gone (run `vault_embed.py build`)"] if extra else [])


# ---------------------------------------------------------------- search

def semantic(vault: Path, question: str, *, books: set[str] | None = None, k: int = 10) -> list[tuple[str, float]]:
    import numpy as np
    con = open_store(vault)
    try:
        model = stored_model(con)
        rows = con.execute("SELECT chunk_id, book, vector FROM vectors").fetchall()
    finally:
        con.close()
    rows = [r for r in rows if not books or r[1] in books]
    if not rows:
        return []
    matrix = np.frombuffer(b"".join(r[2] for r in rows), dtype=np.float32).reshape(len(rows), -1)
    scores = matrix @ embed(model, [question], query=True)[0]
    order = np.argsort(-scores)[:k]
    return [(rows[i][0], float(scores[i])) for i in order]


def word_hits(vault: Path, query: str, chunks: list[dict], *, books: set[str] | None = None,
              k: int = 10, any_word: bool = True) -> list[str]:
    """vault.py word search, each hit mapped to the chunk that holds its lines (best first, no repeats)."""
    store = V.Vault(vault)
    chosen = [b for b in store.books if not books or b.folder in books]
    finder = V.db_search if V.db_fresh(store) else V.search
    try:
        hits = finder(store, query, chosen, any_word=any_word, limit=200)
    except V.VaultError:
        return []
    spans: dict[str, list] = {}
    for c in chunks:
        spans.setdefault(c["citation"]["book"], []).append((*c["citation"]["markdown_lines"], c["id"]))
    out = []
    for h in hits:
        cite = h["citation"]
        a, z = cite["markdown_lines"]
        for first, last, cid in spans.get(cite["book"], []):
            if first <= a and z <= last or (first <= a <= last):
                if cid not in out:
                    out.append(cid)
                break
        if len(out) >= k:
            break
    return out


def search(vault: Path, query: str, *, mode: str = "hybrid", books: list[str] | None = None, k: int = 10) -> list[dict]:
    chunks = read_chunks(vault)
    by_id = {c["id"]: c for c in chunks}
    folders = {V.Vault(vault).find(b).folder for b in books} if books else None
    sem = semantic(vault, query, books=folders, k=max(k, 30)) if mode in ("hybrid", "semantic") else []
    words = word_hits(vault, query, chunks, books=folders, k=max(k, 30)) if mode in ("hybrid", "words") else []
    fused: dict[str, float] = {}
    for rank, (cid, _) in enumerate(sem, 1):
        fused[cid] = fused.get(cid, 0) + 1 / (RRF_K + rank)
    for rank, cid in enumerate(words, 1):
        fused[cid] = fused.get(cid, 0) + 1 / (RRF_K + rank)
    similarity = dict(sem)
    order = sorted(fused, key=lambda cid: -fused[cid])[:k]
    needles = V.parse_query(query)[1]
    return [{"chunk_id": cid, "score": round(fused[cid], 5), "similarity": round(similarity.get(cid, 0.0), 4),
             "found_by": [n for n, hit in (("meaning", cid in similarity), ("words", cid in words)) if hit],
             "snippet": V.snippet(by_id[cid]["text"], needles), "citation": by_id[cid]["citation"]}
            for cid in order]


def evaluate(vault: Path, cases: list[dict], k: int = 5) -> dict:
    """hit@1, hit@k and MRR of each mode on the test questions: the English `question` (meaning only
    can answer it) and the Arabic `query`. A hit is a chunk of the expected book holding the words."""
    chunks = {c["id"]: c for c in read_chunks(vault)}
    names = {b.folder for b in V.Vault(vault).books}
    out = {}
    for field in ("question", "query"):
        for mode in ("words", "semantic", "hybrid"):
            ranks = []
            for case in cases:
                if case.get("tool") != "search" or not case.get(field) or case["book"] not in names:
                    continue
                want = V.normalize(case["expect"])
                rank = None
                for i, hit in enumerate(search(vault, case[field], mode=mode, k=k), 1):
                    if hit["citation"]["book"] == case["book"] and want in V.normalize(chunks[hit["chunk_id"]]["text"]):
                        rank = i
                        break
                ranks.append(rank)
            n = len(ranks) or 1
            out[f"{field}/{mode}"] = {"n": len(ranks), "hit@1": round(sum(r == 1 for r in ranks) / n, 2),
                                      f"hit@{k}": round(sum(r is not None for r in ranks) / n, 2),
                                      "mrr": round(sum(1 / r for r in ranks if r) / n, 2)}
    return out


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if os.name == "nt" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", type=Path, default=HERE, help="the vault folder (default: this script's folder)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("build", help="embed new or changed chunks into vectors.db")
    p.add_argument("--model", help=f"a fastembed model (default: the stored one, else {DEFAULT_MODEL})")
    p.add_argument("--all", action="store_true", help="embed every chunk again")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("search", help="find passages by meaning (and words)")
    p.add_argument("query", nargs="+")
    p.add_argument("--mode", choices=("hybrid", "semantic", "words"), default="hybrid")
    p.add_argument("--book", action="append")
    p.add_argument("--k", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("check", help="vectors.db matches chunks.jsonl")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("eval", help="score each search mode on test questions (a JSON file with `cases`)")
    p.add_argument("cases", type=Path)
    p.add_argument("--k", type=int, default=5)
    p.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    vault = args.vault.resolve()
    try:
        if args.command == "build":
            result = build(vault, args.model, everything=args.all, progress=None if args.json else print)
            print(json.dumps(result, ensure_ascii=False) if args.json else
                  f"{result['chunks']} chunks in {VECTORS} ({result['model']}): embedded {result['embedded']}, "
                  f"removed {result['removed']}")
        elif args.command == "search":
            hits = search(vault, " ".join(args.query), mode=args.mode, books=args.book, k=args.k)
            if args.json:
                print(json.dumps(hits, ensure_ascii=False, indent=2))
            else:
                print("\n\n".join(f"{i}. [{', '.join(h['found_by'])}] {h['snippet']}\n   {h['citation']['text']}"
                                  for i, h in enumerate(hits, 1)) or "no passage found")
        elif args.command == "eval":
            cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"]
            result = evaluate(vault, cases, args.k)
            print(json.dumps(result, ensure_ascii=False) if args.json else "\n".join(
                f"{name:<20} " + "  ".join(f"{key} {value}" for key, value in row.items()) for name, row in result.items()))
        elif args.command == "check":
            found = problems(vault)
            if args.json:
                print(json.dumps({"ok": not found, "problems": found}, ensure_ascii=False))
            else:
                print("\n".join(found) if found else
                      (f"OK: {VECTORS} matches chunks.jsonl" if (vault / VECTORS).is_file() else f"no {VECTORS} yet"))
            return 1 if found else 0
    except V.VaultError as exc:
        print(f"vault_embed.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
