"""Converter fixes of 2026-12-13: number ranges on numbers-only lines, corrections inside table cells,
glyph readings that drop a glyph."""

from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import textfix  # noqa: E402


class Ranges(unittest.TestCase):
    def test_arabic_line_range_is_put_in_reading_order(self):
        self.assertEqual(textfix.fix_layout_text("ص 62-60 من الكتاب"), "ص 60-62 من الكتاب")

    def test_numbers_only_line_is_fixed_too(self):
        # the wrapped end of an Arabic footnote: «.139-138» printed for «ص ١٣٨-١٣٩»
        self.assertEqual(textfix.fix_layout_text(".139-138"), ".138-139")
        self.assertEqual(textfix.fix_layout_text("2023-2016 2015-1993 1992-1931"), "2016-2023 1993-2015 1931-1992")

    def test_latin_line_and_rising_ranges_are_left_alone(self):
        self.assertEqual(textfix.fix_layout_text("Liszt 1919-1851"), "Liszt 1919-1851")
        self.assertEqual(textfix.fix_layout_text("ص 60-62"), "ص 60-62")
        self.assertEqual(textfix.fix_layout_text("12/5/2020"), "12/5/2020")


class TableCells(unittest.TestCase):
    def test_corrections_and_ranges_reach_table_cells(self):
        import pdfbook

        cells = [[{"text": "اليمينُ", "markup_text": "اليمينُ"}, {"text": "من 1994-1992"}]]
        assembled = {"units": [{"blocks": [
            {"kind": "table", "page": 3, "rows": [["اليمينُ", "من 1994-1992"]], "cells": cells},
            {"kind": "paragraph", "text": "اليمينُ"}]}]}
        corrections = [{"find": "ينُ", "replace": "ين", "regex": True},
                       {"find": "اليمين", "replace": "X", "page": 9}]  # another page: not applied
        counts = pdfbook.fix_table_cells(assembled, corrections)
        table = assembled["units"][0]["blocks"][0]
        self.assertEqual(table["rows"], [["اليمين", "من 1992-1994"]])
        self.assertEqual(table["cells"][0][0], {"text": "اليمين", "markup_text": "اليمين"})
        self.assertEqual(table["cells"][0][1]["text"], "من 1992-1994")
        self.assertEqual(counts, [1, 0])
        self.assertEqual(assembled["units"][0]["blocks"][1]["text"], "اليمينُ")  # only tables


class GlyphReadings(unittest.TestCase):
    def test_empty_reading_is_accepted(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "book.yaml").write_text(
                "source_sha256: abc\nglyphs:\n- font: JFFlat\n  gid: 3\n  text: ''\n  basis: running header\n",
                encoding="utf-8")
            data = textfix.load_book_data(folder, "abc")
            self.assertEqual([(g["font"], g["gid"], g["text"]) for g in data["glyphs"]], [("JFFlat", 3, "")])

    def test_missing_reading_is_refused(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "book.yaml").write_text(
                "source_sha256: abc\nglyphs:\n- font: JFFlat\n  gid: 3\n  basis: no text given\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                textfix.load_book_data(folder, "abc")


class CheckedPages(unittest.TestCase):
    def test_checked_pages_are_loaded_and_validated(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "book.yaml").write_text(
                "source_sha256: abc\nchecked_pages:\n- page: 7\n  basis: compared with the page image\n", encoding="utf-8")
            self.assertEqual([c["page"] for c in textfix.load_book_data(folder, "abc")["checked_pages"]], [7])
            (folder / "book.yaml").write_text("source_sha256: abc\nchecked_pages:\n- page: 7\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                textfix.load_book_data(folder, "abc")


if __name__ == "__main__":
    unittest.main()
