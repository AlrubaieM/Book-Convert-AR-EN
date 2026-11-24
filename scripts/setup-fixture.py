"""Prepare the supplied sample as test data only, preserving byte identity."""
from pathlib import Path
import re
import shutil
import yaml
from pipeline import sha256

root = Path(__file__).resolve().parents[1]
prompt = (root/'Book-convert-task-ar-en.md').read_text(encoding='utf-8')
sample = next(root.glob('*.pdf'))
doc_id = 'Moral-damage-compensation'
base = root/'tests/fixtures'
for directory in ('samples','configs','expected','review'):
    (base/directory).mkdir(parents=True,exist_ok=True)
destination = base/'samples'/f'{doc_id}.pdf'
if destination.exists() and sha256(destination)!=sha256(sample):
    raise ValueError('Refusing to replace a different fixture')
shutil.copy2(sample,destination)
assert sha256(destination)==sha256(sample)
config = {'doc_id':doc_id,'doc_type':'research',
          'title_ar':'التعويض عن الضرر المعنوي في نظام المعاملات المدنية السعودي',
          'title_en':'Compensation for Moral Damage in the Saudi Civil Transactions Law',
          'title_en_basis':'descriptive',
          'source_files':[{'original_name':sample.name,'sha256':sha256(sample),'role':'part'}],
          'proposed':['doc_id','title_en'],
          'calibration':{'glyph_decisions':{'SakkalMajalla:1756':'','SakkalMajalla-Bold:1756':'','SakkalMajalla-Bold:1493':'لله'}},
          'decisions':{}}
(base/'configs'/f'{doc_id}.yaml').write_text(yaml.safe_dump(config,allow_unicode=True,sort_keys=False),encoding='utf-8')
skeleton = prompt.split('EXPECTED HEADING SKELETON',1)[1].split('```markdown',1)[1].split('```',1)[0].strip()
expected = {'source':'Book-convert-task-ar-en.md Appendix B; independent supplied expectations',
            'sha256':sha256(sample),'pages':15,'divisions':22,'articles':0,'footnotes':33,
            'headings':skeleton.splitlines(), 'note':'434هـ',
            'footnote_pages':['2:1-2','5:3-4','6:5-6','7:7-9','8:10-13','10:14-15','11:16-19','12:20-24','13:25-26','14:27-32','15:33']}
(base/'expected'/f'{doc_id}.expected.yaml').write_text(yaml.safe_dump(expected,allow_unicode=True,sort_keys=False),encoding='utf-8')
review = {'doc_id':doc_id,'source_sha256':[sha256(sample)],'items':[
    {'item_id':'glyph-sakkal-connector','issue_type':'glyph','font':'SakkalMajalla','gid':1756,
     'observed_text':' ','resolution':'','status':'resolved','decided_by':'agent',
     'source_sha256':[sha256(sample)],'crop_path':'work/renders/sample-page-2.png',
     'evidence':'Rendered author name and hadith رَضي show joining strokes without a word space; embedded glyph has no space cmap'},
    {'item_id':'glyph-sakkal-bold-connector','issue_type':'glyph','font':'SakkalMajalla-Bold','gid':1756,
     'observed_text':' ','resolution':'','status':'resolved','decided_by':'agent',
     'source_sha256':[sha256(sample)],'crop_path':'work/renders/sample-page-2.png',
     'evidence':'Rendered header author الرسي is one word; this glyph is a connector, not a space'},
    {'item_id':'glyph-sakkal-bold-ligature','issue_type':'glyph','font':'SakkalMajalla-Bold','gid':1493,
     'observed_text':'للّ','resolution':'لله','status':'resolved','decided_by':'agent',
     'source_sha256':[sha256(sample)],'crop_path':'work/renders/sample-page-2.png',
     'evidence':'Hadith prints الله with terminal heh; separate preceding alif and separate shadda-fatha glyph already exist. The stored terminal shadda is a mis-mapped heh.'}]}
review_path = base/'review'/f'{doc_id}.yaml'
if not review_path.exists():
    review_path.write_text(yaml.safe_dump(review,allow_unicode=True,sort_keys=False),encoding='utf-8')
print(f'Fixture copied sha256={sha256(destination)}')
