import json
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import pymupdf
import yaml

from scripts.structure import assemble, parse_number


def line(text, y, size=16, bold=False, x0=50, x1=550):
    return dict(text=text, top=y, bottom=y+size, baseline=y+size*.8,
                size=size, bold=bold, font='Test-Bold' if bold else 'Test',
                x0=x0, x1=x1, glyphs=[])


class StructureTests(unittest.TestCase):
    def test_printed_page_numbers_with_offset_are_mapped_and_removed(self):
        pages=[dict(number=n,width=600,height=800,lines=[line('نص محفوظ.',200),line(str(n-1),760,10)]) for n in (2,3)]
        result=assemble(dict(title_ar='عنوان'),pages)
        self.assertEqual(result['page_labels'],['2-3 = 1-2'])
        self.assertEqual(len([r for r in result['removed'] if r['rule']=='page-number']),2)
        self.assertFalse(any(i['kind']=='page-number-sequence' for i in result['issues']))

    def test_only_the_actual_raised_mark_is_replaced_and_symbols_get_n_labels(self):
        for marker,expected in [('1','1'),('*','n1')]:
            text='نص ('+marker+') عادي ('+marker+')'
            body=line(text,200)
            start=text.rfind(marker)
            glyphs=[dict(text=c,size=10 if i==start else 16,baseline=200 if i==start else 212.8,x0=500-i*5,x1=505-i*5,top=190,bottom=216,font='Test',order=i) for i,c in enumerate(text)]
            body['glyphs']=glyphs;body['logical_glyphs']=glyphs
            page=dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),body,line('('+marker+') المرجع.',650,10)])
            result=assemble(dict(title_ar='عنوان'),[page])
            paragraph=next(b for u in result['units'] for b in u['blocks'] if b['kind']=='paragraph')
            self.assertEqual(paragraph['text'],'نص ('+marker+') عادي [^'+expected+']')
            note=next(b for u in result['units'] for b in u['blocks'] if b['kind']=='footnote')
            self.assertEqual(note['label_id'],expected)
            self.assertFalse(any(i['kind']=='unpaired-footnote' for i in result['issues']))

    def test_wrapped_article_reference_remains_body_text(self):
        page=dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),
            line('يراعى الحكم الوارد في',130),line('المادة (الثانية) من هذا النظام.',155)])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertEqual(result['counts']['articles'],1)

    def test_doubled_body_with_different_line_wraps(self):
        page=dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),
            line('هذا نص متصل',130,16),line('بلا تغيير.',155,16),
            line('هذا نص متصل بلا تغيير.',190,12)])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertEqual(len([r for r in result['removed'] if r['rule']=='doubled-body']),1)

    def test_titled_heading_in_labeled_level_style_closes_article(self):
        page=dict(number=1,width=600,height=800,lines=[line('الباب الأول',100,24,True),
            line('المادة الأولى',140,18,True),line('نص.',170),
            line('أحكام ختامية',210,24,True),line('الفصل الأول',250,20,True),
            line('المادة الثانية',290,18,True),line('نص آخر.',320)])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertTrue(any(u['title']=='أحكام ختامية' and u['level']==2 for u in result['units']))

    def test_arabic_numbers(self):
        for text, number in [('الأولى',1), ('الحادية عشرة',11), ('الثاني والعشرون',22),
                             ('الثالثة بعد المائة',103), ('الحادية والخمسون بعد المائتين',251),
                             ('السادسة بعد الستمائة',606), ('تمهيدي',0), ('١٢٣',123)]:
            with self.subTest(text=text):
                self.assertEqual(parse_number(text), number)
        self.assertIsNone(parse_number('عنوان مجهول'))

    def test_tree_plan_and_footnotes(self):
        page = dict(number=1,width=600,height=800,lines=[
            line('عنوان الوثيقة',10,25,True), line('خطة البحث:',90,18,True),
            line('المطلب الأول: موضوع',120,16), line('الفرع الأول: شرح',145,16),
            line('المطلب الأول:',200,20,True,x0=170,x1=430),
            line('موضوع',225,20,True,x0=220,x1=380),
            line('الفرع الأول: شرح',270,18,True,x0=170,x1=430),
            line('كلام متصل',310),line('بقية الكلام.',335),
            line('(1) مرجع.',700,10),line('تكملة المرجع.',714,10)])
        result=assemble(dict(title_ar='عنوان الوثيقة'),[page])
        self.assertEqual([u['id'] for u in result['units'] if u['kind']=='division'],['h1','subtopic1','subtopic1-sec1'])
        self.assertEqual(result['counts']['footnotes'],1)
        self.assertEqual(result['counts']['articles'],0)
        footnotes=[b for u in result['units'] for b in u['blocks'] if b['kind']=='footnote']
        self.assertEqual(len(footnotes),1)
        self.assertIn('تكملة المرجع',footnotes[0]['text'])
        self.assertTrue(any(i['kind']=='unpaired-footnote' for i in result['issues']))

    def test_article_ids_and_duplicate_review(self):
        page=dict(number=1,width=600,height=800,lines=[
            line('المادة الأولى',100,18,True),line('حكم أول.',130),
            line('المادة الأولى',180,18,True),line('حكم آخر.',210)])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertEqual([u['id'] for u in result['units']],['art1','art1-dup2'])
        self.assertTrue(any(i['kind']=='duplicate-number' for i in result['issues']))

    def test_footnotes_protected_from_furniture(self):
        pages=[]
        for n in range(1,4):
            pages.append(dict(number=n,width=600,height=800,lines=[line('رأس متكرر',20,12),
                         line('المادة '+str(n),100,18,True),line('النص.',130),
                         line('(1) المرجع السابق.',730,10)]))
        result=assemble(dict(title_ar='عنوان'),pages)
        self.assertEqual(result['counts']['footnotes'],3)
        self.assertEqual(len([r for r in result['removed'] if r['rule']=='repeated-furniture']),3)

    def test_article_inline_text_and_number_gap(self):
        page=dict(number=1,width=600,height=800,lines=[
            line('المادة (1): هذا حكم.',100,18,True),
            line('المادة الثالثة',180,18,True),line('حكم آخر.',210)])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertEqual(result['units'][0]['title'],'المادة (1):')
        self.assertEqual(result['units'][0]['blocks'][0]['text'],'هذا حكم.')
        self.assertTrue(any(i['kind']=='article-number-sequence' for i in result['issues']))

    def test_configured_interleaved_instrument_and_resume(self):
        page=dict(number=1,width=600,height=800,lines=[
            line('المادة الأولى',100,18,True),line('نص النظام.',125),
            line('اللائحة التنفيذية',160,16,True),line('المادة الأولى',190,14,True),
            line('نص اللائحة.',215),line('المادة الثانية',260,18,True),line('نص النظام الثاني.',285)])
        config=dict(title_ar='عنوان',instruments=[dict(code='reg',name_ar='اللائحة التنفيذية',source_labels=['اللائحة التنفيذية'])])
        result=assemble(config,[page])
        self.assertEqual([u['id'] for u in result['units']],['art1','reg-art1','art2'])
        self.assertTrue(any(b['text']=='اللائحة التنفيذية' for b in result['units'][0]['blocks']))

    def test_confirmed_numbering_restart_prefixes_whole_new_sequence(self):
        page=dict(number=1,width=600,height=900,lines=[line('الباب الأول',100,24,True),
            line('المادة الأولى',150,18,True),line('النص الأول.',175),line('المادة الثانية',210,18,True),line('النص الثاني.',235),
            line('الباب الثاني',290,24,True),line('الفصل الأول',330,21,True),
            line('المادة الأولى',370,18,True),line('نص جديد.',395),line('المادة الثانية',440,18,True),line('نص تال.',465)])
        result=assemble(dict(title_ar='عنوان'),[page])
        articles=[u['id'] for u in result['units'] if u['kind']=='article']
        self.assertEqual(articles,['art1','art2','part2-art1','part2-art2'])

    def test_identical_repeated_display_and_size_changed_duplicate_body(self):
        page=dict(number=1,width=600,height=900,lines=[line('المادة الأولى',100,18,True),
            line('نص ثابت.',140,16),line('نص ثابت.',170,13),
            line('المادة الأولى (مكررة)',230,18,True),line('نص ثابت.',270,16),
            line('المادة الثانية مكرر (2)',330,18,True),line('نص مختلف.',370,16)])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertEqual([u['id'] for u in result['units']],['art1','art2-bis2'])
        self.assertEqual(result['units'][0]['blocks'][0]['text'],'نص ثابت.')
        self.assertTrue(any(r['rule']=='doubled-body' for r in result['removed']))
        self.assertTrue(any(n['kind']=='repeated-display' for n in result['notes']))

    def test_table_source_lines_classified_once_and_not_repeated_as_paragraphs(self):
        page=dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),
            line('رأس يمين رأس يسار',150),line('قيمة يمين قيمة يسار',180)],tables=[
                dict(rows=[['رأس يمين','رأس يسار'],['قيمة يمين','قيمة يسار']],bbox=[50,140,550,200],source_lines=[1,2])])
        result=assemble(dict(title_ar='عنوان'),[page])
        blocks=result['units'][0]['blocks']
        self.assertEqual([b['kind'] for b in blocks],['table'])
        self.assertEqual(blocks[0]['rows'][0][0],'رأس يمين')
        self.assertEqual([c['role'] for c in result['classification']],['heading','table-cell','table-cell'])

    def test_number_findings_have_visible_note_contract(self):
        page=dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),line('نص.',130),
            line('المادة الثالثة',200,18,True),line('نص آخر.',230)])
        result=assemble(dict(title_ar='عنوان'),[page])
        notes=[n for n in result['notes'] if n['kind']=='numbering-gap']
        self.assertEqual(notes[0]['affected_id'],'art3')
        self.assertEqual(notes[0]['observed'],'1، 3')

    def test_centered_two_segment_verse_has_generated_separator(self):
        poetry=line('يمين يسار',180,x0=150,x1=440)
        poetry['glyphs']=[dict(text='يمين',x0=400,x1=440,top=180,bottom=196,size=16),
                          dict(text='يسار',x0=150,x1=200,top=180,bottom=196,size=16)]
        page=dict(number=1,width=600,height=800,lines=[line('المطلب الأول',100,20,True),
                  line('مقدمة للنص:',140),poetry,line('نص تال.',225)])
        result=assemble(dict(title_ar='عنوان'),[page])
        verses=[b for u in result['units'] for b in u['blocks'] if b.get('hemistich_separator')]
        self.assertEqual(verses[0]['text'],'يمين … يسار')

    def test_source_bound_paragraph_decision_and_stale_rejection(self):
        page=dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),
             line('نص طويل',140),line('تكملة النص',165,x0=200,x1=550)])
        config=dict(title_ar='عنوان',source_files=[dict(sha256='current')])
        decision={'1:2':dict(action='join',observed_text='تكملة النص',source_sha256=['current'])}
        result=assemble(config,[page],decision)
        self.assertEqual(len(result['units'][0]['blocks']),1)
        decision['1:2']['source_sha256']=['stale']
        result=assemble(config,[page],decision)
        self.assertFalse(result.get('resolved'))

    def test_columns_follow_right_column_then_left_column(self):
        page=dict(number=1,width=600,height=800,lines=[line('LEFT ONE.',100,x0=50,x1=200),
             line('RIGHT ONE.',100,x0=350,x1=550),line('LEFT TWO.',140,x0=50,x1=200),
             line('RIGHT TWO.',140,x0=350,x1=550)],columns=[
             dict(line_indices=[1,3],source_order=[dict(line=1,bbox=[350,100,550,116]),dict(line=3,bbox=[350,140,550,156])]),
             dict(line_indices=[0,2],source_order=[dict(line=0,bbox=[50,100,200,116]),dict(line=2,bbox=[50,140,200,156])])])
        result=assemble(dict(title_ar='عنوان'),[page])
        self.assertEqual(result['column_order'][0]['lines'],[1,3,0,2])
        text=' '.join(b['text'] for b in result['units'][0]['blocks'])
        self.assertLess(text.index('RIGHT TWO'),text.index('LEFT ONE'))
        self.assertEqual(len(result['classification']),4)

    def test_cross_page_footnote_join_requires_current_source_decision(self):
        pages=[dict(number=1,width=600,height=800,lines=[line('المادة الأولى',100,18,True),
                   line('هذا نص رئيس طويل كاف لمعايرة الحجم.',140,16),line('(1) بداية مرجع',730,10)]),
               dict(number=2,width=600,height=800,lines=[line('تكملة النص الرئيس للفصل.',100,16),line('تكملة مرجع.',730,10)])]
        config=dict(title_ar='عنوان',source_files=[dict(sha256='source')])
        unresolved=assemble(config,pages)
        self.assertTrue(any(i['kind']=='footnote-continuation-candidate' for i in unresolved['issues']))
        result=assemble(config,pages,{'2:1':dict(action='continue-footnote',observed_text='تكملة مرجع.',source_sha256=['source'])})
        note=next(b for u in result['units'] for b in u['blocks'] if b['kind']=='footnote')
        self.assertEqual(note['text'],'بداية مرجع تكملة مرجع.')
        self.assertEqual(note['end_page'],2)
        self.assertIn(dict(page=2,line=1),note['line_refs'])

    def test_separate_configured_instrument_section_has_code_id(self):
        page=dict(number=1,width=600,height=800,lines=[line('اللائحة التنفيذية',100,24,True),
            line('المادة الأولى',150,18,True),line('نص اللائحة.',180,16)])
        result=assemble(dict(title_ar='عنوان',instruments=[dict(code='reg',name_ar='اللائحة التنفيذية',
                         heading_patterns=['^اللائحة التنفيذية$'])]),[page])
        self.assertEqual([u['id'] for u in result['units']],['reg','reg-art1'])

    def test_generated_pdf_item_article_and_table(self):
        from scripts.secondreader import read_pdf
        from scripts.layout import enrich
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'articles.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=600,height=800)
                page.insert_text((50,90),'1/1 Item article',fontsize=20)
                page.insert_text((50,150),'Source text.',fontsize=16)
                for x in (50,300,550):page.draw_line((x,220),(x,340))
                for y in (220,280,340):page.draw_line((50,y),(550,y))
                for x,y,text in ((70,255,'A1'),(320,255,'B1'),(70,315,'A2'),(320,315,'B2')):
                    page.insert_text((x,y),text)
                doc.save(path)
            reader=enrich(path,read_pdf(path),{},root/'renders')
            result=assemble(dict(title_ar='عنوان',item_numbering=True),reader['pages'])
            self.assertEqual([u['id'] for u in result['units']],['art1-1'])
            self.assertEqual(len([b for b in result['units'][0]['blocks'] if b['kind']=='table']),1)

    @unittest.skipUnless(os.environ.get('FULL_SAMPLES')=='1','set FULL_SAMPLES=1 for fresh sample source reading')
    def test_current_sample_structure(self):
        from scripts.primaryreader import read_pdf
        fixtures=Path(__file__).parent/'fixtures'
        config=yaml.safe_load((fixtures/'configs/Moral-damage-compensation.yaml').read_text(encoding='utf-8'))
        decisions={**config['calibration']['glyph_decisions'],'settings':{'brackets':config['calibration']['brackets']}}
        source=fixtures/'samples/Moral-damage-compensation.pdf'
        data=read_pdf(source,decisions);pages=data['pages']
        previous=pymupdf.TOOLS.set_subset_fontnames()
        try:
            pymupdf.TOOLS.set_subset_fontnames(True)
            with pymupdf.open(source) as document:
                native={(span['font'],char[1]) for page in document for span in page.get_texttrace() for char in span['chars'] if char[1]>=0}
        finally: pymupdf.TOOLS.set_subset_fontnames(bool(previous))
        self.assertEqual({(g['font_identity'],g['gid']) for g in data['glyph_audit']},native)
        result=assemble(dict(title_ar='التعويض عن الضرر المعنوي في نظام المعاملات المدنية السعودي'),pages)
        self.assertEqual(result['counts']['divisions'],22)
        self.assertEqual(result['counts']['articles'],0)
        self.assertEqual(result['counts']['footnotes'],33)
        self.assertEqual([u['id'] for u in result['units'][:5]],['h1','h1-h1','h1-h2','h1-h3','subtopic1'])
        self.assertEqual(len(result['cover']),8)
        self.assertEqual(len([r for r in result['removed'] if r['rule']=='repeated-furniture']),42)
        verses=[b for u in result['units'] for b in u['blocks'] if b.get('hemistich_separator')]
        self.assertEqual(len(verses),1)


