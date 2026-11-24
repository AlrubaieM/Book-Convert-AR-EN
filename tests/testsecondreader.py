import unittest
import tempfile
from pathlib import Path
import pymupdf
from scripts import secondreader as reader


def glyph(text, x, order, gid=1, y=20, width=8):
    return dict(text=text, gid=gid, x0=x, x1=x+width, top=y-10, bottom=y+3,
                baseline=y, size=12, font='Test', order=order, advance=width,
                seqno=0, span_type=0, opacity=1)


class SecondReaderTests(unittest.TestCase):
    def test_confirmed_mark_carrier_requires_positive_advance(self):
        for width,expected in ((4,True),(0,False)):
            carrier={**glyph('\ufe77',18,1,width=width),'preserve_mark_kashida':True}
            issues=[]
            lines=reader.build_lines([glyph('ب',30,0),carrier,glyph('ت',10,2)],{},issues,{})
            self.assertEqual('ـ' in ''.join(l['text'] for l in lines),expected)
            self.assertEqual(any(i['kind']=='mark-carrier-without-positive-advance' for i in issues),not expected)

    def test_mark_near_colon_stays_on_letter(self):
        gs=[glyph('ب',20,0),glyph('ً',28,1,width=0),glyph(':',28,2)]
        text=reader.build_lines(gs,{},[],{})[0]['text']
        self.assertIn('بً',text)
        self.assertNotIn(':ً',text)

    def test_after_base_mark_does_not_jump_to_future_overlapping_glyph(self):
        gs=[glyph('ب',20,0),glyph('َ',27,1,width=0),glyph('ت',28,2)]
        self.assertEqual(reader.build_lines(gs,{},[],{})[0]['text'],'تبَ')

    def test_numeric_continuation_inherits_arabic_context(self):
        gs=[glyph('ص',80,0,y=20)]
        gs += [glyph(c,i*8,10+i,y=40) for i,c in enumerate('.13 -12')]
        self.assertEqual(reader.build_lines(gs,{},[],{})[1]['text'],'12- 13.')

    def test_inline_bold_run_does_not_make_whole_line_bold(self):
        gs=[glyph('ب',i*8,i) for i in range(20)]
        for g in gs[:17]: g['bold']=True
        self.assertFalse(reader.build_lines(gs,{},[],{})[0]['bold'])

    def test_ligature_continuations_remain_one_glyph(self):
        chars=((1604, 12, (20,20),(20,10,28,23)),(1575,-1,(28,20),(28,10,28,23)))
        span=dict(chars=chars,font='Test',size=12,seqno=0,type=0,opacity=1)
        result=reader.trace_glyphs(span)
        self.assertEqual([g['text'] for g in result], ['لا'])

    def test_rtl_ligature_keeps_internal_order(self):
        lines=reader.build_lines([glyph('م',10,0),glyph('لا',20,1),glyph('س',30,2)], {}, [], {})
        self.assertEqual(lines[0]['text'],'سلام')

    def test_ltr_islands(self):
        text='Journal of Law 12-13'
        gs=[glyph(c,10+i*8,i) for i,c in enumerate(text)]
        gs += [glyph('و',180,len(gs)),glyph('ص',190,len(gs)+1)]
        self.assertIn(text,reader.build_lines(gs,{},[],{})[0]['text'])

    def test_strict_dedup_keeps_tatweel_and_spaces(self):
        gs=[glyph('ـ',10,0,width=.56),glyph('ـ',10.48,1,width=.56),
            glyph('ب',20,2),glyph('ب',20.3,3),glyph(' ',30,4),glyph(' ',30,5)]
        audit={}
        result=reader.deduplicate(gs,audit)
        self.assertEqual(len(result),5)
        self.assertEqual(audit['duplicates_removed'],1)

    def test_character_scoped_normalization(self):
        issues=[]
        self.assertEqual(reader.normalize('ﻻ ﷺ ﷲ ﻫ ١٢ ² …',issues,{}),'لا ﷺ الله ه 12 ² …')
        self.assertEqual(reader.normalize('تقديـــــم',issues,{}),'تقديم')
        self.assertEqual(reader.normalize('هـ- 1443هـ المـُذْعِن',issues,{}),'هـ- 1443هـ المـُذْعِن')

    def test_mark_attaches_to_base_by_stream_and_geometry(self):
        gs=[glyph('ب',20,1),glyph('َ',23,0,width=0),glyph('ت',10,2)]
        result=reader.build_lines(gs,{},[],{})
        self.assertEqual(result[0]['text'],'بَت')

    def test_pdf_hidden_spans_are_audited_not_emitted(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'visibility.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page()
                page.insert_text((50,50),'Visible')
                page.insert_text((50,100),'Secret',render_mode=3)
                doc.save(path)
            result=reader.read_pdf(path)
        self.assertEqual(result['audit']['hidden_span_count'],1)
        self.assertEqual([line['text'] for line in result['pages'][0]['lines'] if not line.get('hidden')],['Visible'])
        self.assertEqual([line['text'] for line in result['pages'][0]['lines'] if line.get('hidden')],['Secret'])
        self.assertNotIn('Secret',' '.join(line['text'] for line in result['pages'][0]['lines'] if not line.get('hidden')))

    def test_fill_and_stroke_is_one_bold_glyph(self):
        a=glyph('ب',20,0); b=glyph('ب',20,1)
        b['span_type']=1; b['seqno']=1
        audit={}
        result=reader.deduplicate([a,b],audit)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['bold_cue'],'fill-and-stroke')
        self.assertEqual(audit['fill_stroke_pairs_merged'],1)

    def test_numeric_date_island(self):
        visual='1444 /11 /29'
        gs=[glyph(c,10+i*8,i) for i,c in enumerate(visual)]
        gs += [glyph('ص',120,30)]
        self.assertIn('29/ 11/ 1444',reader.build_lines(gs,{},[],{})[0]['text'])

    def test_brackets_require_a_recorded_decision(self):
        issues=[]
        reader.build_lines([glyph('(',10,0)],{},issues,{})
        self.assertTrue(any(i['kind']=='bracket_font_requires_render_decision' for i in issues))
        self.assertEqual(reader.build_lines([glyph('(',10,0)],{},[],{'brackets':{'Test':'visual'}})[0]['text'],')')

    def test_mark_origin_not_font_bbox_top_selects_line(self):
        previous=glyph('ت',20,0,y=0)
        mark=glyph('َ',23,1,y=12,width=0)
        current=glyph('ب',20,2,y=20)
        issues=[]
        lines=reader.build_lines([previous,mark,current],{},issues,{})
        self.assertEqual([line['text'] for line in lines],['ت','بَ'])
        self.assertFalse(any(i['kind']=='unattached_mark' for i in issues))

    def test_displaced_space_follows_word_across_text_show_commands(self):
        gs=[glyph(' ',156,0,width=2.4),glyph('ح',156.2,1),glyph('ت',165,2),
            glyph(' ',143.9,3,width=2.4),glyph('ت',146.4,4)]
        for g in gs[:3]: g['seqno']=1
        for g in gs[3:]: g['seqno']=2
        self.assertEqual(reader.build_lines(gs,{},[],{})[0]['text'],'تحت')

    def test_opaque_rectangle_requires_identical_redacted_render(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'covered.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page()
                page.insert_text((50,50),'Secret')
                page.draw_rect(pymupdf.Rect(40,30,110,65),fill=(0,0,0),color=None)
                page.insert_text((50,100),'Visible')
                doc.save(path)
            result=reader.read_pdf(path)
        hidden=result['audit']['hidden_spans']
        self.assertEqual(len(hidden),1)
        self.assertEqual(hidden[0]['text'],'Secret')
        self.assertEqual(hidden[0]['occlusion_evidence']['different_sample_bytes'],0)
        self.assertEqual([line['text'] for line in result['pages'][0]['lines'] if not line.get('hidden')],['Visible'])

    def test_space_order_uses_origin_not_box_center(self):
        gs=[glyph('ة',20,3),glyph(':',16.98,1,width=3.1),glyph(' ',17.11,0,width=2.4)]
        self.assertEqual(reader.build_lines(gs,{},[],{})[0]['text'],'ة :')

    def test_close_separate_latin_baselines_remain_separate(self):
        a=glyph('Alpha',10,0,y=20,width=30)
        b=glyph('Beta',80,1,y=21.05,width=30)
        lines=reader.build_lines([a,b],{},[],{})
        self.assertEqual([line['text'] for line in lines],['Beta','Alpha'])

    def test_geometry_conflict_is_reported(self):
        issues=[]
        reader.build_lines([glyph('ب',20,1),glyph('َ',200,0,width=0)],{},issues,{})
        self.assertTrue(any(i['kind']=='unattached_mark' for i in issues))


if __name__=='__main__': unittest.main()
