from io import BytesIO
import unittest

import pymupdf
from PIL import Image

from scripts.scanlayer import invisible_scan_pages


class InvisibleScanTests(unittest.TestCase):
    def test_skips_only_full_page_scans_with_no_visible_text(self):
        image = BytesIO()
        Image.new("RGB", (32, 32), "white").save(image, format="PNG")
        with pymupdf.open() as doc:
            for kind in ("hidden-scan", "mixed", "small-image", "no-text"):
                page = doc.new_page(width=200, height=200)
                box = pymupdf.Rect(0, 0, 20, 20) if kind == "small-image" else page.rect
                page.insert_image(box, stream=image.getvalue())
                if kind != "no-text":
                    page.insert_text((30, 50), "OCR layer", render_mode=3)
                if kind == "mixed":
                    page.insert_text((30, 80), "Visible text")
            self.assertEqual(invisible_scan_pages(doc), {1})
