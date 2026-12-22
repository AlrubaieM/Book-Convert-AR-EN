"""vault/vault.py: search, read, cite, chunks, database, article index and check on a two-page sample book."""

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

[^1-1]: انظر: كتاب المصادر، ص 10، والمادة الثالثة من هذا النظام.

<a id="page-2" data-printed-page="6"></a>

<a id="s1-1"></a>

### التعويض عن الضرر

يُستحق التعويض عن الضرر المعنوي ⟦OCR⟧متى ثبت⟦/OCR⟧ وقوعه وفق المادة (120) من نظام المعاملات المدنية.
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

    def test_label_paragraph_joins_the_block_after_it(self):
        class Fake:
            lines = ["الشرح:", "", "نص الشرح كاملًا هنا.", "", "فقرة أخرى."]
        sec = {"id": "s1"}
        items = [("paragraph", 1, 1, sec, "الشرح:", "b1"), ("paragraph", 3, 3, sec, "نص الشرح كاملًا هنا.", "b2"),
                 ("paragraph", 5, 5, sec, "فقرة أخرى.", "b3")]
        out = vault.join_labels(Fake(), items)
        self.assertEqual([(o[1], o[2]) for o in out], [(1, 3), (5, 5)])
        self.assertEqual(out[0][4], "الشرح:\n\nنص الشرح كاملًا هنا.")
        self.assertTrue(vault.is_label("سلطة المحكمة التقديرية في هذه المادة:"))
        self.assertTrue(vault.is_label("التعليق"))
        self.assertFalse(vault.is_label("هذه فقرة طويلة تنتهي بنقطتين لكنها تشرح أمرًا كاملًا ولا تعلن ما بعدها فقط وتستمر:"))

    def test_check_flags_extra_files_and_edits(self):
        self.assertIn("chunks.jsonl: missing from the vault", vault.check(self.vault))
        for name in ("chunks.jsonl", "vault_mcp.py", "START-HERE.md", "AGENTS.md", "CLAUDE.md", "AI-INSTRUCTIONS.md",
                     "CASE-ANALYSIS.md", "VAULT-GUIDE.pdf"):
            (self.root / name).write_text("", encoding="utf-8")
        vault.build_db(self.vault)
        vault.build_layout(self.vault)
        self.assertEqual(vault.check(self.vault), [])
        (self.root / "notes.txt").write_text("x", encoding="utf-8")
        md = self.root / "Test Book" / "Test Book.md"
        md.write_text(MARKDOWN + "x\n", encoding="utf-8", newline="\n")
        problems = vault.check(vault.Vault(self.root))
        self.assertTrue(any("notes.txt" in p for p in problems), problems)
        self.assertTrue(any("edited" in p for p in problems), problems)
        self.assertTrue(any("vault.db: Test Book changed" in p for p in problems), problems)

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

    def test_find_articles_reads_numbers_ordinals_lists_and_laws(self):
        found = lambda text: [(r["article"], r["label"], r["law"]) for r in vault.find_articles(text)]  # noqa: E731
        self.assertEqual(found("طبقاً للمادة (120) من نظام المعاملات المدنية السعودي"),
                         [(120, "120", "نظام المعاملات المدنيه السعودي")])
        self.assertEqual(found("المادة )السابعة والستين بعد المائة( من هذا النظام"),
                         [(167, "السابعه والستين بعد المائه", "هذا النظام")])
        self.assertEqual([a for a, _, _ in found("المواد (41-40-39) من نظام الأسلحة، والمادة (50) من ذلك النظام.")],
                         [41, 40, 39, 50])
        self.assertEqual(found("وفق المادة (13/ ب) من نظام ديوان المظالم الصادر بالمرسوم")[0][1:],
                         ("13/ب", "نظام ديوان المظالم"))
        self.assertEqual(found("المادة الحادية عشرة"), [(11, "الحاديه عشره", None)])
        self.assertEqual(found("المادة 16 منه")[0][2], "منه")
        self.assertEqual(found("في المادة المدنية والمادة 1971م"), [])
        self.assertEqual(vault.law_key("نظام المعاملات المدنية السعودي"), "نظام المعاملات المدنيه")
        for raw, name in {"نظام مكافحه المخدرات من اختصاص وزاره": "نظام مكافحه المخدرات",
                          "قواعد المرافعات والاجراءات امام ديوان المظالم يتم":
                              "قواعد المرافعات والاجراءات امام ديوان المظالم",
                          "نظام مكافحه غسل الاموال وتتعلق": "نظام مكافحه غسل الاموال",
                          "نظام ونصها": "نظام", "القانون 10 90 المورخ": "القانون 10 90"}.items():
            self.assertEqual(vault.law_name(raw), name, raw)

    def test_keyword_retrieval_ranks_any_word_from_the_database(self):
        vault.build_db(self.vault)
        hits = vault.keyword_search(self.vault, "التعويض كلمةغيرموجودة", self.vault.books, limit=5)
        self.assertTrue(hits)
        self.assertTrue(all("تعويض" in vault.normalize(h["snippet"]) for h in hits))
        self.assertEqual([h["score"] for h in hits], sorted((h["score"] for h in hits), reverse=True))
        scan = {tuple(h["citation"]["markdown_lines"]) for h in vault.search(self.vault, "التعويض", self.vault.books, limit=0)}
        self.assertTrue({tuple(h["citation"]["markdown_lines"]) for h in hits} <= scan)
        self.assertEqual(vault.keyword_search(self.vault, "كلمةغيرموجودة", self.vault.books), [])

    def test_database_matches_scan_search_and_indexes_articles(self):
        result = vault.build_db(self.vault)
        self.assertEqual((result["books"], result["written"]), (1, ["Test Book"]))
        self.assertEqual(vault.build_db(self.vault)["written"], [])  # unchanged books are kept
        for query in ("التعويض الضرر", '"أركان ثلاثة"', "حق", "الالتزام التعويض"):
            for any_word in (False, True):
                scan = vault.search(self.vault, query, self.vault.books, any_word=any_word)
                fast = vault.db_search(self.vault, query, self.vault.books, any_word=any_word)
                self.assertEqual([h["citation"] for h in scan], [h["citation"] for h in fast], query)
        hits = vault.articles(self.vault, article=120, law="المعاملات المدنية")["passages"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["citation"]["markdown_lines"], [19, 19])
        self.assertEqual(hits[0]["citation"], self.vault.books[0].citation(19, 19, text=hits[0]["citation"]["text"])
                         | {"text": hits[0]["citation"]["text"]})
        laws = {r["law"]: r["references"] for r in vault.articles(self.vault)["laws"]}
        self.assertEqual(laws, {"نظام المعاملات المدنيه": 1, "(law not named)": 1})  # «هذا النظام» in a book on no law
        self.assertEqual([t["section_id"] for t in vault.topics(self.vault, "الضرر")], ["s1-1"])
        self.assertEqual(vault.query_sql(self.vault, "SELECT count(*) FROM books")["rows"], [[1]])
        near = vault.related(self.vault, self.vault.books[0], line=19)
        self.assertEqual(near["articles"], [{"article": "120", "law": "نظام المعاملات المدنيه"}])
        self.assertEqual(near["same_articles"], [])  # no other passage cites article 120
        with self.assertRaises(vault.VaultError):
            vault.related(self.vault, self.vault.books[0], block="b99")
        with self.assertRaises(vault.VaultError):
            vault.query_sql(self.vault, "DELETE FROM books")

    def test_law_comes_from_heading_or_title_when_the_text_does_not_name_it(self):
        self.assertEqual(vault.resolve_law({"law": "هذا النظام"}, ["أحكام عامة"], "شرح نظام المعاملات المدنية"),
                         ("نظام المعاملات المدنيه", "book title"))
        self.assertEqual(vault.resolve_law({"law": None}, ["المواد في نظام الإثبات السعودي"], "كتاب"),
                         ("نظام الاثبات", "section heading"))
        self.assertEqual(vault.resolve_law({"law": "نظام العمل"}, [], "شرح نظام المعاملات المدنية"),
                         ("نظام العمل", "text"))

    def test_layout_parts_rebuild_the_book_exactly(self):
        book = self.vault.books[0]
        spans = vault.part_spans(book, limit=200)  # tiny parts: the sample book is cut several times
        self.assertGreater(len(spans), 1)
        self.assertEqual(spans[0][0], 1)
        self.assertEqual(spans[-1][1], book.total_lines)
        self.assertTrue(all(a == z + 1 for (_, z), (a, _) in zip(spans, spans[1:])))
        result = vault.build_layout(self.vault)
        self.assertEqual(result["parts"], 1)
        part = (self.root / "Test Book" / "parts" / "part-001.md").read_text(encoding="utf-8").split("\n")
        self.assertIn("Line L of this part is line L+-2 of the book", part[0])
        self.assertEqual(part[2:-1], book.lines[:book.total_lines])  # line L of the part = line L-2 of the book
        readme = (self.root / "Test Book" / "README.md").read_text(encoding="utf-8")
        self.assertIn("[part-001](parts/part-001.md)", readme)
        self.assertIn("Test Book/README.md", (self.root / "llms.txt").read_text(encoding="utf-8"))
        index = __import__("json").loads((self.root / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([s["id"] for s in index["books"][0]["sections"]], ["s1", "s1-1"])
        self.assertEqual(index["books"][0]["sections"][1]["part"], "parts/part-001.md")
        self.assertEqual(vault.build_layout(self.vault)["files_written"], 0)  # nothing changed, nothing written
        (self.root / "Test Book" / "parts" / "part-001.md").write_text("edited", encoding="utf-8")
        self.assertTrue(any("part-001.md differs" in p for p in vault.layout_problems(self.vault)))


class WordlessPassages(unittest.TestCase):
    """2026-12-15: lone bullets, stray letters and empty comments are not passages."""

    def test_text_without_words_is_not_a_passage(self):
        for text in ("•", "ه", "1", "0.", "<!-- -->", "(1)", "[^3-1]", "⟦OCR⟧ه⟦/OCR⟧"):
            self.assertFalse(vault.has_words(text), text)
        for text in ("على", "2023", "المادة 5", "⟦TRANSCRIBED⟧نص محفوظ⟦/TRANSCRIBED⟧"):
            self.assertTrue(vault.has_words(text), text)


if __name__ == "__main__":
    unittest.main()