@unittest.skipUnless(os.environ.get('FULL_SAMPLES')=='1','set FULL_SAMPLES=1 for 122-page Civil fixture')
class CivilFixtureTests(unittest.TestCase):
    def test_both_real_readers_against_independent_appendix_c_counts(self):
        from scripts import primaryreader,secondreader
        fixtures=Path(__file__).parent/'fixtures'
        config=yaml.safe_load((fixtures/'configs/Civil-transactions-law.yaml').read_text(encoding='utf-8'))
        expected=yaml.safe_load((fixtures/'expected/Civil-transactions-law.expected.yaml').read_text(encoding='utf-8'))
        sample=fixtures/'samples/Civil-transactions-law-moj-export.pdf'
        observed=[]
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'input'/config['doc_id']/config['source_files'][0]['original_name']
            target.parent.mkdir(parents=True)
            shutil.copy2(sample,target)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(),config['source_files'][0]['sha256'])
            for name,reader in [('primary',primaryreader.read_pdf),('second',secondreader.read_pdf)]:
                data=reader(target)
                diagnostic=Path(__file__).resolve().parents[1]/'work/cache'/f'civil-{name}-latest.json'
                diagnostic.parent.mkdir(parents=True,exist_ok=True)
                diagnostic.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
                result=assemble(config,data['pages'])
                styles={code:sum(u.get('code')==code for u in result['units']) for code in ('part','ch','sec','div')}
                # A titled heading in the calibrated part style is also a part-style heading.
                part_styles={u['size'] for u in result['units'] if u.get('code')=='part'}
                styles['part']+=sum(u.get('code')=='h' and u['size'] in part_styles for u in result['units'])
                duplicate_groups={tuple((p['page'],p['line']) for p in r['kept_locations']) for r in result['removed'] if r['rule']=='doubled-body'}
                title_lines=[data['pages'][0]['lines'][r['line']] for r in result['title_lines'] if r['page']==1]
                def in_title(location):
                    if location.get('page')!=1: return False
                    if 'bbox' in location:
                        a,b,c,d=location['bbox'];x=(a+c)/2;y=(b+d)/2
                        return any(l['x0']<=x<=l['x1'] and l['top']<=y<=l['bottom'] for l in title_lines)
                    return any(l['x0']-1<=location['x']<=l['x1']+1 and abs(l['baseline']-location['y'])<.2 for l in title_lines)
                metrics=dict(reader=name,pages=len(data['pages']),articles=result['counts']['articles'],styles=styles,
                             doubled_bodies=len(duplicate_groups),title_duplicate_glyphs=sum(in_title(d) for d in data['audit'].get('duplicate_locations',[])),duplicate_glyphs=data.get('audit',{}).get('duplicate_glyphs',data.get('audit',{}).get('duplicates_removed',0)))
                observed.append(metrics)
                print('CIVIL_FIXTURE '+json.dumps(metrics),flush=True)
        for metrics in observed:
            with self.subTest(reader=metrics['reader']):
                self.assertEqual(metrics['pages'],expected['pages'])
                self.assertEqual(metrics['articles'],expected['articles'])
                self.assertEqual(metrics['styles'],expected['division_style_counts'])
                self.assertEqual(metrics['doubled_bodies'],expected['doubled_bodies'])
                self.assertEqual(metrics['title_duplicate_glyphs'],expected['double_struck_title_nonspace_glyphs'])


