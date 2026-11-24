import unittest
from scripts.normalizations import normalization_rows,reading_notes

class NormalizationTests(unittest.TestCase):
    def test_ascii_has_no_invented_changes(self):
        data={'pages':[{'number':1,'lines':[{'text':'Plain text','glyphs':[{'raw':'P','text':'P'}]}]}]}
        self.assertEqual(normalization_rows(data,{},{}),[])
        self.assertNotIn('لم يُغيَّر',reading_notes({'source_files':[{}]}, {}, [])[0])

    def test_observed_changes_and_order(self):
        data={'pages':[{'number':1,'lines':[{'text':'لا 12 تقديم','glyphs':[{'raw':'ﻻ','text':'لا'},{'raw':'١','text':'1'},{'raw':'  ','text':' '},{'raw':'تقديـم','text':'تقديم'}]}]}], 'repairs':[{'old':' ','new':'ِ'}]}
        assembly={'units':[{'id':'h1','kind':'division','code':'h','blocks':[{'kind':'paragraph','page':1,'lines':[1,2],'text':'joined'},{'kind':'footnote','text':'note'}]}], 'removed':[{'rule':'hidden-text'}]}
        rows=normalization_rows(data,assembly,{})
        self.assertEqual([r['label'] for r in rows],['character encoding and spaces normalized','Western digits','decorative tatweel removed','paragraph lines joined','page furniture removed: hidden text','footnotes as Markdown footnotes','text-layer repairs'])
        self.assertTrue(all(r['evidence_count']>0 for r in rows))

    def test_furniture_parts_and_plural_notes(self):
        rows=normalization_rows({}, {'removed':[{'rule':'header'},{'rule':'watermark'},{'rule':'cover-decoration'}]}, {})
        self.assertEqual(rows[0]['phrase'],'حذف ترويسات الصفحات والعلامات المائية وزخارف الغلاف')
        notes=reading_notes({'source_files':[{}, {}, {'role':'compare'}]}, {}, rows)
        self.assertIn('ملفَّي المصدر (PDF)',notes[0])

    def test_encoding_and_spaces_subsets(self):
        def data(raw,text):return {'pages':[{'lines':[{'text':text,'glyphs':[{'raw':raw,'text':text}]}]}]}
        self.assertEqual(normalization_rows(data('ﻻ','لا'),{}, {})[0]['label'],'character encoding normalized')
        self.assertEqual(normalization_rows(data('A  B','A B'),{}, {})[0]['label'],'spaces normalized')
        self.assertEqual(normalization_rows(data('e\u0301','é'),{}, {}),[])

    def test_explicit_furniture_mask_and_both_bands(self):
        rows=normalization_rows({}, {'removed':[{'parts':['running headers and footers']},{'parts':['watermarks','hidden text']}]}, {})
        self.assertEqual(rows[0]['label'],'page furniture removed: running headers and footers, watermarks, hidden text')

    def test_cover_move_comes_from_source_line_positions(self):
        a={'title_lines':[{'page':1,'line':3}], 'cover':[{'page':1,'lines':[0,4]}]}
        rows=normalization_rows({},a,{})
        self.assertEqual(rows[0]['rule'],'12a')
        self.assertEqual(rows[0]['evidence_count'],1)

    def test_instrument_gloss_precedes_repeat_gloss(self):
        a={'units':[{'id':'decree1-art2bis1','kind':'article','code':'art','blocks':[]}]}
        notes=reading_notes({'instruments':[{'code':'decree','name_ar':'المرسوم'}]},a,[])
        gloss=next(n for n in notes if 'رموز المعرّفات' in n)
        self.assertLess(gloss.index('decree ='),gloss.index('bis ='))

    def test_glosses_and_generated_labels(self):
        assembly={'units':[{'id':'subtopic1','code':'subtopic','kind':'division','level':2,'blocks':[]},{'id':'subtopic1-h1','code':'h','kind':'division','level':3,'blocks':[{'label':'source-annotation'}]}]}
        notes=reading_notes({},assembly,[])
        self.assertIn('«#subtopic1» و«#subtopic1-h1»',notes[1])
        self.assertIn('subtopic = المطلب، h = عنوان بلا لفظ تقسيم',notes[2])
        self.assertIn('أما ما يلي عبارة',notes[3])

if __name__=='__main__':unittest.main()
