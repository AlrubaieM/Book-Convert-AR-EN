"""Tests for the route C (hybrid) converter: book.py and its modules."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import booktools  # noqa: E402
import bundle  # noqa: E402
import glyphvote  # noqa: E402
import mdtext  # noqa: E402
import pdfbook  # noqa: E402
import textbook  # noqa: E402
import textfix  # noqa: E402

ROOT = SCRIPTS.parent


def glyph(text, gid, font="AXtManal", x=0.0):
    return {"text": text, "gid": gid, "font": font, "x0": x, "x1": x + 5, "top": 10, "bottom": 20}


def word_line(*words, font="AXtManal"):
    """A native line from words given as lists of (text, gid); glyphs laid out right to left."""
    glyphs, x = [], 500.0
    for n, word in enumerate(words):
        if n:
            glyphs.append(glyph(" ", 3, font, x)); x -= 5
        for text, gid in word:
            glyphs.append(glyph(text, gid, font, x)); x -= 5
    return {"text": "".join(g["text"] for g in glyphs), "glyphs": glyphs, "logical_glyphs": glyphs}


def ocr_word(text, glyphs):
    xs = [g["x0"] for g in glyphs] + [g["x1"] for g in glyphs]
    return {"text": text, "conf": 90.0, "bbox": [min(xs), 10, max(xs), 20], "line": [1, 1, 1]}


class MarkdownTextTests(unittest.TestCase):
    def test_escape_keeps_footnote_references_and_plain_brackets(self):
        self.assertEqual(mdtext.escape("قال[^3] (انظر [سورة النساء])"), "قال[^3] (انظر [سورة النساء])")
        self.assertEqual(mdtext.escape("a*b_c <b> &amp;"), "a\\*b\\_c \\<b> \\&amp;")
        self.assertEqual(mdtext.escape("[نص](رابط)"), "\\[نص](رابط)")

    def test_block_start_neutralises_markdown_syntax(self):
        self.assertEqual(mdtext.block_start("# عنوان"), "\\# عنوان")
        self.assertEqual(mdtext.block_start("1. أولا"), "1\\. أولا")
        self.assertEqual(mdtext.block_start("- بند"), "\\- بند")
        self.assertEqual(mdtext.block_start("أ- بند"), "أ- بند")

    def test_normalize_applies_v17_rules_only(self):
        self.assertEqual(mdtext.normalize("\u200fسنة ١٤٤١هـ  الإداريـــة"), "سنة 1441هـ الإدارية")


class GlyphVoteTests(unittest.TestCase):
    def test_pair_reading_is_learned_from_consistent_votes_and_applied(self):
        votes = glyphvote.GlyphVotes()
        # «�ص» (glyphs 122+126) is «س» in every word; three agreeing observations
        for _ in range(3):
            line = word_line([("ن", 70), ("\ufffd", 122), ("ص", 126), ("ت", 45)])
            votes.observe(line, [ocr_word("نست", line["glyphs"])], 1)
        rules = votes.rules()
        ident = (("AXtManal", 122, "\ufffd"), ("AXtManal", 126, "ص"))
        self.assertEqual(rules[ident]["text"], "س")
        fixed, used = glyphvote.apply(word_line([("ا", 1), ("\ufffd", 122), ("ص", 126)]), rules)
        self.assertEqual(fixed["text"], "اس")
        self.assertEqual(used, [ident])

    def test_known_letter_needs_a_strong_majority(self):
        votes = glyphvote.GlyphVotes()
        for _ in range(20):  # the glyph usually reads correctly
            line = word_line([("ي", 74), ("ن", 70)])
            votes.observe(line, [ocr_word("ين", line["glyphs"])], 1)
        for _ in range(4):  # OCR noise
            line = word_line([("ي", 74), ("ن", 70)])
            votes.observe(line, [ocr_word("بن", line["glyphs"])], 1)
        self.assertNotIn((("AXtManal", 74, "ي"),), votes.rules())

    def test_readable_punctuation_and_digits_are_never_relearned(self):
        votes = glyphvote.GlyphVotes()
        for _ in range(30):  # OCR reads every Arabic comma as a full stop
            line = word_line([("ه", 635), ("،", 1431)], font="SakkalMajalla")
            votes.observe(line, [ocr_word("ه.", line["glyphs"])], 1)
        self.assertEqual(votes.rules(), {})
        self.assertFalse(glyphvote.letter_change("ا،", "اء", 30, 30))
        self.assertFalse(glyphvote.letter_change("12", "17", 30, 30))
        self.assertTrue(glyphvote.letter_change("إل", "لإ", 30, 30))
        self.assertTrue(glyphvote.letter_change("(", "2", 25, 26))

    def test_font_defects_extend_to_other_hamza_letters_and_keep_marks(self):
        votes = glyphvote.GlyphVotes()
        for _ in range(20):  # «إا» → «إ» learned from enough votes
            line = word_line([("إ", 40), ("ا", 42), ("ن", 70)])
            votes.observe(line, [ocr_word("إن", line["glyphs"])], 1)
        for _ in range(12):  # «ان» is correct elsewhere, so the alternative explanation loses
            line = word_line([("م", 69), ("ا", 42), ("ن", 70)])
            votes.observe(line, [ocr_word("مان", line["glyphs"])], 1)
        for _ in range(3):  # «آا» seen too rarely to learn on its own
            line = word_line([("آ", 37), ("ا", 42), ("خ", 49), ("ر", 120)])
            votes.observe(line, [ocr_word("آخر", line["glyphs"])], 1)
        rules = votes.rules()
        fixed, _ = glyphvote.apply(word_line([("آ", 37), ("ا", 42), ("خ", 49), ("ر", 120)]), rules)
        self.assertEqual(fixed["text"], "آخر")
        self.assertEqual(glyphvote.reading_with_marks("لً", "لا"), "لاً")

    def test_diacritics_are_compared_out_but_hamza_is_kept(self):
        self.assertEqual(glyphvote.key("إِلَى"), "إلى")
        self.assertNotEqual(glyphvote.key("أن"), glyphvote.key("ان"))

    def test_apply_keeps_glyph_lists_shared(self):
        line = word_line([("أ", 38), ("ا", 42), ("ن", 70)])
        rules = {(("AXtManal", 38, "أ"), ("AXtManal", 42, "ا")): {"text": "أ"}}
        fixed, _ = glyphvote.apply(line, rules)
        self.assertEqual(fixed["text"], "أن")
        self.assertIs(fixed["glyphs"][0], fixed["logical_glyphs"][0])
        self.assertEqual(line["text"], "أان")  # the input line is not changed


class TextFixTests(unittest.TestCase):
    def test_impossible_tanween_and_doubled_marks(self):
        cases = {"أولًًا": "أولًا", "حالًات": "حالات", "لًابن": "لابن", "من لًا نبي": "من لا نبي",
                 "للتنازع إلًا أنه": "للتنازع إلا أنه",
                 "مهمًا": "مهمًا", "هدًى": "هدًى", "شيءٌ": "شيءٌ", "إنَّ اللهَ": "إنَّ اللهَ"}
        for source, expected in cases.items():
            self.assertEqual(textfix.fix_marks(source)[0], expected, source)

    def test_layout_text_restores_reading_order_and_alef_maqsura(self):
        cases = {"السابق، ص62-60.": "السابق، ص60-62.", "المواد (41-40-39) من": "المواد (39-40-41) من",
                 "ص 84-85": "ص 84-85", "ردمك: 978-603-8315-09-5": "ردمك: 978-603-8315-09-5",
                 "بتاريخ 1436/07/22": "بتاريخ 1436/07/22", "صحيفة الدعو￯": "صحيفة الدعوى",
                 "page 62-60": "page 62-60", "رقم 5.4-3": "رقم 5.4-3"}
        for source, expected in cases.items():
            self.assertEqual(textfix.fix_layout_text(source), expected, source)

    def test_corrections_can_match_whole_words_or_regular_expressions(self):
        page = {"number": 1, "lines": [{"text": "الباب با الحكم 1!1 ص 85-84", "source": "native"}]}
        report = textfix.apply_corrections([page], [
            {"find": "با", "replace": "بما", "whole_word": True, "file": "t"},
            {"find": r"\s*\d+!\d+", "replace": "", "regex": True, "file": "t"},
            {"find": r"ص (\d+)-(\d+)", "replace": r"ص \2-\1", "regex": True, "file": "t"}])
        self.assertEqual(page["lines"][0]["text"], "الباب بما الحكم ص 84-85")
        self.assertEqual([r["applied"] for r in report], [1, 1, 1])

    def test_mirrored_brackets_are_turned_only_when_the_whole_line_is_mirrored(self):
        cases = {"القسم الأول الالتزامات )الحقوق الشخصية(": "القسم الأول الالتزامات (الحقوق الشخصية)",
                 "المادة )120( من هذا النظام": "المادة (120) من هذا النظام",
                 "(الخطأ)و(الضرر)": "(الخطأ)و(الضرر)",  # already right
                 "قال )ج1( و(ب)": "قال (ج1) و(ب)",  # one mirrored pair beside a right one
                 "الرابع )عقود المشاركة( رقم (68845)": "الرابع (عقود المشاركة) رقم (68845)",
                 "abc )x(": "abc )x(",  # no Arabic
                 "المادة ((188)) من": "المادة ((188)) من"}
        for source, expected in cases.items():
            self.assertEqual(textfix.fix_brackets(source), expected, source)

    def test_profile_rules_need_matching_font_gid_and_text(self):
        rules = textfix.load_profile(ROOT / "config" / "glyph-profiles.yaml")
        line = word_line([("ا", 1), ("لَّلِّ", 1493)], font="BCDFEE+SakkalMajalla-Bold")
        fixed, used = textfix.apply_profile(line, rules)
        self.assertEqual(fixed["text"], "اللَّهِ")
        self.assertEqual(sum(used.values()), 1)
        other = word_line([("ا", 1), ("لَّلِّ", 1494)], font="SakkalMajalla-Bold")
        self.assertEqual(textfix.apply_profile(other, rules)[0]["text"], other["text"])
        icon = word_line([("\uf0ac", 5)], font="NVNXMT+FontAwesome")
        self.assertEqual(textfix.apply_profile(icon, rules)[0]["text"], "")


class AXtSequenceAndCorrectionTests(unittest.TestCase):
    def setUp(self):
        self.rules = textfix.load_profile(ROOT / "config" / "glyph-profiles.yaml")

    def test_lam_hamza_lam_alef_becomes_double_lam(self):
        for hamza, rest, expected in (("إ", [("د", 50), ("ا", 42), ("ر", 52), ("ة", 102)], "للإدارة"),
                                      ("أ", [("ف", 65), ("ر", 120), ("ا", 42), ("د", 50)], "للأفراد")):
            line = word_line([("ل", 68), (hamza, 40), ("لا", 201), *rest], font="MRWWOY+AXtManal")
            fixed, used = textfix.apply_profile(line, self.rules)
            self.assertEqual(fixed["text"], expected)
            self.assertEqual(sum(used.values()), 1)

    def test_real_words_are_left_alone(self):
        for word in ([("إ", 40), ("لا", 201)],                      # «إلا»
                     [("ل", 68), ("أ", 38), ("لا", 201), ("ء", 9)],  # «لألاء»
                     [("ل", 68), ("إ", 40), ("لا", 201)]):           # nothing after the ligature
            line = word_line(word, font="AXtManal")
            self.assertEqual(textfix.apply_profile(line, self.rules)[0]["text"], line["text"])
        other_font = word_line([("ل", 68), ("إ", 40), ("لا", 201), ("د", 50)], font="SakkalMajalla")
        self.assertEqual(textfix.apply_profile(other_font, self.rules)[0]["text"], other_font["text"])

    def test_final_corrections_are_bound_and_reported(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "book.yaml").write_text(
                'source_sha256: "' + "a" * 64 + '"\ncorrections:\n'
                '  - {page: 2, find: "فاعتب", replace: "فاعتبر"}\n  - {find: "غير موجود", replace: "x"}\n',
                encoding="utf-8")
            self.assertEqual(textfix.load_corrections(folder, "b" * 64), [])
            items = textfix.load_corrections(folder, "a" * 64)
        pages = [{"number": 1, "lines": [{"text": "فاعتب"}]},
                 {"number": 2, "lines": [{"text": "الفكرة فاعتب في"}, {"text": "فاعتب", "source": "ocr"}]}]
        report = textfix.apply_corrections(pages, items)
        self.assertEqual([r["applied"] for r in report], [1, 0])
        self.assertEqual(pages[1]["lines"][0]["text"], "الفكرة فاعتبر في")
        self.assertEqual(pages[0]["lines"][0]["text"], "فاعتب")      # other page untouched
        self.assertEqual(pages[1]["lines"][1]["text"], "فاعتب")      # OCR text never corrected


def text_line(text, top, *, font="QadiLinotype", size=16.0, x0=200, x1=280, **extra):
    glyphs = [{"text": c, "font": font, "gid": 1, "x0": x0, "x1": x1, "top": top, "bottom": top + size} for c in text]
    return {"text": text, "top": top, "bottom": top + size, "baseline": top + size, "x0": x0, "x1": x1,
            "size": size, "bold": False, "glyphs": glyphs, "logical_glyphs": glyphs, **extra}


class HeadingAndPageTests(unittest.TestCase):
    def test_two_and_three_line_titles_are_joined(self):
        page = {"number": 1, "width": 480, "height": 680, "lines": [
            text_line("المطلب الأول", 85, font_cue=True), text_line("الحماية القضائية", 110),
            text_line("نص المتن", 190, font="mylotus", size=15.5, x0=68, x1=411)]}
        self.assertEqual(pdfbook.merge_heading_lines([page]), 1)
        self.assertEqual(page["lines"][0]["text"], "المطلب الأول الحماية القضائية")
        self.assertTrue(page["lines"][1]["hidden"])
        self.assertFalse(page["lines"][2].get("hidden"))
        page = {"number": 2, "width": 480, "height": 680, "lines": [
            text_line("التمهيد", 314, font_cue=True), text_line("(المفاهيم الأساسية) تعريف الحماية", 345, x0=110, x1=370),
            text_line("للمتضرر في القضاء", 371, x0=130, x1=350)]}
        self.assertEqual(pdfbook.merge_heading_lines([page]), 2)
        self.assertEqual(page["lines"][0]["text"], "التمهيد (المفاهيم الأساسية) تعريف الحماية للمتضرر في القضاء")

    def test_contents_entries_are_not_joined_and_contents_pages_are_hidden(self):
        page = {"number": 3, "width": 480, "height": 680, "lines": [
            text_line("فهرس الموضوعات", 85, font_cue=True), text_line("مقدمة الجمعية 9", 110)]}
        self.assertEqual(pdfbook.merge_heading_lines([page]), 0)
        entries = [text_line(f"المطلب رقم {n}: عنوان 1{n}", 100 + 22 * n, font="mylotus", x0=70, x1=400)
                   for n in range(8)]
        contents = {"number": 6, "width": 480, "height": 680, "lines": entries}
        body = {"number": 7, "width": 480, "height": 680,
                "lines": [text_line("نص متصل في المتن بلا أرقام صفحات", 100 + 22 * n, x0=70, x1=400) for n in range(8)]}
        self.assertEqual(pdfbook.hide_contents_pages([contents, body]), [6])
        self.assertTrue(all(l["hidden"] for l in contents["lines"]))

    def test_plan_items_and_front_labels_are_demoted(self):
        body = dict(font="mylotus", size=15.5)
        plan = {"number": 13, "width": 480, "height": 680, "lines": [
            text_line("خطة البحث:", 86, x0=351, x1=411, bold=True, **body),
            text_line("الفصل الأول: الإطار الفقهي والنظامي لدعوى التعويض", 440, x0=68, x1=391, bold=True, **body),
            text_line("وفيه مبحثان:", 501, x0=332, x1=391, **body)]}
        end = {"number": 14, "width": 480, "height": 680, "lines": [
            text_line("الخاتمة:", 449, x0=352, x1=391, bold=True, **body)]}
        real = {"number": 15, "width": 480, "height": 680, "lines": [
            text_line("الفصل الأول: الإطار الفقهي", 300, x0=170, x1=310, bold=True, **body)]}  # centred
        colophon = {"number": 2, "width": 480, "height": 680, "lines": [
            text_line("للنشر والتوزيع وطلبات النسخ:", 414, x0=177, x1=305, size=14.0, bold=True, font="mylotus")]}
        result = pdfbook.demote_plan_and_front_labels([colophon, plan, end, real], 15.5)
        self.assertEqual(result, {"plan_items_demoted": 2, "front_labels_demoted": 1})
        self.assertFalse(plan["lines"][1]["bold"])
        self.assertFalse(end["lines"][0]["bold"])
        self.assertTrue(real["lines"][0]["bold"])  # the real, centred chapter heading stays
        self.assertTrue(plan["lines"][0]["bold"])  # «خطة البحث:» itself stays a heading
        self.assertFalse(colophon["lines"][0]["bold"])

    def test_run_in_heading_is_split_by_colour_but_plan_items_are_not(self):
        def coloured(text, colour, x):
            return [{"text": c, "font": "AXtManal", "gid": 1, "color": colour, "x0": x - n, "x1": x - n + 1,
                     "top": 100, "bottom": 116} for n, c in enumerate(text)]
        gold, black = (0.24, 0.38, 0.92, 0.02), (1.0,)
        body = [text_line("نص المتن الأسود الطويل " * 3, 200 + n, font="AXtManal") for n in range(5)]
        for line in body:
            for g in line["glyphs"]:
                g["color"] = black
        glyphs = coloured("الفرع الثالث: إيقاف التنفيذ:", gold, 400) + coloured(" إن الأصل في القرار الإداري أن يكون نافذاً من تاريخ صدوره", black, 370)
        runin = {**text_line("x", 100), "text": "".join(g["text"] for g in glyphs), "glyphs": glyphs, "logical_glyphs": glyphs}
        plan_glyphs = coloured("الفرع الأول:", gold, 400) + coloured(" القرار الإيجابي.", black, 388)
        plan = {**text_line("x", 130), "text": "".join(g["text"] for g in plan_glyphs), "glyphs": plan_glyphs,
                "logical_glyphs": plan_glyphs}
        page = {"number": 26, "width": 480, "height": 680, "lines": [runin, plan, *body]}
        self.assertEqual(pdfbook.split_run_in_headings([page]), 1)
        self.assertEqual(page["lines"][0]["text"], "الفرع الثالث: إيقاف التنفيذ:")
        self.assertTrue(page["lines"][1]["text"].startswith("إن الأصل"))
        self.assertEqual(page["lines"][2]["text"], "الفرع الأول: القرار الإيجابي.")

    def test_repeated_band_text_and_glyph_coded_verses(self):
        pages = [{"number": n, "width": 480, "height": 680, "lines": [
            text_line("نص المتن", 300), text_line("فهرس الموضوعات", 660 + (n == 3), size=14.0)]} for n in range(1, 6)]
        self.assertEqual(pdfbook.hide_repeated_band_text(pages), 5)
        self.assertFalse(pages[0]["lines"][0].get("hidden"))
        page = {"number": 11, "width": 480, "height": 680,
                "lines": [text_line("قال تعالى: ﴿ۆ ۆ ۈ ۈ ۇٴ ۋ ۋ ۅ﴾(1).", 300)]}
        self.assertEqual(pdfbook.mark_glyph_coded_runs([page]), 1)
        self.assertEqual(page["lines"][0]["text"], "قال تعالى: ﴿⟦?⟧﴾(1).")

    def test_number_groups_follow_printed_order_and_column_gaps_get_a_space(self):
        def glyph_at(text, x, font="AXtManal"):
            return {"text": text, "font": font, "gid": 1, "x0": x, "x1": x + 5, "top": 100, "bottom": 112}
        # stored «10/1415/2», printed left to right as «1415/2/10»
        xs = {"1": [10, 15], "4": [20], "5": [25]}
        printed = "1415/2/10"
        glyphs = [glyph_at(c, 10 + 5 * n) for n, c in enumerate(printed)]
        stored = [glyphs[i] for i in (7, 8, 6, 0, 1, 2, 3, 4, 5)]  # «10» «/» «1415» «/» «2» order, scrambled
        line = {"text": "".join(g["text"] for g in stored), "size": 12, "glyphs": stored, "logical_glyphs": stored}
        fixed, counts = pdfbook.printed_order(line)
        self.assertEqual(fixed["text"], printed)
        self.assertEqual(counts["number_groups"], 1)
        same, counts = pdfbook.printed_order({**line, "logical_glyphs": glyphs, "glyphs": glyphs, "text": printed})
        self.assertEqual(counts["number_groups"], 0)
        a = [glyph_at(c, 10 + 5 * n, "Avenir") for n, c in enumerate("m@q.sa")]
        b = [glyph_at(c, 120 + 5 * n, "Avenir") for n, c in enumerate("/ksa")]
        fixed, counts = pdfbook.printed_order({"text": "m@q.sa/ksa", "size": 9, "glyphs": a + b, "logical_glyphs": a + b})
        self.assertEqual(fixed["text"], "m@q.sa /ksa")
        self.assertEqual(counts["column_gaps"], 1)

    def test_number_words_keep_native_digits_instead_of_ocr(self):
        word = [{"text": c, "font": "AXtManal", "gid": 1, "x0": 100 - 5 * n, "x1": 105 - 5 * n, "top": 100,
                 "bottom": 112} for n, c in enumerate("1411/1ه�.")]
        line = {"text": "1411/1ه�.", "glyphs": word, "logical_glyphs": word}
        ocr = [{"text": "ها571.", "conf": 50, "bbox": [55, 100, 105, 112], "line": [1, 1, 1]}]
        fixed, n_ocr, n_gap, _ = pdfbook.ocr_patch(line, ocr)
        self.assertEqual((fixed["text"], n_ocr, n_gap), ("1411/1هـ.", 0, 0))

    def test_heading_overrides_become_decisions(self):
        page = {"number": 17, "width": 480, "height": 680, "lines": [text_line("التمهيد (المفاهيم الأساسية)", 314),
                                                                     text_line("نص", 400)]}
        overrides = [{"page": 17, "text": "التمهيد", "role": "heading", "level": 2, "file": "f"},
                     {"page": 17, "text": "نص", "role": "body", "file": "f"},
                     {"page": 3, "text": "غائب", "role": "body", "file": "f"}]
        decisions, report = pdfbook.heading_overrides([page], overrides)
        self.assertEqual(decisions["17:0"]["role"], "heading")
        self.assertEqual(decisions["17:1"], {"role": "body"})
        self.assertEqual(page["lines"][0]["heading_level"], 2)
        self.assertEqual([r["applied"] for r in report], [1, 1, 0])

    def test_supplied_transcription_replaces_or_inserts_lines(self):
        pages = [{"number": 1, "width": 480, "height": 680, "lines": [text_line("105", 140)]},
                 {"number": 2, "width": 480, "height": 680, "lines": [text_line("للنشر والتوزيع", 414)]}]
        supplied = [{"page": 1, "replace_page": True, "lines": ["العنوان", "المؤلف"], "basis": "b", "file": "f"},
                    {"page": 2, "before": "للنشر", "lines": ["الطبعة الأولى"], "basis": "b", "file": "f"},
                    {"page": 9, "lines": ["x"], "basis": "b", "file": "f"}]
        report = textfix.apply_supplied(pages, supplied, 15.5)
        self.assertEqual([r["applied"] for r in report], [2, 1, 0])
        self.assertTrue(pages[0]["lines"][0]["hidden"])
        self.assertEqual([l["text"] for l in pages[0]["lines"] if not l.get("hidden")], ["العنوان", "المؤلف"])
        self.assertEqual(pages[1]["lines"][0]["text"], "الطبعة الأولى")
        self.assertEqual(pages[1]["lines"][0]["source"], "supplied")


def axt_word(text, x=200.0):
    """Glyphs of one word, right to left, as the AXt text layer gives them (U+FFFD = unreadable glyph)."""
    return [{"text": c, "font": "AXtManal", "gid": 1, "x0": x - 5 * n, "x1": x + 5 - 5 * n, "top": 100,
             "bottom": 112} for n, c in enumerate(text)]


class UnreadableWordTests(unittest.TestCase):
    def test_constrained_fill_keeps_known_letters_and_puts_bowl_letter_after_kashida(self):
        word = axt_word("بالرف�ـص")
        self.assertEqual(pdfbook.constrained_fill(word, "بالرفض"), {5: "", 7: "ض"})
        self.assertIsNone(pdfbook.constrained_fill(word, "بالرفضص"))  # one letter too many
        self.assertIsNone(pdfbook.constrained_fill(word, "بالقبض"))  # a known letter differs

    def test_vote_needs_two_readings_and_no_tie(self):
        a, b = {1: "ض"}, {1: "ص"}
        self.assertEqual(pdfbook.vote_fill([a, None, a, b]), (True, a))
        self.assertEqual(pdfbook.vote_fill([a, b]), (False, a))
        self.assertEqual(pdfbook.vote_fill([a, b, a, b]), (False, a))
        self.assertEqual(pdfbook.vote_fill([None, None]), (False, None))

    def test_word_crop_reading_verifies_a_word_the_page_readings_split_on(self):
        glyphs = axt_word("بالرف�ـص")
        line = {"text": "".join(g["text"] for g in glyphs), "glyphs": glyphs, "logical_glyphs": glyphs}
        box = [160, 100, 205, 112]
        page_ara = [{"text": "بالرفضص.ء", "conf": 60, "bbox": box, "line": [1, 1, 1]}]
        page_script = [{"text": "بالرفض", "conf": 80, "bbox": box, "line": [1, 1, 1]}]
        alone, n_ocr, _, _ = pdfbook.ocr_patch(line, page_ara, page_script)
        self.assertEqual((alone["text"], n_ocr), ("⟦OCR⟧بالرفـض⟦/OCR⟧", 1))
        calls = []
        fixed, n_ocr, n_gap, log = pdfbook.ocr_patch(line, page_ara, page_script,
                                                     reread=lambda b: calls.append(b) or ["بالرفض.", "ن بالرفض"])
        self.assertEqual((fixed["text"], n_ocr, n_gap), ("بالرفـض", 0, 0))
        self.assertTrue(log[0]["both_models_agree"])
        self.assertEqual(len(calls), 1)

    def test_corrections_ignore_kashida(self):
        pages = [{"number": 15, "lines": [{"text": "ولا ⟦OCR⟧بالرفـــض،⟦/OCR⟧ ويستمر"}]}]
        report = textfix.apply_corrections(pages, [{"page": 15, "find": "⟦OCR⟧بالرفض،⟦/OCR⟧", "replace": "بالرفض،",
                                                    "file": "f"}])
        self.assertEqual(report[0]["applied"], 1)
        self.assertEqual(pages[0]["lines"][0]["text"], "ولا بالرفض، ويستمر")


class ParagraphTests(unittest.TestCase):
    def test_gap_ratio_is_learned_between_line_and_paragraph_spacing(self):
        lines, top = [], 100.0
        for n in range(30):
            lines.append(text_line("سطر من النص", top, size=16.0))
            top += 25.0 if n % 5 == 4 else 19.2
        pages = [{"number": 1, "width": 480, "height": 1200, "lines": lines}]
        self.assertAlmostEqual(pdfbook.paragraph_gap_ratio(pages, 16.0), 1.151, places=3)
        even = [{"number": 1, "width": 480, "height": 1200,
                 "lines": [text_line("سطر", 100 + 19.2 * n, size=16.0) for n in range(30)]}]
        self.assertEqual(pdfbook.paragraph_gap_ratio(even, 16.0), 1.5)

    def test_paragraph_overrides_merge_with_heading_decisions(self):
        page = {"number": 8, "width": 480, "height": 680, "lines": [text_line("فالقرار الضمني لا يكون", 200),
                                                                    text_line("بالرفـــض نستطيع", 220)]}
        decisions = {"8:0": {"role": "body"}}
        report = pdfbook.paragraph_overrides([page], [
            {"page": 8, "text": "فالقرار الضمني", "action": "break", "file": "f"},
            {"page": 8, "text": "بالرفض نستطيع", "action": "join", "file": "f"},
            {"page": 8, "text": "غائب", "action": "join", "file": "f"}], decisions)
        self.assertEqual(decisions, {"8:0": {"role": "body", "action": "break"}, "8:1": {"action": "join"}})
        self.assertEqual([r["applied"] for r in report], [1, 1, 0])

    def test_paragraph_entries_are_loaded_and_checked(self):
        import correct

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            pdf = folder / "b.pdf"
            pdf.write_bytes(b"%PDF-1.4 test")
            from hashlib import sha256
            digest = sha256(pdf.read_bytes()).hexdigest()
            (folder / "b.yaml").write_text("\n".join([
                f"source_sha256: {digest}", "paragraphs:",
                "  - {page: 8, text: فالقرار, action: break, basis: b}",
                "  - {page: 9, text: x, action: split}", ""]), encoding="utf-8")
            with self.assertRaises(ValueError):
                textfix.load_book_data(folder, digest)
            self.assertEqual(correct.check(folder / "b.yaml", pdf), ["paragraph 2: needs page, text and action break|join"])


class PageLabelTests(unittest.TestCase):
    def test_parse_assembler_ranges(self):
        self.assertEqual(pdfbook.parse_page_labels(["1-3 = 48-50", "5 = 52"]),
                         {1: "48", 2: "49", 3: "50", 5: "52"})

    def test_offset_is_inferred_only_with_support(self):
        import pymupdf

        doc = pymupdf.open()
        for _ in range(6):
            doc.new_page()
        labels, sources = pdfbook.printed_labels(doc, {2: "49", 3: "50", 4: "51"})
        self.assertEqual(labels, [None, "49", "50", "51", "52", "53"])
        self.assertEqual(sources[4], "inferred-offset")
        labels, _ = pdfbook.printed_labels(doc, {2: "49"})
        self.assertEqual(labels[4], None)


class ToolDiscoveryTests(unittest.TestCase):
    def test_xpdf_is_skipped_for_poppler(self):
        xpdf, poppler = Path("C:/Git/ucrt64/bin/pdftotext.exe"), Path("C:/Poppler/bin/pdftotext.exe")
        banners = {str(xpdf): "pdftotext version 4.06 [www.xpdfreader.com]", str(poppler): "pdftotext version 25.07.0\nCopyright 2005-2025 The Poppler Developers"}
        booktools.poppler.cache_clear()
        with mock.patch.object(booktools, "candidates", return_value=[xpdf, poppler]), \
                mock.patch.object(booktools, "_version", side_effect=lambda path, flag: banners[str(path)]):
            self.assertEqual(booktools.poppler("pdftotext")["path"], str(poppler))
        booktools.poppler.cache_clear()


class MarkdownIndexTests(unittest.TestCase):
    def test_sections_blocks_and_footnotes_have_exact_lines(self):
        text = "# كتاب\n\nمقدمة.[^1]\n\n## باب أول\n\nنص.\n\n| أ | ب |\n|---|---|\n| 1 | 2 |\n\n[^1]: حاشية.\n"
        sections, blocks, objects = textbook.index_markdown(text)
        self.assertEqual([(s["id"], s["level"], s["markdown_lines"]) for s in sections],
                         [("s1", 1, [1, 13]), ("s2", 2, [5, 13])])
        self.assertEqual([b["kind"] for b in blocks][:3], ["paragraph", "paragraph", "table"])
        self.assertIn("footnote", [o["kind"] for o in objects])

    def test_front_matter_is_not_a_heading_and_anchors_give_ids(self):
        text = '---\ntitle: "x"\n---\n\n<a id="q1"></a>\n\n## القاعدة الأولى:\n\nنص.\n'
        sections, blocks, _ = textbook.index_markdown(text)
        self.assertEqual([(s["id"], s["anchor"], s["markdown_lines"]) for s in sections], [("q1", "#q1", [5, 9])])
        self.assertEqual([b["kind"] for b in blocks], ["paragraph"])


class BundleTests(unittest.TestCase):
    def _structure(self):
        return {"schema": "book-bundle/structure-v3", "schema_version": 3,
                "converter": {"name": "t", "version": "0", "route": "C", "code_sha256": "0" * 64},
                "document": {"title": "كتاب", "title_en": "Book", "title_source": "option", "language": "ar",
                             "direction": "rtl", "source": {"file_name": "a.md", "sha256": "1" * 64, "bytes": 1, "kind": "md"}},
                "markdown": {}, "pages": [], "sections": [], "blocks": [], "objects": [],
                "repairs": {"learned_glyphs": [], "profile_glyphs": [], "diacritics": {}, "ocr_lines": 0, "gaps": 0},
                "quality": {"summary": {}}}

    def test_write_validate_and_refuse_overwrite(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "out" / "Book"  # support files go to <temp>/out-support
            bundle.write_bundle(target, "Book.md", "# كتاب\n", self._structure())
            self.assertEqual(bundle.validate_bundle(target), [])
            self.assertNotIn(b"\r", (target / "Book.md").read_bytes())
            with self.assertRaises(FileExistsError):
                bundle.write_bundle(target, "Book.md", "# كتاب\n", self._structure())
            bundle.write_bundle(target, "Book.md", "# كتاب آخر\n", self._structure(), force=True)
            self.assertIn("آخر", (target / "Book.md").read_text(encoding="utf-8"))

    def test_validation_catches_bad_lines_and_hashes(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "out" / "Book"  # support files go to <temp>/out-support
            bundle.write_bundle(target, "Book.md", "# كتاب\n", self._structure())
            data = json.loads((target / "structure.json").read_text(encoding="utf-8"))
            data["blocks"] = [{"id": "b1", "kind": "paragraph", "section_id": None, "markdown_lines": [1, 9],
                               "text_source": "native", "sha256": "2" * 64}]
            (target / "structure.json").write_text(json.dumps(data), encoding="utf-8")
            errors = bundle.validate_bundle(target)
            self.assertTrue(any("outside" in e for e in errors), errors)

    def test_bundle_holds_only_vault_files_and_support_goes_outside(self):
        with TemporaryDirectory() as temp:
            target = Path(temp) / "out" / "Book"
            bundle.write_bundle(target, "Book.md", "# كتاب\n", self._structure(), review={"x": 1},
                                support={"pages/page-0001.png": b"png"})
            self.assertEqual(sorted(p.name for p in target.iterdir()), ["Book.md", "structure.json"])
            support = bundle.support_dir(target)
            self.assertEqual(support, (Path(temp) / "out-support" / "Book").resolve())
            self.assertTrue((support / "review.json").is_file() and (support / "pages" / "page-0001.png").is_file())
            bundle.write_bundle(target, "Book.md", "# كتاب\n", self._structure(), force=True)
            self.assertEqual(list(support.iterdir()), [])  # the replaced bundle's support files go with it

    def test_project_output_support_root(self):
        self.assertEqual(bundle.support_root(ROOT / "output"), ROOT / "work" / "support")

    def test_crlf_markdown_is_rejected(self):
        with TemporaryDirectory() as temp, self.assertRaises(ValueError):
            bundle.write_bundle(Path(temp) / "Book", "Book.md", "# كتاب\r\n", self._structure())


class GarbledPageTests(unittest.TestCase):
    @staticmethod
    def _page(number, texts):
        return {"number": number, "lines": [{"text": t} for t in texts]}

    def test_page_still_unreadable_after_repair_is_garbled(self):
        page = self._page(1, ["\x01\x02 �", "(cid:12)(cid:13)", "��", "سطر"])
        self.assertEqual(pdfbook.garbled_pages([page], set()), {1})

    def test_repaired_page_and_scanned_page_are_not_garbled(self):
        # After glyph voting turned «�ص» into letters, the page reads; it keeps its native text.
        good = self._page(1, ["لتسيير المرفق", "مستمراً", "وسوف", "ليس"])
        scan = self._page(2, ["�"] * 4)
        self.assertEqual(pdfbook.garbled_pages([good, scan], {2}), set())

    def test_mostly_arabic_page_with_bad_glyphs_is_never_garbled(self):
        # No OCR (no learned repairs): every line holds a «�ص» pair, but the text is mostly Arabic.
        page = self._page(1, ["لم تورد الأنظمة في المملكة العربية ال�صعودية تعريفاً",
                              "للقرار الإداري وإنما تركت ذلك للفقه وال�صاء",
                              "وقد عرفه الفقه بأنه إف�صاح الإدارة عن إرادتها"])
        self.assertEqual(pdfbook.garbled_pages([page], set()), set())

    def test_short_or_hidden_pages_are_not_judged(self):
        page = self._page(1, ["�", "�"])
        self.assertEqual(pdfbook.garbled_pages([page], set()), set())


    def test_latin1_symbol_lines_count_only_on_arabic_ocr_pages(self):
        page = self._page(1, ["6:@{/B¿", "¿À|{}", "Ã@#$", "سطر عربي"])
        arabic_ocr = {1: {"words": [{"text": "الإدارة"}, {"text": "العامة"}]}}
        latin_ocr = {1: {"words": [{"text": "Dalloz"}, {"text": "Paris"}]}}
        self.assertEqual(pdfbook.garbled_pages([page], set(), arabic_ocr), {1})
        self.assertEqual(pdfbook.garbled_pages([page], set(), latin_ocr), set())
        leaders = self._page(2, ["........ 12", "-------- 13", "_______ 14", "مقدمة"])
        self.assertEqual(pdfbook.garbled_pages([leaders], set(), {2: arabic_ocr[1]}), set())


class GlyphLearningTests(unittest.TestCase):
    def test_tatweel_pairs_do_not_split_votes(self):
        glyphs = [glyph("ع", 10, "mylotus"), glyph("ـ", 229, "mylotus"), glyph("ـ", 229, "mylotus"),
                  glyph("ى", 68, "mylotus")]
        options = glyphvote.explanations(glyphs, "على")
        self.assertLessEqual(len(options), 4)
        self.assertEqual(len(options), len(set(options)))
        self.assertIn((((("mylotus", 68, "ى"),)), "لى"), options)
        self.assertFalse(any(len(ident) == 2 and any(g[2] == "ـ" for g in ident) for ident, _ in options))

    def test_agreement_folds_ocr_confusions(self):
        self.assertTrue(glyphvote.same_letters("بها،", "بها،", "بهاء"))
        self.assertTrue(glyphvote.same_letters("لمبدأ", "لمبدأ", "لمبدا"))
        self.assertFalse(glyphvote.same_letters("عى", "عى", "على"))

    def test_unreadable_glyph_read_as_punctuation_keeps_its_rule(self):
        votes = glyphvote.GlyphVotes()
        for page in range(8):
            g = [glyph("ك", 1, "F", 500), glyph("ل", 2, "F", 495), glyph("م", 3, "F", 490), glyph("ة", 4, "F", 485),
                 glyph("�", 99, "F", 480)]
            votes.observe({"text": "كلمة�", "glyphs": g, "logical_glyphs": g}, [ocr_word("كلمة،", g)], page)
        self.assertEqual(votes.rules().get((("F", 99, "�"),), {}).get("text"), "،")

    def test_latin_glyph_never_learns_arabic(self):
        self.assertFalse(glyphvote.letter_change("to", "مغ", 10, 10))
        self.assertTrue(glyphvote.letter_change("ل", "ع", 10, 10))

    def test_font_cmap_candidate_is_kept_only_when_ocr_agrees(self):
        votes = glyphvote.GlyphVotes()
        letters = [("ا", 1), ("ل", 2), ("ت", 3), ("م", 4), ("ق", 5), ("ي", 6)]
        for page in range(3):
            g = [glyph(t, gid, "Dubai", x=500 - 5 * n) for n, (t, gid) in enumerate(letters)]
            g[3]["font_reading"] = "ح"  # ToUnicode says «م», the embedded cmap says «ح»
            line = {"text": "التمقي", "glyphs": g, "logical_glyphs": g}
            votes.observe(line, [ocr_word("التحقي", g)], page)
        rules = votes.rules()
        self.assertEqual(rules[(("Dubai", 4, "م"),)]["text"], "ح")
        wrong = glyphvote.GlyphVotes()
        g = [glyph(t, gid, "Simplified", x=500 - 5 * n) for n, (t, gid) in enumerate(letters)]
        g[1]["font_reading"] = "ر"  # the cmap is the wrong map here: OCR agrees with ToUnicode
        wrong.observe({"text": "التمقي", "glyphs": g, "logical_glyphs": g}, [ocr_word("التمقي", g)], 1)
        self.assertNotIn((("Simplified", 2, "ل"),), wrong.rules())

    def test_recorded_glyph_readings_apply_after_reading(self):
        g = [glyph("ا", 1, "UWQXTA+mylotus"), glyph("ل", 2, "UWQXTA+mylotus"), glyph("ر", 150, "UWQXTA+mylotus"),
             glyph("ر", 9, "UWQXTA+mylotus")]
        pages = [{"number": 1, "lines": [{"text": "الرر", "glyphs": g, "logical_glyphs": g}]}]
        uses = pdfbook.apply_glyph_readings(pages, [{"font": "mylotus", "gid": 150, "text": "ضر", "basis": "x"}])
        self.assertEqual(uses, {"mylotus:150": 1})
        self.assertEqual(pages[0]["lines"][0]["text"], "الضرر")
        self.assertFalse(any("repaired_from" in x for x in pages[0]["lines"][0]["glyphs"]))

    def test_glyph_entries_are_validated(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "book.yaml"
            path.write_text("source_sha256: abc\nglyphs:\n  - {font: X, gid: '7', text: a, basis: b}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                textfix.load_book_data(Path(temp), "abc")
            path.write_text("source_sha256: abc\nglyphs:\n  - {font: X, gid: 7, text: a, basis: b}\n", encoding="utf-8")
            self.assertEqual(textfix.load_book_data(Path(temp), "abc")["glyphs"][0]["gid"], 7)


class LegacyRouteGuardTests(unittest.TestCase):
    def test_legacy_routes_refuse_the_vault(self):
        import importlib.util

        for name in ("convert.py", "apply-review.py"):
            text = (SCRIPTS / name).read_text(encoding="utf-8")
            self.assertIn('"work" / "legacy"', text, name)
            self.assertIn('is_relative_to((ROOT / "output").resolve())', text, name)
        self.assertIn('ROOT / "work" / "legacy" / title', (SCRIPTS / "convert-text.py").read_text(encoding="utf-8"))
        spec = importlib.util.find_spec("pymupdf")
        if spec is None:
            self.skipTest("pymupdf not installed")
        sys.argv = ["convert.py"]
        import importlib

        legacy = importlib.import_module("convert")
        with self.assertRaisesRegex(ValueError, "AI vault"):
            legacy.convert(ROOT / "tests" / "missing.pdf", ROOT / "output" / "X", title_en="X")


class StepInputGuardTests(unittest.TestCase):
    def test_empty_or_project_input_is_refused(self):
        import argparse

        sys.path.insert(0, str(ROOT / "steps"))
        import _common

        for bad in ("", ".", str(ROOT), str(ROOT.parent)):
            args = argparse.Namespace(inputs=[Path(bad)], output=ROOT / "output")
            with self.assertRaises(SystemExit, msg=bad):
                _common.resolve(args)
        args = argparse.Namespace(inputs=[ROOT / "input"], output=ROOT / "output")
        self.assertEqual(_common.resolve(args)[0], [(ROOT / "input").resolve()])


@unittest.skipUnless(os.environ.get("SLOW_OCR") == "1", "set SLOW_OCR=1 for the full Moral damage conversion")
class MoralDamageGoldenTests(unittest.TestCase):
    def test_moral_damage_sample(self):
        import book

        sample = ROOT / "tests" / "fixtures" / "samples" / "Moral-damage-compensation.pdf"
        with TemporaryDirectory() as temp:
            path = book.convert(sample, Path(temp) / "out", title_en="Moral damage", page_images="none")
            self.assertEqual(bundle.validate_bundle(path), [])
            text = (path / "Moral damage.md").read_text(encoding="utf-8")
            data = json.loads((path / "structure.json").read_text(encoding="utf-8"))
        self.assertIn("إِلَى اللَّهِ", text)
        self.assertNotIn("\ufffd", text)
        self.assertGreaterEqual(len(data["sections"]), 15)
        self.assertGreaterEqual(sum(o["kind"] == "footnote" for o in data["objects"]), 30)
        self.assertEqual(text.count("ربى بنت احمد الرسي"), 1)  # running header removed from pages 2-15


if __name__ == "__main__":
    unittest.main()
