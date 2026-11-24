from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

from scripts.verifier import mutation_cases, validate_text, verify,source_conservation


CONFIG={'doc_id':'Test-document','title_ar':'عنوان الاختبار','doc_type':'other',
        'source_files':[{'original_name':'source.pdf','sha256':'abc'}]}
EVIDENCE={'cover':[], 'units':[{'id':'ch1','title':'الفصل الأول','level':2,'kind':'division',
    'page':1,'end_page':1,'blocks':[
        {'text':'هَذا نص لا يتغير، رقم 123 (أمر) [^1].','kind':'paragraph','page':1,'lines':[1]},
        {'text':'فقرة ثانية مستقلة.','kind':'paragraph','page':1,'lines':[2]},
        {'text':'مرجع المصدر.','kind':'footnote','label':'1','page':1,'lines':[3]}]}],
    'removed':[{'text':'ترويسة متكررة','page':1,'line':0,'rule':'repeated-furniture'}]}
TEXT='''---
title: "عنوان الاختبار"
doc_id: "Test-document"
source_files:
  - "source.pdf"
source_sha256:
  - "abc"
normalizations:
  - "Western digits"
---

<div dir="rtl">

<a id="top" data-pages="1"></a>
# عنوان الاختبار

<a id="toc"></a>
## الفهرس

- [الفصل الأول](#ch1)

<a id="ch1" data-pages="1"></a>
## الفصل الأول — ch1

هَذا نص لا يتغير، رقم 123 (أمر) [^1].

فقرة ثانية مستقلة.

[^1]: مرجع المصدر.

</div>
'''


