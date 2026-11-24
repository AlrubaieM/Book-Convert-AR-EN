import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.bookindex import build_index


class BookIndexTests(unittest.TestCase):
    def test_indexes_exact_markdown_locations_and_nested_sections(self):
        with TemporaryDirectory() as directory:
            book = Path(directory) / "An English Book.md"
            book.write_text(
                '# Book\n\n<a id="pdf-page-1"></a>\n\n## صفحة PDF 1\n\n'
                '<div dir="rtl">\n\n### مقدمة\n\n```\n### literal\n```\n\n'
                '<a id="p1-note1"></a>(١) Note\n\n</div>\n\n'
                '<a id="pdf-page-2"></a>\n\n## صفحة PDF 2\n\n'
                '<div dir="rtl">\n\n#### تفاصيل\n\n<table><tr><td>A</td></tr></table>\n\n</div>\n\n'
                '<a id="pdf-page-3"></a>\n\n## صفحة PDF 3\n\n'
                '<div dir="rtl">\n\n### خاتمة\n\n</div>\n',
                encoding="utf-8",
            )
            index = build_index(book, [None, "ب", None], [], "source-hash")
            self.assertEqual(index["markdown"]["sha256"], hashlib.sha256(book.read_bytes()).hexdigest())
            sections = index["sections"]
            self.assertEqual([section["title"] for section in sections], ["مقدمة", "تفاصيل", "خاتمة"])
            self.assertEqual(sections[0]["pdf_page_range"], [1, 2])
            self.assertEqual(sections[1]["parent_id"], sections[0]["id"])
            self.assertEqual(index["markdown"]["file"], book.name)
            self.assertEqual(sections[1]["target"], "An%20English%20Book.md#pdf-page-2")
            self.assertEqual(index["objects"][0]["target"], "An%20English%20Book.md#p1-note1")
            self.assertNotIn("image", index["pages"][1])
            self.assertEqual(index["pages"][1]["printed_label"], "ب")
            self.assertEqual([(item["kind"], item["pdf_page"]) for item in index["objects"]],
                             [("footnote", 1), ("table", 2)])
            for section in sections:
                line = book.read_text(encoding="utf-8").splitlines()[section["markdown_lines"][0] - 1]
                self.assertTrue(line.endswith(section["title"]))