if __name__=='__main__':
    unittest.main()


class PlainFootnoteMarkTests(unittest.TestCase):
    def test_a_full_size_mark_glued_to_a_word_links_its_note(self):
        from collections import Counter
        from scripts.structure import link_plain_marks
        note = dict(page=5, lines=[9], label='1', label_id='5-1', text='المرجع')
        other = dict(page=5, lines=[10], label='2', label_id='5-2', text='مرجع آخر')
        row = dict(page=5, index=1, text='الجرائم المعلوماتية(1)، وفق المادة (2) من النظام')
        block = dict(kind='paragraph', page=5, lines=[1], text=row['text'])
        unit = dict(page=5, title='عنوان', blocks=[block])
        referenced = Counter()
        link_plain_marks([note, other], [unit], {(5, 1): row}, referenced)
        self.assertEqual(block['text'], 'الجرائم المعلوماتية[^5-1]، وفق المادة (2) من النظام')
        self.assertEqual(row['text'], block['text'])  # the source line keeps step with the paragraph
        self.assertEqual(note['mark_location'], (5, 9))
        self.assertNotIn('mark_location', other)  # «المادة (2)» is an article number, not a mark
        self.assertEqual(referenced[(5, '1')], 1)

    def test_two_candidates_on_the_page_link_nothing(self):
        from collections import Counter
        from scripts.structure import link_plain_marks
        note = dict(page=3, lines=[9], label='1', label_id='1', text='م')
        block = dict(kind='paragraph', page=3, lines=[1], text='أولا(1) وثانيا(1)')
        link_plain_marks([note], [dict(page=3, title='', blocks=[block])], {}, Counter())
        self.assertNotIn('mark_location', note)
