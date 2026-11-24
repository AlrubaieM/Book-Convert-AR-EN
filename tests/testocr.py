import json
import os
from pathlib import Path
import tempfile
import unittest

import pymupdf

from scripts.ocr import normalize_ocr, ocr_page, uncertainty_items


class UncertaintyTests(unittest.TestCase):
    def test_all_sensitive_positions_are_retained(self):
        words = [{"text": "شيء،12,٣٤", "confidence": 79, "model": "ara", "bbox": [0, 0, 30, 10]}]
        issues = uncertainty_items(words, {"ara": "شيء،12,٣٤", "script/Arabic": "شيء ١٢ ٣٤"})
        kinds = [item["kind"] for item in issues]
        self.assertEqual(kinds.count("ocr-digit"), 2)
        self.assertEqual(kinds.count("ocr-comma"), 2)
        self.assertIn("ocr-final-hamza", kinds)
        self.assertIn("ocr-low-confidence", kinds)
        self.assertIn("ocr-disagreement", kinds)

    def test_agreement_does_not_hide_punctuation_differences(self):
        issues = uncertainty_items([], {"ara": "نص", "script/Arabic": "نص،"})
        self.assertIn("ocr-disagreement", [i["kind"] for i in issues])

    def test_fold_marks_and_contextual_yeh(self):
        self.assertEqual(normalize_ocr("كِتاب کبير یوم نهی"), "كتاب كبير يوم نهی")
        self.assertEqual(normalize_ocr("ﷺ ﷲ"), "ﷺ الله")

    def test_confidence_boundary_and_ambiguous_letters(self):
        words = [{"text": "نهی گ", "confidence": 80}]
        kinds = [i["kind"] for i in uncertainty_items(words, {})]
        self.assertIn("ocr-look-alike", kinds)
        self.assertNotIn("ocr-low-confidence", kinds)

    def test_nonblank_page_with_missing_tool_blocks(self):
        with pymupdf.open() as doc, tempfile.TemporaryDirectory() as directory:
            page = doc.new_page()
            page.draw_rect(pymupdf.Rect(30, 30, 100, 100), fill=(0, 0, 0))
            with self.assertRaisesRegex(RuntimeError, "preflight"):
                ocr_page(page, Path(directory), {})

    def test_blank_page_is_not_missing_text(self):
        with pymupdf.open() as doc, tempfile.TemporaryDirectory() as directory:
            result = ocr_page(doc.new_page(), Path(directory), {})
            self.assertTrue(result["blank"])
            self.assertFalse(result["issues"])


@unittest.skipUnless(os.environ.get("SLOW_OCR") == "1", "set SLOW_OCR=1 for actual dual-model OCR")
class RealRasterTests(unittest.TestCase):
    def test_arabic_image_only_pdf(self):
        preflight = json.loads(Path("work/session/preflight.json").read_text(encoding="utf-8"))
        with pymupdf.open() as source, pymupdf.open() as raster, tempfile.TemporaryDirectory() as directory:
            page = source.new_page(width=500, height=300)
            page.insert_htmlbox(pymupdf.Rect(35, 30, 465, 270),
                                '<div dir="rtl" style="font-size:32px;line-height:1.7">المادة الأولى<br>هذا كتاب في العلم<br>رقم 123 شيء،</div>')
            image = page.get_pixmap(dpi=300)
            scanned = raster.new_page(width=500, height=300)
            scanned.insert_image(scanned.rect, stream=image.tobytes("png"))
            self.assertEqual(scanned.get_text(), "")
            result = ocr_page(scanned, Path(directory), preflight)
            self.assertFalse(result["blank"])
            self.assertEqual(set(result["readers"]), {"ara", "script/Arabic"})
            for text in result["readers"].values():
                self.assertIn("المادة", text)
                self.assertIn("العلم", text)
            self.assertTrue(result["words"])
            self.assertTrue(result["lines"])
            self.assertTrue(Path(result["render"]).is_file())
            self.assertTrue(any(i["kind"] in {"ocr-digit", "ocr-unread-ink-band"}
                                for i in result["issues"]))


if __name__ == "__main__":
    unittest.main()
