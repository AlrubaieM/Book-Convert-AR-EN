import sys
import unittest
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from primaryreader import normalize, letters_key, logical_glyphs
from primaryreader import read_pdf
import pymupdf


class PrimaryTests(unittest.TestCase):
    def test_force_ocr_is_explicit_and_page_scoped_for_both_engines(self):
        from scripts.secondreader import read_pdf as other
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'source.pdf'
            with pymupdf.open() as document:
                for word in ('FIRST','SECOND'): document.new_page().insert_text((72,100),word)
                document.save(path)
            for read in (read_pdf,other):
                data=read(path,{'settings':{'pages':{'2':{'force_ocr':True}}}})
                self.assertEqual(data['pages'][0]['lines'][0]['text'],'FIRST')
                self.assertEqual(data['pages'][1]['lines'],[])
                self.assertTrue(data['pages'][1]['forced_ocr'])
                self.assertEqual(data['audit']['forced_ocr_pages'],[2])

    def test_white_hidden_text_and_visible_white_heading_are_distinguished(self):
        from scripts.secondreader import read_pdf as other
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'white.pdf'
            with pymupdf.open() as document:
                page=document.new_page()
                page.insert_text((72,100),'Hidden',color=(1,1,1))
                page.draw_rect(pymupdf.Rect(50,120,250,170),fill=(0,0,0))
                page.insert_text((72,150),'Heading',color=(1,1,1))
                document.save(path)
            for reader in (read_pdf,other):
                data=reader(path)
                self.assertEqual([l['text'] for l in data['pages'][0]['lines'] if not l.get('hidden')],['Heading'])
                self.assertEqual([l['text'] for l in data['pages'][0]['lines'] if l.get('hidden')],['Hidden'])

    def test_gsub_reachability_follows_contextual_forms_and_ligatures(self):
        from types import SimpleNamespace as NS
        from scripts.primaryreader import gsub_origins
        single=NS(mapping={'a':'a.init'})
        ligature=NS(ligatures={'a.init':[NS(Component=['b'],LigGlyph='ab')]})
        extension=NS(ExtSubTable=NS(mapping={'ab':'ab.final'}))
        class Font(dict):
            def getGlyphOrder(self): return ['a','b','a.init','ab','ab.final']
        font=Font(GSUB=NS(table=NS(LookupList=NS(Lookup=[NS(SubTable=[extension,ligature,single])]))))
        self.assertIn('اب',gsub_origins(font,{0:['ا'],1:['ب']})[4])

    def test_rotated_shifted_page_uses_source_coordinate_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'rotated.pdf'
            document=pymupdf.open();page=document.new_page(width=300,height=400)
            page.insert_text((70,100),'Arabic PDF 123',fontsize=16)
            page.set_cropbox(pymupdf.Rect(20,30,280,370));page.set_rotation(90)
            document.save(path);document.close()
            result=read_pdf(path)
            self.assertEqual([l['text'] for l in result['pages'][0]['lines']],['Arabic PDF 123'])
            self.assertAlmostEqual(result['pages'][0]['lines'][0]['baseline'],70,places=1)

    def test_embedded_non_sfnt_font_is_reviewed_instead_of_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'arabic.pdf'
            document=pymupdf.open()
            page=document.new_page()
            page.insert_htmlbox(pymupdf.Rect(50,50,500,200),'<div dir="rtl">هذه وثيقة عربية للاختبار</div>')
            document.save(path);document.close()
            result=read_pdf(path)
            self.assertEqual(len(result['pages']),1)
            self.assertTrue(result['pages'][0]['lines'])

    def test_normalization_preserves_source_distinctions(self):
        self.assertEqual(normalize('ﻻ ١٢ ﷲ ﷺ ... ½ أإآ ةه ى'), 'لا 12 الله ﷺ ... ½ أإآ ةه ى')
        self.assertEqual(normalize('\ufc60'), 'َّ')
        self.assertEqual(normalize('تقديــــم 1444هـ'), 'تقديم 1444هـ')
        self.assertEqual(normalize('تقییم'), 'تقييم')

    def test_letters_key_does_not_hide_letter_changes(self):
        self.assertNotEqual(letters_key('على'), letters_key('علي'))
        self.assertNotEqual(letters_key('أثر'), letters_key('اثر'))

    def test_glyph_ligature_is_atomic(self):
        glyphs = [{'text': t, 'x0': x, 'x1': x + 5, 'order': i}
                  for i, (t, x) in enumerate([('ا', 30), ('لم', 20), ('ح', 10)])]
        self.assertEqual(logical_glyphs(glyphs), 'المح')

    def test_latin_island_preserves_spaces_and_email(self):
        values = [('ن',100),(' ',90)] + [(c,i*4) for i,c in enumerate('A.b@x.com')]
        self.assertEqual(logical_glyphs([{'text':t,'x0':x,'x1':x+3,'order':i}
                                        for i,(t,x) in enumerate(values)]), 'ن A.b@x.com')


if __name__ == '__main__':
    unittest.main()


class SameNameFonts(unittest.TestCase):
    """Two font resources with one name (a Word export's Type0 and simple «Times New Roman»)."""

    def test_type0_twin_gets_its_own_identity_on_every_page(self):
        import primaryreader
        class Page:
            def __init__(self, number, fonts): self.number, self.fonts = number, fonts
            def get_fonts(self, full=True): return self.fonts
        pages = [Page(0, [(5, 'ttf', 'Type0', 'Times New Roman', 'F1', 'Identity-H', 0),
                          (13, 'n/a', 'TrueType', 'Times New Roman', 'F2', 'WinAnsiEncoding', 0)]),
                 Page(1, [(5, 'ttf', 'Type0', 'Times New Roman', 'F1', 'Identity-H', 0)]),
                 Page(2, [(7, 'ttf', 'Type0', 'Arial', 'F3', 'Identity-H', 0)])]
        fake = lambda document, xref, kind, name: {'xref': xref, 'kind': kind, 'font_name': name, 'type0': kind == 'Type0',
                                                    'cmap': {}, 'names': {}, 'gsub': {}}
        original = primaryreader._font_entry
        primaryreader._font_entry = fake
        try:
            maps = primaryreader.font_maps(pages)
        finally:
            primaryreader._font_entry = original
        both = maps[(1, 'Times New Roman')]
        self.assertTrue(both['ambiguous_resource'])
        self.assertEqual(sorted((a['xref'], a.get('identity')) for a in both['alternates']),
                         [(5, 'Times New Roman#type0'), (13, None)])
        self.assertEqual(maps[(2, 'Times New Roman')]['identity'], 'Times New Roman#type0')  # alone on its page
        self.assertNotIn('identity', maps[(3, 'Arial')])  # a Type0 font without a twin keeps its name
