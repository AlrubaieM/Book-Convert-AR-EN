import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

from scripts import spotcheck as checker


def line(text, font='Body', gid=1, top=30):
    return {'text': text, 'font': font, 'x0': 20, 'x1': 200,
            'top': top, 'bottom': top + 15,
            'glyphs': [{'text': text, 'font': font, 'gid': gid}]}


class SpotcheckTests(unittest.TestCase):
    def test_selection_covers_fonts_and_distinct_ligatures(self):
        pages = [{'number': 1, 'lines': [line('لا', gid=1)]},
                 {'number': 2, 'lines': [line('لا', gid=1)]},
                 {'number': 3, 'lines': [line('لم', 'Bold', 2)]},
                 {'number': 4, 'lines': []}]
        selected, coverage = checker.select_pages({'pages': pages})
        self.assertEqual(selected, [1, 3])
        self.assertEqual(coverage['missing_fonts'], [])
        self.assertEqual(coverage['missing_ligatures'], [])
        self.assertEqual(coverage['covered_ligatures'], ['Body:1', 'Bold:2'])

    def test_minimum_two_pages_even_when_first_covers_everything(self):
        data = {'pages': [{'number': n, 'lines': [line('ب')]} for n in range(1, 4)]}
        self.assertEqual(checker.select_pages(data)[0], [1, 2])
        self.assertEqual(checker.select_pages({'pages': data['pages'][:1]})[0], [1])

    def test_comparison_folds_letters_but_keeps_digits(self):
        self.assertEqual(checker.loose_key('إلى مَدْرَسة ١٢'), checker.loose_key('الي مدرسه 12'))
        self.assertNotEqual(checker.loose_key('رقم 12'), checker.loose_key('رقم 13'))

    def test_missing_line_is_flagged_and_source_is_unchanged(self):
        data = {'pages': [{'number': 1, 'lines': [line('هذا نص', top=30),
                                                line('هذا نص', top=100)]}]}
        original = copy.deepcopy(data)
        recognized = {'readers': {'ara': 'هذا نص', 'script/Arabic': 'هذا نص'},
                      'lines': [{'model': m, 'text': 'هذا نص', 'bbox': [20, 30, 200, 45]}
                                for m in ('ara', 'script/Arabic')], 'issues': [], 'dpi': 300}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pdf = root / 'source.pdf'
            with pymupdf.open() as doc:
                doc.new_page()
                doc.save(pdf)
            with patch.object(checker.ocr, 'ocr_page', return_value=recognized):
                result = checker.spotcheck(pdf, data, {}, root / 'ocr')
        self.assertEqual(result['lines'][0]['similarity'], 1)
        self.assertEqual(result['lines'][1]['similarity'], 0)
        self.assertTrue(result['lines'][1]['below_threshold'])
        self.assertEqual(result['issues'][0]['kind'], 'ocr-spotcheck-low-similarity')
        self.assertEqual(data, original)

    def test_one_models_missing_line_is_not_hidden_by_other(self):
        source = line('هذا نص')
        result = checker.compare_line(source, {'lines': [
            {'model': 'ara', 'text': 'هذا نص', 'bbox': [20, 30, 200, 45]}]})
        self.assertEqual(result['similarity'], 0)
        self.assertEqual(result['model_similarities']['ara'], 1)


@unittest.skipUnless(os.environ.get('SLOW_OCR') == '1', 'set SLOW_OCR=1 for local dual-model OCR')
class RealSpotcheckTests(unittest.TestCase):
    def test_two_text_pages_use_both_installed_models(self):
        preflight = json.loads(Path('work/session/preflight.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pdf = root / 'two-pages.pdf'
            with pymupdf.open() as doc:
                for _ in range(2):
                    page = doc.new_page(width=400, height=200)
                    page.insert_htmlbox(pymupdf.Rect(30, 30, 370, 160),
                                        '<div dir="rtl" style="font-size:28px">هذا كتاب في العلم</div>')
                doc.save(pdf)
            # Known fixture text/coordinates isolate OCR from font-program extraction.
            data = {'pages': [{'number': n, 'lines': [
                {**line('هذا كتاب في العلم'), 'bottom': 100}]} for n in (1, 2)]}
            result = checker.spotcheck(pdf, data, preflight, root / 'ocr')
            self.assertEqual(result['pages'], [1, 2])
            self.assertEqual(result['models'], ['ara', 'script/Arabic'])
            self.assertTrue(result['lines'])
            for item in result['lines']:
                self.assertEqual(set(item['ocr_text']), {'ara', 'script/Arabic'})
                self.assertTrue(all('العلم' in value for value in item['ocr_text'].values()))


if __name__ == '__main__':
    unittest.main()
