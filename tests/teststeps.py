"""steps/_common.py: plain-text books (.txt) are renamed to .md before converting."""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "steps"))
import _common as c  # noqa: E402


def make(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")


class TextBooks(unittest.TestCase):
    def scan(self, *paths: Path) -> list[str]:
        with redirect_stdout(io.StringIO()):
            return [p.name for p in c.source_files(list(paths))]

    def test_txt_is_renamed_to_md_with_the_same_bytes(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            make(folder, {"كتاب.txt": "نص الكتاب\n"})
            self.assertEqual(self.scan(folder / "كتاب.txt"), ["كتاب.md"])
            self.assertFalse((folder / "كتاب.txt").exists())
            self.assertEqual((folder / "كتاب.md").read_text(encoding="utf-8"), "نص الكتاب\n")

    def test_folder_scan_takes_txt_and_lists_each_book_once(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            make(folder, {"a.txt": "a", "b.txt": "b", "b.md": "b", "c.pdf": "p", "d.json": "{}"})
            self.assertEqual(self.scan(folder), ["a.md", "b.md", "c.pdf"])
            self.assertFalse((folder / "b.txt").exists())  # the same text twice: the .md is kept

    def test_txt_with_a_different_md_is_skipped_and_kept(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            make(folder, {"x.txt": "one", "x.md": "two"})
            self.assertEqual(self.scan(folder / "x.txt"), [])
            self.assertEqual(self.scan(folder), ["x.md"])
            self.assertEqual((folder / "x.txt").read_text(encoding="utf-8"), "one")
            self.assertEqual((folder / "x.md").read_text(encoding="utf-8"), "two")


class Titles(unittest.TestCase):
    def test_a_txt_key_also_names_the_md_it_becomes(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "titles.yaml"
            path.write_text('"كتاب.txt": "A Book"\n"آخر.md": "Other"\n"ثالث.md": "Third"\n"ثالث.txt": "Not this"\n',
                            encoding="utf-8")
            titles = c.load_titles(path)
            self.assertEqual(titles["كتاب.md"], "A Book")
            self.assertEqual(titles["آخر.md"], "Other")
            self.assertEqual(titles["ثالث.md"], "Third")  # an explicit .md line wins


if __name__ == "__main__":
    unittest.main()