class VerifierTests(unittest.TestCase):
    def test_index_ranges_and_literal_labels_are_independently_checked(self):
        from scripts.pipeline import render_markdown
        title='الفصل [أ](ب) *نص*'
        evidence=deepcopy(EVIDENCE);evidence['units'][0]['title']=title
        evidence['units'].append(dict(id='ch1-art3',title='المادة الثالثة',kind='article',level=3,number=3,page=1,end_page=1,blocks=[dict(kind='paragraph',text='نص المادة.')]))
        config={**CONFIG,'title_en':'Test','title_en_basis':'descriptive'}
        tools={'packages':{'pdfplumber':'test','PyMuPDF':'test'},'tools':{'pdftotext':{'version':'pdftotext version 1'}}}
        text=render_markdown(config,evidence,1,tools)
        self.assertIn(' — المادة 3',text)
        self.assertTrue(validate_text(text,config,evidence)['passed'])
        self.assertFalse(validate_text(text.replace(' — المادة 3',' — المادة 4'),config,evidence)['passed'])

    def test_declared_unresolved_span_requires_note_at_exact_block(self):
        from scripts.pipeline import render_markdown
        from scripts.reviews import permitted_open
        evidence=deepcopy(EVIDENCE)
        evidence['notes']=[dict(kind='unresolved reading',affected_id='ch1',observed='هَذا',item_id='open-test',page=1,line=1)]
        config={**CONFIG,'title_en':'Test title','title_en_basis':'descriptive'}
        tools={'packages':{'pdfplumber':'test','PyMuPDF':'test'},'tools':{'pdftotext':{'version':'pdftotext version 1'}}}
        text=render_markdown(config,evidence,1,tools)
        self.assertTrue(validate_text(text,config,evidence)['passed'])
        notice='> ملاحظة المستودع: في النص السابق موضع لم تُحسم قراءته: «هَذا» (open-test).'
        moved=text.replace(notice+'\n\n','').replace('فقرة ثانية مستقلة.','فقرة ثانية مستقلة.\n\n'+notice)
        self.assertFalse(validate_text(moved,config,evidence)['passed'])
        record=dict(status='open',kind='reading',item_id='open-test',source_note=evidence['notes'][0])
        self.assertTrue(permitted_open(record))
        self.assertFalse(permitted_open({**record,'kind':'composite-annotation-match'}))

    def test_mixed_ocr_notices_are_checked_even_before_first_heading(self):
        from scripts.pipeline import render_markdown
        evidence=deepcopy(EVIDENCE)
        evidence['units'][0]['heading_ocr']=True
        evidence['units'][0]['blocks'][1]['ocr']=True
        evidence['units'][0]['blocks'][1]['page']=2
        config={**CONFIG,'title_en':'Test title','title_en_basis':'descriptive'}
        tools={'packages':{'pdfplumber':'test','PyMuPDF':'test'},'tools':{'pdftotext':{'version':'pdftotext version 1'}}}
        text=render_markdown(config,evidence,2,tools)
        self.assertTrue(validate_text(text,config,evidence)['passed'])
        self.assertFalse(validate_text(text.replace('من صورة الصفحة 2.','من صورة الصفحة 3.'),config,evidence)['passed'])

    def test_generated_source_notes_cannot_invent_a_date(self):
        evidence=deepcopy(EVIDENCE)
        evidence['notes']=[dict(kind='source-error',affected_id='ch1',observed='434هـ')]
        text=TEXT.replace('- [الفصل الأول](#ch1)','- [الفصل الأول](#ch1)\n- [ملاحظات على نص المصدر](#notes)').replace('</div>','<a id="notes"></a>\n## ملاحظات على نص المصدر\n\n- [الفصل الأول](#ch1): «434هـ» — خطأ محتمل في المصدر، نُقل كما ورد.\n\n</div>')
        self.assertTrue(validate_text(text,CONFIG,evidence)['passed'])
        self.assertFalse(validate_text(text.replace('«434هـ»','«1434هـ»'),CONFIG,evidence)['passed'])

    def test_deep_hierarchy_keeps_articles_as_headings(self):
        from scripts.pipeline import render_markdown
        units=[];identifier=''
        for depth in range(2,9):
            identifier+=('-' if identifier else '')+('art1' if depth==8 else 'h1')
            units.append(dict(id=identifier,title='عنوان '+str(depth),level=depth,kind='article' if depth==8 else 'division',page=1,end_page=1,blocks=[]))
        units[-1]['blocks']=[dict(kind='paragraph',text='نص محفوظ.')]
        evidence=dict(units=units,cover=[],notes=[],title_pages=[1])
        tools={'packages':{'pdfplumber':'test','PyMuPDF':'test'},'tools':{'pdftotext':{'version':'pdftotext version 1.0'}}}
        config={**CONFIG,'title_en':'Test title','title_en_basis':'agent translation'}
        text=render_markdown(config,evidence,1,tools)
        self.assertIn('**عنوان 6 — ',text)
        self.assertIn('**عنوان 7 — ',text)
        self.assertIn('###### عنوان 8 — ',text)
        self.assertTrue(validate_text(text,CONFIG,evidence)['passed'])
        self.assertFalse(validate_text(text.replace('###### عنوان 8','##### عنوان 8'),CONFIG,evidence)['passed'])

    def test_markdown_table_cells_are_parsed_and_compared_in_order(self):
        evidence=deepcopy(EVIDENCE)
        evidence['units'][0]['blocks'].insert(1,{'kind':'table','rows':[['يمين','يسار'],['ثان','قيمة | سطر\nثان']]})
        table='| يمين | يسار |\n| --- | --- |\n| ثان | قيمة \\| سطر<br>ثان |'
        text=TEXT.replace('فقرة ثانية مستقلة.',table+'\n\nفقرة ثانية مستقلة.')
        self.assertTrue(validate_text(text,CONFIG,evidence)['passed'])
        self.assertFalse(validate_text(text.replace('قيمة','مبدل'),CONFIG,evidence)['passed'])

    def test_raw_source_conservation_rejects_shared_assembler_corruption(self):
        evidence={'cover':[],'title_lines':[{'page':1,'line':0}],
                  'units':[{'id':'text','page':1,'heading_lines':[],'blocks':[{'kind':'paragraph','page':1,'lines':[1],'text':'نص مبدل'}]}],
                  'removed':[]}
        validation={'titles':['عنوان'],'events':[('heading','text','نص المصدر',2),('paragraph','text','نص مبدل','')]}
        source=[{'number':1,'lines':[{'text':'عنوان'},{'text':'نص أصلي'}]}]
        self.assertTrue(source_conservation(validation,evidence,source))
        validation['events'][1]=('paragraph','text','نص أصلي','')
        self.assertEqual(source_conservation(validation,evidence,source),[])
        source[0]['lines'][1]['text']='نَص أصلي'
        validation['events'][1]=('paragraph','text','نصَ أصلي','')
        self.assertTrue(source_conservation(validation,evidence,source))
        source[0]['lines'][1]['text']='نص، أصلي'
        validation['events'][1]=('paragraph','text','نص أصلي','')
        self.assertTrue(source_conservation(validation,evidence,source))
        source[0]['lines'][1]['text']='نص أصلي'
        validation['events'][1]=('paragraph','text','نصأصلي','')
        self.assertTrue(source_conservation(validation,evidence,source))

    def test_independent_baseline(self):
        report=validate_text(TEXT,CONFIG,EVIDENCE)
        self.assertTrue(report['passed'],report)

    def test_all_fourteen_mutations_rejected(self):
        cases=mutation_cases(TEXT,EVIDENCE)
        self.assertEqual(len(cases),14)
        for case in cases:
            with self.subTest(mutation=case['name']):
                self.assertTrue(case['applicable'])
                self.assertNotEqual(case['text'],TEXT)
                self.assertFalse(validate_text(case['text'],CONFIG,EVIDENCE)['passed'])

    def test_duplicate_yaml_rejected(self):
        changed=TEXT.replace('doc_id: "Test-document"','doc_id: "Test-document"\ndoc_id: "Other"')
        self.assertFalse(validate_text(changed,CONFIG,EVIDENCE)['passed'])

    def test_bidi_and_presentation_form_rejected(self):
        for changed in (TEXT.replace('فقرة','\u200fفقرة'),TEXT.replace('فقرة','ﻓقرة')):
            self.assertFalse(validate_text(changed,CONFIG,EVIDENCE)['passed'])

    def test_whole_paragraph_transplant_rejected(self):
        changed=TEXT.replace('فقرة ثانية مستقلة.\n\n','').replace('هَذا نص','فقرة ثانية مستقلة.\n\nهَذا نص')
        result=validate_text(changed,CONFIG,EVIDENCE)
        self.assertFalse(result['passed'])
        self.assertTrue(result['checks'][5])

    def test_absent_expected_evidence_is_not_a_pass(self):
        self.assertFalse(validate_text(TEXT,CONFIG,{})['passed'])

    def test_verify_fresh_reads_source_and_fails_missing_external_evidence(self):
        from scripts import secondreader,primaryreader
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            source=root/'input/Test-document/source.pdf'
            source.parent.mkdir(parents=True)
            with pymupdf.open() as doc:
                page=doc.new_page()
                page.insert_text((72,100),'SOURCE 123')
                doc.save(source)
            config=deepcopy(CONFIG)
            config['source_files'][0]['sha256']=hashlib.sha256(source.read_bytes()).hexdigest()
            staged=root/'staged.md'
            staged.write_text(TEXT,encoding='utf-8')
            with patch.object(secondreader,'read_pdf',wraps=secondreader.read_pdf) as second, patch.object(primaryreader,'read_pdf',wraps=primaryreader.read_pdf) as primary:
                report=verify(root,config,{},staged)
            self.assertEqual(second.call_count,1)
            self.assertEqual(primary.call_count,1)
            self.assertFalse(report['passed'])
            self.assertEqual([c['number'] for c in report['checks']],list(range(1,13)))
            self.assertFalse(report['checks'][4]['passed'])
            self.assertFalse(report['checks'][9]['passed'])
            self.assertFalse(report['checks'][10]['passed'])
            self.assertEqual(len(report['lines']),14)


if __name__=='__main__':
    unittest.main()
