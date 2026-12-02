"""vault/vault.py: search, read, cite, chunks and check on a two-page sample book."""

from __future__ import annotations

import importlib.util
import io
import json
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bundle  # noqa: E402

spec = importlib.util.spec_from_file_location("vault", ROOT / "vault" / "vault.py")
vault = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)

MARKDOWN = """# كتاب التجربة

<a id="page-1" data-printed-page="5"></a>

<a id="s1"></a>

## الفصل الأول: الالتزام

يقوم الالتزام على أركانٍ ثلاثة[^1-1].

[^1-1]: انظر: كتاب المصادر، ص 10.

<a id="page-2" data-printed-page="6"></a>

<a id="s1-1"></a>

### التعويض عن الضرر

يُستحق التعويض عن الضرر المعنوي ⟦OCR⟧متى ثبت⟦/OCR⟧ وقوعه.
"""


def structure() -> dict:
    lines = MARKDOWN.split("\n")

    def block(i, kind, a, b, section, page):
        text = "\n".join(lines[a - 1:b])
        return {"id": f"b{i}", "kind": kind, "section_id": section, "pdf_pages": [page, page],
                "printed_pages": [str(page + 4)] * 2, "markdown_lines": [a, b], "text_source": "native",
                "sha256": sha256(text.encode("utf-8")).hexdigest()}

    page = {"reader": "primary", "ocr_checked": True, "ocr_lines": 0, "ocr_words_inserted": 0,
            "repaired_words": 0, "gaps": 0, "furniture_lines_removed": 0, "content_sha256": "0" * 64,
            "printed_label_source": "printed-folio", "text_source": "native"}
    return {"schema": "book-bundle/structure-v3", "schema_version": 3,
            "converter": {"name": "t", "version": "0", "route": "C", "code_sha256": "0" * 64},
            "document": {"title": "كتاب التجربة", "title_en": "Test Book", "title_source": "option", "language": "ar",
                         "direction": "rtl", "source": {"file_name": "t.pdf", "sha256": "1" * 64, "bytes": 1,
                                                        "kind": "pdf", "page_count": 2}},
            "markdown": {},
            "pages": [{**page, "pdf_page": 1, "printed_label": "5", "anchor": "#page-1", "markdown_lines": [3, 12],
                       "ocr_agreement": 0.95, "status": "verified"},
                      {**page, "pdf_page": 2, "printed_label": "6", "anchor": "#page-2", "markdown_lines": [13, 19],
                       "ocr_agreement": 0.7, "status": "review"}],
            "sections": [{"id": "s1", "title": "الفصل الأول: الالتزام", "level": 2, "kind": "heading", "parent_id": None,
                          "anchor": "#s1", "markdown_lines": [5, 19], "heading_line": 7, "heading_source": "t"},
                         {"id": "s1-1", "title": "التعويض عن الضرر", "level": 3, "kind": "heading", "parent_id": "s1",
                          "anchor": "#s1-1", "markdown_lines": [15, 19], "heading_line": 17, "heading_source": "t"}],
            "blocks": [block(1, "paragraph", 9, 9, "s1", 1), block(2, "footnote", 11, 11, "s1", 1),
                       block(3, "paragraph", 19, 19, "s1-1", 2)],
            "objects": [{"kind": "footnote", "id": "1-1", "label": "1", "block_id": "b2", "pdf_page": 1,
                         "section_id": "s1", "markdown_lines": [11, 11]}],
            "repairs": {"learned_glyphs": [], "profile_glyphs": [], "diacritics": {}, "ocr_lines": 0, "gaps": 0},
            "quality": {"summary": {}}}


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name) / "out"
        bundle.write_bundle(self.root / "Test Book", "Test Book.md", MARKDOWN, structure())
        bundle.catalog(self.root)
        shutil.copyfile(ROOT / "vault" / "vault.py", self.root / "vault.py")
        self.vault = vault.Vault(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = vault.main(["--vault", str(self.root), *args])
        return code, out.getvalue()

    def test_normalize_ignores_diacritics_and_letter_variants(self):
        self.assertEqual(vault.normalize("يُستحقّ الإلتزامَ"), vault.normalize("يستحق الالتزام"))
        self.assertEqual(vault.normalize("مسؤولية مدرسة على"), "مسووليه مدرسه علي")

    def test_search_finds_paragraph_with_citation(self):
        hits = vault.search(self.vault, "التعويض الضرر المعنوي", self.vault.books, kinds={"paragraph"})
        self.assertEqual(len(hits), 1)
        cite = hits[0]["citation"]
        self.assertEqual(cite["markdown_lines"], [19, 19])
        self.assertEqual(cite["pdf_pages"], [2, 2])
        self.assertEqual(cite["printed_pages"], ["6", "6"])
        self.assertEqual(cite["section_path"], ["الفصل الأول: الالتزام", "التعويض عن الضرر"])
        self.assertTrue(cite["uncertain"])  # review page and ⟦OCR⟧ text
        self.assertIn("UNCERTAIN", cite["text"])

    def test_phrase_must_be_together(self):
        self.assertEqual(vault.search(self.vault, '"الضرر يستحق"', self.vault.books), [])
        self.assertTrue(vault.search(self.vault, '"أركان ثلاثة"', self.vault.books))

    def test_read_section_adds_footnotes_and_cleans_markup(self):
        code, out = self.run_cli("read", "Test", "--lines", "9", "--json")
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertEqual(result["text"], "يقوم الالتزام على أركانٍ ثلاثة[^1-1].")
        self.assertEqual([n["id"] for n in result["footnotes"]], ["1-1"])
        self.assertFalse(result["citation"]["uncertain"])
        code, out = self.run_cli("read", "كتاب التجربة", "--section", "s1-1")
        self.assertNotIn("<a id", out)

    def test_chunks_keep_sections_apart_and_carry_citations(self):
        chunks = list(vault.build_chunks(self.vault))
        self.assertEqual([c["kind"] for c in chunks], ["text", "footnote", "text"])
        self.assertEqual(chunks[2]["citation"]["section_id"], "s1-1")
        self.assertTrue(chunks[0]["context"].startswith("«كتاب التجربة» (Test Book)"))

    def test_check_flags_extra_files_and_edits(self):
        self.assertIn("chunks.jsonl: missing from the vault", vault.check(self.vault))
        for name in ("chunks.jsonl", "AI-INSTRUCTIONS.md", "VAULT-GUIDE.pdf"):
            (self.root / name).write_text("", encoding="utf-8")
        self.assertEqual(vault.check(self.vault), [])
        (self.root / "notes.txt").write_text("x", encoding="utf-8")
        md = self.root / "Test Book" / "Test Book.md"
        md.write_text(MARKDOWN + "x\n", encoding="utf-8", newline="\n")
        problems = vault.check(vault.Vault(self.root))
        self.assertTrue(any("notes.txt" in p for p in problems), problems)
        self.assertTrue(any("edited" in p for p in problems), problems)

    def test_lines_outside_the_book_are_refused(self):
        self.assertEqual(self.run_cli("cite", "1", "0")[0], 2)
        self.assertEqual(self.run_cli("cite", "1", "999")[0], 2)
        self.assertEqual(self.run_cli("read", "1", "--lines", "18-999")[0], 2)

    def test_printed_pages_skip_unlabelled_pages(self):
        book = self.vault.books[0]
        book.data["pages"][1]["printed_label"] = None
        self.assertEqual(book.citation(9, 19)["printed_pages"], ["5", "5"])
        self.assertIn("(printed p. 5)", book.citation(9, 19)["text"])
        book.data["pages"][0]["printed_label"] = None
        self.assertIsNone(book.citation(9, 19)["printed_pages"])

    def test_arabic_indic_digits_and_table_markup(self):
        self.assertEqual(vault.normalize("المادة ١٠٧ و۲"), "الماده 107 و2")
        cell = "<table><tr><td>قليل<br>الأهمية</td><td>&quot;نص&quot;</td></tr></table>"
        self.assertEqual(vault.normalize(cell), "قليل الاهميه نص")
        self.assertNotIn("<", vault.clean(cell))

    def test_cite_cli(self):
        code, out = self.run_cli("cite", "1", "9")
        self.assertEqual(code, 0)
        self.assertIn("PDF p. 1 (printed p. 5)", out)


if __name__ == "__main__":
    unittest.main()
