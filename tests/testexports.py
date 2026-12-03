"""steps/10-export-packs.py: upload packs keep every passage, carry citation tags and respect limits."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "steps"))
sys.path.insert(0, str(ROOT / "tests"))
import testvault  # noqa: E402  (the two-page sample book)

spec = importlib.util.spec_from_file_location("exportpacks", ROOT / "steps" / "10-export-packs.py")
packs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packs)

PACK = {"app": "Test app", "max_files": 3, "max_bytes": None, "max_words": None, "max_tokens": None,
        "extension": ".md", "one_book_per_file": False, "source": "test", "how": "upload"}


class ExportPackTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name) / "out"
        testvault.bundle.write_bundle(self.root / "Test Book", "Test Book.md", testvault.MARKDOWN,
                                      testvault.structure())
        testvault.bundle.catalog(self.root)
        shutil.copyfile(ROOT / "vault" / "vault.py", self.root / "vault.py")
        self.vault = testvault.vault.Vault(self.root)
        testvault.vault.build_db(self.vault)
        self.books = packs.book_texts(self.root / "vault.db")

    def tearDown(self):
        self.temp.cleanup()

    def test_book_text_has_headings_and_citation_tags(self):
        text = packs.render(self.books[0]["head"], self.books[0]["entries"])
        self.assertIn("# «كتاب التجربة»", text)
        self.assertIn("### الفصل الأول: الالتزام", text)
        self.assertIn("[PDF p. 1 · printed p. 5 · line 9] يقوم الالتزام", text)
        self.assertIn("[footnote · PDF p. 1 · printed p. 5 · line 11]", text)
        self.assertIn("[PDF p. 2 · printed p. 6 · line 19 · UNCERTAIN]", text)  # review page and ⟦OCR⟧

    def test_small_limits_split_the_book_and_make_sets_without_losing_passages(self):
        tiny = {**PACK, "max_bytes": 700, "max_files": 2}
        out = Path(self.temp.name) / "exports"
        report = packs.write_pack("tiny", tiny, self.books, self.root, out)
        self.assertEqual(report["passages"], len(self.books[0]["entries"]))
        self.assertEqual(report["problems"], [])
        self.assertGreater(report["sets"], 1)  # one book file per set beside 00-INSTRUCTIONS
        files = sorted(p for p in (out / "tiny").rglob("0[1-9]-*.md"))
        self.assertTrue(all(len(p.read_text(encoding="utf-8").encode()) <= 701 for p in files))
        self.assertIn("part 1 of", files[0].read_text(encoding="utf-8").split("\n")[0])
        self.assertTrue((out / "tiny" / "set-1" / "00-INSTRUCTIONS.md").is_file())
        self.assertTrue((out / "tiny" / "README.txt").is_file())

    def test_neighbours_are_joined_only_to_fit_the_file_count(self):
        items = [{"titles": [t], "text": t * 10, "passages": 1, "label": t} for t in "abcd"]
        self.assertEqual(len(packs.arrange(items, {**PACK, "max_files": 5}, 4)), 4)
        joined = packs.arrange(items, PACK, 2)
        self.assertEqual(len(joined), 2)
        self.assertEqual(sum(f["passages"] for f in joined), 4)
        self.assertEqual(len(packs.arrange(items, {**PACK, "one_book_per_file": True}, 2)), 4)

    def test_never_empties_a_folder_it_did_not_write(self):
        stranger = Path(self.temp.name) / "mine"
        stranger.mkdir()
        (stranger / "notes.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(SystemExit):
            packs.prepare(stranger)
        self.assertTrue((stranger / "notes.txt").is_file())

    def test_refuses_to_write_inside_the_vault(self):
        self.assertEqual(packs.main(["-o", str(self.root), "--out", str(self.root / "packs")]), 1)


if __name__ == "__main__":
    unittest.main()
