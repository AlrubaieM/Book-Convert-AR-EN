"""vault/vault_embed.py: vectors.db build, check and hybrid search, with a stand-in embedder (no model download)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import testvault  # noqa: E402  (the two-page sample book)

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None


def fake_embed(model, texts, *, query=False, batch=16):
    """A bag of normalized words hashed into 64 dimensions: similar words, similar vectors."""
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, text in enumerate(texts):
        for word in embed_module.V.normalize(text).split():
            out[i, sum(map(ord, word)) % 64] += 1
    out += 1e-6
    return out / np.linalg.norm(out, axis=1, keepdims=True)


@unittest.skipIf(np is None, "numpy is not installed")
class EmbedTests(unittest.TestCase):
    def setUp(self):
        global embed_module
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name) / "out"
        testvault.bundle.write_bundle(self.root / "Test Book", "Test Book.md", testvault.MARKDOWN,
                                      testvault.structure())
        testvault.bundle.catalog(self.root)
        for name in ("vault.py", "vault_embed.py"):
            shutil.copyfile(ROOT / "vault" / name, self.root / name)
        spec = importlib.util.spec_from_file_location("vault_embed_t", self.root / "vault_embed.py")
        embed_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(embed_module)
        embed_module.embed = fake_embed
        self.e = embed_module
        v = self.e.V
        self.store = v.Vault(self.root)
        with open(self.root / "chunks.jsonl", "w", encoding="utf-8", newline="\n") as handle:
            for chunk in v.build_chunks(self.store):
                handle.write(__import__("json").dumps(chunk, ensure_ascii=False) + "\n")
        v.build_db(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def test_build_is_incremental_and_check_agrees_with_vault_check(self):
        first = self.e.build(self.root, "fake-model", progress=None)
        self.assertEqual((first["embedded"], first["chunks"]), (3, 3))
        self.assertEqual(self.e.build(self.root, progress=None)["embedded"], 0)  # nothing changed
        self.assertEqual(self.e.problems(self.root), [])
        self.assertEqual(self.e.V.vector_problems(self.e.V.Vault(self.root)), [])
        lines = (self.root / "chunks.jsonl").read_text(encoding="utf-8").split("\n")
        (self.root / "chunks.jsonl").write_text("\n".join(lines[:1] + [lines[1].replace("المصادر", "الأصول")]
                                                          + lines[2:]), encoding="utf-8")
        self.assertTrue(self.e.problems(self.root))
        self.assertTrue(self.e.V.vector_problems(self.e.V.Vault(self.root)))  # vault.py sees the same
        self.assertEqual(self.e.build(self.root, progress=None)["embedded"], 1)
        self.assertEqual(self.e.problems(self.root), [])

    def test_hybrid_search_finds_by_words_and_meaning_with_citations(self):
        self.e.build(self.root, "fake-model", progress=None)
        hits = self.e.search(self.root, "التعويض عن الضرر المعنوي", k=3)
        self.assertEqual(hits[0]["citation"]["markdown_lines"], [19, 19])
        self.assertEqual(hits[0]["found_by"], ["meaning", "words"])
        self.assertTrue(hits[0]["citation"]["uncertain"])
        only_words = self.e.search(self.root, "الضرر", mode="words", k=3)
        self.assertTrue(all(h["found_by"] == ["words"] for h in only_words))
        scores = self.e.evaluate(self.root, [{"tool": "search", "query": "التعويض الضرر", "book": "Test Book",
                                              "expect": "يستحق التعويض"}], k=3)
        self.assertEqual(scores["query/hybrid"]["hit@3"], 1.0)

    def test_search_without_vectors_says_how_to_build_them(self):
        with self.assertRaisesRegex(self.e.V.VaultError, "vault_embed.py build"):
            self.e.search(self.root, "الضرر", mode="semantic")


if __name__ == "__main__":
    unittest.main()
