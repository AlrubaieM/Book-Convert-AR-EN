from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

import pymupdf

from scripts.layout import enrich
from scripts.secondreader import read_pdf


class LayoutTests(unittest.TestCase):
    def test_raised_footnote_inside_a_table_cell_is_preserved_as_reference(self):
        from scripts.primaryreader import read_pdf as primary
        from scripts.structure import assemble
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'table-note.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=600,height=800)
                page.insert_text((70,70),'BODY',fontsize=22)
                for x in (50,300,550): page.draw_line((x,100),(x,220))
                for y in (100,160,220): page.draw_line((50,y),(550,y))
                for x,y,text in ((70,138,'LEFT1'),(340,138,'RIGHT [^1] '),(70,198,'LEFT2'),(340,198,'RIGHT2')): page.insert_text((x,y),text,fontsize=16)
                page.insert_text((427,132),'(1)',fontsize=8)
                page.insert_text((70,650),'(1) Reference.',fontsize=8)
                doc.save(path)
            for reader in (primary,read_pdf):
                data=enrich(path,reader(path),{},root/'renders')
                assembly=assemble(dict(title_ar='عنوان'),data['pages'])
                table=next(b for u in assembly['units'] for b in u['blocks'] if b['kind']=='table')
                self.assertIn('[^1]',' '.join(cell for row in table['rows'] for cell in row))
                self.assertFalse(any(i['kind']=='unpaired-footnote' for i in assembly['issues']))
                from scripts.pipeline import render_markdown
                from scripts.verifier import validate_text,source_conservation
                from markdown_it import MarkdownIt
                from mdit_py_plugins.footnote import footnote_plugin
                config=dict(doc_id='Test-document',doc_type='other',title_ar='عنوان',title_en='Synthetic test',title_en_basis='descriptive',source_files=[])
                tools={'packages':{'pdfplumber':'test','PyMuPDF':'test'},'tools':{'pdftotext':{'version':'pdftotext version 1'}}}
                markdown=render_markdown(config,assembly,1,tools,data)
                parsed=validate_text(markdown,config,assembly)
                self.assertTrue(parsed['passed'],parsed['checks'])
                self.assertEqual(source_conservation({**parsed,'titles':[]},assembly,data['pages']),[])
                html=MarkdownIt('commonmark').enable('table').use(footnote_plugin).render(markdown.split('---',2)[2])
                self.assertIn('href="#fn1"',html)
                self.assertEqual(html.count('href="#fn1"'),1)
                self.assertIn('id="fn1"',html)

    def test_storage_class_distinguishes_visual_and_logical_arabic_streams(self):
        from scripts.layout import storage_order
        visual=[dict(text='ب',x0=x,order=i,run=1) for i,x in enumerate((10,20,30,40))]
        logical=[{**g,'order':3-g['order']} for g in visual]
        self.assertEqual(storage_order([{'glyphs':visual}])['class'],'visual')
        self.assertEqual(storage_order([{'glyphs':logical}])['class'],'text')

    def test_merged_header_preserves_span_and_fresh_cell_provenance(self):
        from scripts.verifier import TableReader,source_conservation
        from scripts.pipeline import render_markdown
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'merged.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=400,height=400)
                for x in (50,350): page.draw_line((x,100),(x,220))
                page.draw_line((200,140),(200,220))
                for y in (100,140,180,220): page.draw_line((50,y),(350,y))
                for x,y,text in ((150,125,'HEADER'),(70,165,'LEFT1'),(220,165,'RIGHT1'),(70,205,'LEFT2'),(220,205,'RIGHT2')): page.insert_text((x,y),text)
                doc.save(path)
            data=enrich(path,read_pdf(path),{},root/'renders')
            table=data['pages'][0]['tables'][0]
            self.assertTrue(table['merged_cells'])
            self.assertEqual(table['rows'][0],['HEADER',''])
            self.assertEqual(table['cells'][0][0]['colspan'],2)
            block={**table,'kind':'table','page':1,'lines':table['source_lines']}
            evidence={'cover':[],'units':[dict(id='text',title='نص المصدر',kind='section',level=2,page=1,end_page=1,heading_lines=[],blocks=[block])],'removed':[]}
            config=dict(title_ar='عنوان',title_en='Title',title_en_basis='descriptive',doc_id='Test-document',doc_type='other',source_files=[])
            tools={'packages':{'pdfplumber':'test','PyMuPDF':'test'},'tools':{'pdftotext':{'version':'pdftotext version 1'}}}
            markdown=render_markdown(config,evidence,1,tools,data)
            html=markdown[markdown.index('<table'):markdown.index('</table>')+8]
            parsed=TableReader();parsed.feed(html)
            self.assertEqual(parsed.values(),table['rows']);self.assertFalse(parsed.errors)
            events=[('heading','text','نص المصدر',2),('table','text',json.dumps(parsed.values(),ensure_ascii=False),'')]
            self.assertEqual(source_conservation({'events':events,'titles':[]},evidence,data['pages']),[])
            events[-1]=('table','text',json.dumps([['CHANGED','']]+table['rows'][1:]),'')
            self.assertTrue(source_conservation({'events':events,'titles':[]},evidence,data['pages']))

    def test_digital_table_rtl_cells_use_supplied_reader_glyphs(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); path=root/'table.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=400,height=400)
                for x in (50,200,350): page.draw_line((x,100),(x,220))
                for y in (100,160,220): page.draw_line((50,y),(350,y))
                for x,y,text in ((70,135,'LEFT1'),(220,135,'RIGHT1'),(70,195,'LEFT2'),(220,195,'RIGHT2')):
                    page.insert_text((x,y),text)
                doc.save(path)
            data=read_pdf(path)
            # Make supplied text differ from the PDF: cell reading must use this evidence.
            for line in data['pages'][0]['lines']:
                line['text']=line['text'].replace('RIGHT','OWNED')
                for g in line['glyphs']:
                    if g['text']=='R': g['text']='Z'
            before=deepcopy(data)
            result=enrich(path,data,{},root/'renders')
            self.assertEqual(data,before)
            table=result['pages'][0]['tables'][0]
            self.assertEqual(len(table['rows']),2)
            self.assertEqual(len(table['rows'][0]),2)
            self.assertTrue(table['rows'][0][0].startswith(('Z','OWNED')),table)
            self.assertEqual(table['rows'][0][1],'LEFT1')
            self.assertTrue(table['source_lines'])

    def test_columns_record_rtl_source_order_without_replacing_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'columns.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=600,height=600)
                for y in (100,125,150,175):
                    page.insert_text((50,y),'LEFT COLUMN')
                    page.insert_text((350,y),'RIGHT COLUMN')
                doc.save(path)
            data=read_pdf(path)
            result=enrich(path,data,{},root/'renders')
            page=result['pages'][0]
            self.assertEqual(page['unsplit_lines'],data['pages'][0]['lines'])
            self.assertEqual(len(page['lines']),8)
            from collections import Counter
            keys=lambda lines:Counter((g['font'],g['gid'],g['order'],g['text']) for line in lines for g in line['glyphs'])
            self.assertEqual(keys(page['lines']),keys(data['pages'][0]['lines']))
            assignments=[i for c in page['columns'] for i in c['line_indices']]
            self.assertEqual(len(assignments),len(set(assignments)))
            columns=result['pages'][0]['columns']
            self.assertEqual(len(columns),2,columns)
            self.assertGreater(columns[0]['bbox'][0],columns[1]['bbox'][0])

    def test_blank_image_page_is_blank_without_ocr_tools(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'blank.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=200,height=200)
                white=pymupdf.Pixmap(pymupdf.csGRAY,pymupdf.IRect(0,0,200,200),False)
                white.clear_with(255)
                page.insert_image(page.rect,stream=white.tobytes('png'))
                doc.save(path)
            result=enrich(path,{'pages':[{'number':1,'width':200,'height':200,'lines':[]}],'issues':[]},{},root/'renders')
            self.assertEqual(result['pages'][0]['class'],'blank')
            self.assertFalse(result['pages'][0]['lines'])

    def test_faint_visible_ink_is_not_declared_blank(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'faint.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=200,height=200)
                page.draw_rect(pymupdf.Rect(20,30,120,130),fill=(.96,.96,.96),color=None)
                doc.save(path)
            result=enrich(path,{'pages':[{'number':1,'width':200,'height':200,'lines':[]}],'issues':[]},{},root/'renders')
            self.assertNotEqual(result['pages'][0]['class'],'blank')
            self.assertTrue(any(i['kind']=='faint-ink-requires-review' for i in result['issues']))

    def test_repeated_small_image_is_recorded_as_decoration(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'logos.pdf'
            with pymupdf.open() as doc:
                logo=pymupdf.Pixmap(pymupdf.csGRAY,pymupdf.IRect(0,0,20,20),False)
                logo.clear_with(0)
                for _ in range(3):
                    page=doc.new_page(width=400,height=400)
                    page.insert_image(pymupdf.Rect(20,20,40,40),stream=logo.tobytes('png'))
                    page.insert_text((70,150),'BODY TEXT')
                doc.save(path)
            result=enrich(path,read_pdf(path),{},root/'renders')
            for page in result['pages']:
                self.assertEqual(page['image_regions'][0]['role'],'decoration')
                self.assertEqual(page['image_regions'][0]['repeated_pages'],3)
                self.assertFalse(page['ocr'])

    def test_rotation_is_reported_and_original_glyph_lines_remain(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'rotated.pdf'
            with pymupdf.open() as doc:
                page=doc.new_page(width=400,height=400)
                page.insert_text((70,150),'BODY TEXT')
                page.set_rotation(90)
                doc.save(path)
            data=read_pdf(path)
            result=enrich(path,data,{},root/'renders')
            self.assertEqual(result['pages'][0]['lines'],data['pages'][0]['lines'])
            self.assertEqual(result['pages'][0]['source_rotation'],90)
        self.assertEqual(result['pages'][0]['coordinate_frame'],'unrotated crop box')
        self.assertFalse(any(i['kind']=='table-coordinate-review' for i in result['issues']))

    def test_repeated_body_image_still_requires_text_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'repeated-body.pdf'
            with pymupdf.open() as doc:
                image = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 20, 20), False)
                image.clear_with(0)
                for _ in range(3):
                    page = doc.new_page(width=400, height=400)
                    page.insert_image(pymupdf.Rect(40, 80, 360, 240), stream=image.tobytes('png'))
                    page.insert_text((70, 340), 'Native footer')
                doc.save(path)
            result = enrich(path, read_pdf(path), None, root / 'renders')
            for page in result['pages']:
                self.assertEqual(page['image_regions'][0]['repeated_pages'], 3)
                self.assertEqual(page['image_regions'][0]['role'], 'unresolved')
            self.assertEqual(
                sum(issue['kind'] == 'image-text-unchecked' for issue in result['issues']), 3
            )

    @unittest.skipUnless(os.environ.get('SLOW_OCR')=='1','set SLOW_OCR=1 for real raster Arabic OCR')
    def test_image_only_arabic_uses_dual_models(self):
        tools=json.loads(Path('work/session/preflight.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'arabic.pdf'
            with pymupdf.open() as source, pymupdf.open() as doc:
                original=source.new_page(width=500,height=200)
                original.insert_htmlbox(pymupdf.Rect(30,30,470,170),'<div dir="rtl" style="font-size:30px">المادة الأولى<br>هذا كتاب في العلم</div>')
                page=doc.new_page(width=500,height=200)
                page.insert_image(page.rect,stream=original.get_pixmap(dpi=300).tobytes('png'))
                doc.save(path)
            result=enrich(path,{'pages':[{'number':1,'width':500,'height':200,'lines':[]}],'issues':[]},tools,root/'renders')
            page=result['pages'][0]
            self.assertEqual(page['class'],'image')
            self.assertEqual(set(page['ocr'][0]['readers']),{'ara','script/Arabic'})
            self.assertTrue(page['lines'])
            self.assertIn('المادة',' '.join(l['text'] for l in page['lines']))
            self.assertTrue(any(i['kind']=='ocr-source-not-exact' for i in result['issues']))

    @unittest.skipUnless(os.environ.get('SLOW_OCR')=='1','set SLOW_OCR=1 for mixed-region Arabic OCR')
    def test_mixed_region_keeps_digital_lines_and_separate_ocr_evidence(self):
        tools=json.loads(Path('work/session/preflight.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'mixed.pdf'
            with pymupdf.open() as source, pymupdf.open() as doc:
                original=source.new_page(width=500,height=150)
                original.insert_htmlbox(pymupdf.Rect(20,15,480,130),'<div dir="rtl" style="font-size:30px">المادة الأولى</div>')
                page=doc.new_page(width=500,height=500)
                page.insert_text((50,60),'DIGITAL TEXT')
                page.insert_image(pymupdf.Rect(0,150,500,300),stream=original.get_pixmap(dpi=300).tobytes('png'))
                doc.save(path)
            data=read_pdf(path)
            result=enrich(path,data,tools,root/'renders')
            page=result['pages'][0]
            self.assertEqual(page['class'],'mixed')
            self.assertEqual(page['lines'][0],data['pages'][0]['lines'][0])
            self.assertTrue(any(line.get('source')=='ocr' for line in page['lines']))
            self.assertTrue(page['image_regions'][0]['lines'])
            self.assertEqual(set(page['ocr'][0]['readers']),{'ara','script/Arabic'})
            self.assertTrue(any(i['kind']=='mixed-image-text-review' for i in result['issues']))


if __name__=='__main__': unittest.main()
