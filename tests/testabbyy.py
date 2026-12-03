"""scripts/abbyy.py: FineReader runs are split at separator markers, checked, cached per page and turned
into OCR lines (FineReader itself is stubbed)."""

from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import abbyy  # noqa: E402
import pymupdf  # noqa: E402
from ocr import normalize_ocr  # noqa: E402

PAGE_TEXT = {1: "الفقرة الأولى\r\nالمادة (١٢٠)", 2: "", 3: "نص الصفحة الثالثة", 5: "الخامسة"}


def numbered_pdf(path: Path, count: int) -> Path:
    doc = pymupdf.open()
    for n in range(1, count + 1):
        page = doc.new_page(width=400, height=600)
        page.insert_text((50, 50 + n * 40), f"PAGE {n}", fontsize=20)
    doc.save(path)
    return path


def answer(numbers: list[int]) -> str:
    """What FineReader writes for these pages: each after its separator marker (none for one page)."""
    if len(numbers) == 1:
        return PAGE_TEXT.get(numbers[0], f"صفحة {numbers[0]}")
    return "".join(f"QXSEP {i:04d}\n{PAGE_TEXT.get(n, f'صفحة {n}')}\n" for i, n in enumerate(numbers, 1))


class AbbyyTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.pdf = numbered_pdf(self.dir / "book.pdf", 6)
        self.runs = []

    def tearDown(self):
        self.temp.cleanup()

    def fake_run(self, plan):
        def run(executable, pdf, out, pages):
            sent = pymupdf.open(pdf)
            self.assertEqual(sent[-1].get_text().strip(), "")  # images only: no text layer reaches FineReader
            numbers = plan[len(self.runs)]
            self.runs.append(numbers)
            self.assertEqual(len(sent), len(numbers) * (2 if len(numbers) > 1 else 1))  # + separator pages
            text = answer(numbers)
            out.write_bytes(("﻿" + text).encode("utf-8"))
            return None
        return run

    def read(self, numbers, plan, cache="cache"):
        with mock.patch.object(abbyy, "_run", self.fake_run(plan)):
            return abbyy.read_pages(self.pdf, "x" * 64, numbers, "FineReaderOCR.exe", self.dir / cache, log=lambda _: 0)

    def test_pages_map_back_at_markers_and_are_cached_per_page(self):
        with mock.patch.object(abbyy, "BATCH", 2):
            pages = self.read([5, 1, 3, 2], [[1, 2], [3, 5]])
            self.assertEqual(pages, {1: ["الفقرة الأولى", "المادة (١٢٠)"], 2: [], 3: ["نص الصفحة الثالثة"],
                                     5: ["الخامسة"]})
            self.assertEqual(self.runs, [[1, 2], [3, 5]])
            self.runs = []
            more = self.read([1, 2, 3, 5, 6], [[6]], cache="cache")  # only the new page is read
        self.assertEqual(more[6], ["صفحة 6"])
        self.assertEqual(self.runs, [[6]])
        self.assertEqual(len(list((self.dir / "cache").glob("*.json"))), 5)

    def test_lost_markers_fall_back_to_one_page_per_run(self):
        def flaky(executable, pdf, out, pages):
            count = len(pymupdf.open(pdf))
            out.write_text("نص بلا علامات" if count > 1 else "صفحة وحدها", encoding="utf-8")
            return None
        with mock.patch.object(abbyy, "BATCH", 3), mock.patch.object(abbyy, "_run", flaky):
            pages = abbyy.read_pages(self.pdf, "y" * 64, [1, 2, 3], "FineReaderOCR.exe", self.dir / "c2", log=lambda _: 0)
        self.assertEqual(pages, {1: ["صفحة وحدها"], 2: ["صفحة وحدها"], 3: ["صفحة وحدها"]})

    def test_a_failed_page_is_not_cached_and_is_reported(self):
        with mock.patch.object(abbyy, "BATCH", 1), \
                mock.patch.object(abbyy, "_run", lambda *a: "FineReader wrote no text"):
            pages = abbyy.read_pages(self.pdf, "z" * 64, [1, 2], "FineReaderOCR.exe", self.dir / "c3", log=lambda _: 0)
        self.assertEqual(set(pages), {"error"})
        self.assertFalse((self.dir / "c3").exists())

    def test_split_needs_every_marker_in_order(self):
        self.assertEqual(abbyy._split_pages("QXSEP 0001\nأ\nQXSEP 0002\nQXSEP-0003\nب", 3), [["أ"], [], ["ب"]])
        self.assertIsNone(abbyy._split_pages("QXSEP 0001\nأ\nQXSEP 0003\nب", 3))  # a marker lost: never shift text
        self.assertEqual(abbyy._split_pages("أ\nب\fج", 1), [["أ", "ب", "ج"]])  # one page: the whole text

    def test_text_must_decode_cleanly(self):
        self.assertEqual(abbyy._decode("﻿نص\r\n".encode("utf-16")), "نص\n")
        self.assertEqual(abbyy._decode("﻿نص".encode("utf-8")), "نص")
        self.assertIsNone(abbyy._decode(b"\xc3\x28 broken"))

    def test_page_lines_use_the_body_size_and_each_starts_a_paragraph(self):
        lines = abbyy.page_lines(["المادة (١٢٠)", " ", "نص"], pymupdf.Rect(0, 0, 400, 600), normalize_ocr, 15.0)
        self.assertEqual([l["text"] for l in lines], ["المادة (120)", "نص"])
        self.assertTrue(all(l["source"] == "ocr" and l["ocr_engine"] == "abbyy" and l["paragraph_start"]
                            and l["size"] == 15.0 for l in lines))
        self.assertGreaterEqual(lines[1]["top"] - lines[0]["top"], 2.5 * 15.0)
        many = abbyy.page_lines([f"فقرة {n}" for n in range(80)], pymupdf.Rect(0, 0, 400, 600), normalize_ocr, 15.0)
        self.assertLess(many[-1]["bottom"], 600)

    def test_a_broken_source_never_raises(self):
        result = abbyy.read_pages(self.dir / "missing.pdf", "w" * 64, [1], "FineReaderOCR.exe", self.dir / "c4",
                                  log=lambda _: 0)
        self.assertIn("error", result)

    def test_finereader_starts_hidden(self):
        options = abbyy._hidden()
        if sys.platform == "win32":
            self.assertEqual(options["startupinfo"].wShowWindow, 0)


if __name__ == "__main__":
    unittest.main()
