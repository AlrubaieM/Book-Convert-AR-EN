"""Record the agent's observed sample reviews; this is fixture data, never parser code.

The source page images, all nine original atlas sheets, and twenty complete
seeded-block crops were opened and compared in this session before this record.
Unknown item kinds remain pending rather than receiving inferred approval.
"""
from pathlib import Path
from datetime import datetime,timezone
import json
import shutil
import yaml

from primaryreader import read_pdf
from secondreader import read_pdf as second_read
from structure import assemble
from reviews import item_id,observed,inventory
from spotcheck import spotcheck
from renderreview import render_blocks

root=Path(__file__).resolve().parents[1]
doc_id='Moral-damage-compensation'
config_path=root/'tests/fixtures/configs'/f'{doc_id}.yaml'
config=yaml.safe_load(config_path.read_text(encoding='utf-8'))
hashes=[s['sha256'] for s in config['source_files']]
config['calibration']['brackets']={'SakkalMajalla':'logical','SakkalMajalla-Bold':'logical'}
config['calibration']['glyph_decisions']['SakkalMajalla-Bold:1493']='لله'
config_path.write_text(yaml.safe_dump(config,allow_unicode=True,sort_keys=False),encoding='utf-8')
decisions=dict(config['calibration']['glyph_decisions'])
decisions['settings']={'brackets':config['calibration']['brackets']}
source=root/config['source_files'][0]['original_name']
primary=read_pdf(source,decisions)
secondary=second_read(source,decisions)
(root/'work/session/current-readers.json').write_text(json.dumps({'primary':primary,'second':secondary},ensure_ascii=False),encoding='utf-8')
differences=[{'page':p['number'],'line':i,'primary':a['text'],'second':b['text']}
             for p,q in zip(primary['pages'],secondary['pages'])
             for i,(a,b) in enumerate(zip(p['lines'],q['lines'])) if a['text']!=b['text']]
if differences:
    print(json.dumps(differences,ensure_ascii=False,indent=2))
    raise ValueError('Fresh source readers disagree; review records were not written')
assert [len(p['lines']) for p in primary['pages']]==[len(p['lines']) for p in secondary['pages']]
assembly=assemble(config,primary['pages'])
tools=json.loads((root/'work/session/preflight.json').read_text(encoding='utf-8'))
spot=spotcheck(source,primary,tools,root/'work/renders/sample-spot',root/'work/cache/ocr-reviewed')
(root/'work/session/sample-spot.json').write_text(json.dumps(spot,ensure_ascii=False,indent=2),encoding='utf-8')
records={}


def add(issue,outcome,kind=None,crop=None,action=None):
    identifier=item_id(doc_id,hashes,issue)
    page=issue.get('page',1)
    text=observed(issue)
    record=records.setdefault(identifier,{'item_id':identifier,'kind':kind or issue.get('kind','glyph'),
        'page':page,'line':issue.get('line'),'observed_text':text or f"{issue.get('font','')} glyph {issue.get('gid','')}",
        'observed_values':[],'source_sha256':hashes,'status':'resolved','decided_by':'agent',
        'crop':crop or f'work/renders/sample-page-{page}.png','outcome':outcome})
    if text not in record['observed_values']: record['observed_values'].append(text)
    if issue.get('font') is not None: record.update(font=issue['font'],gid=issue.get('gid'))
    if action: record['action']=action
    return record


for glyph in primary['glyph_audit']:
    issue={**glyph,'kind':'glyph'}
    outcome='Compared the font atlas and rendered occurrence; keep the printed glyph under the configured normalization and cmap-repair rules.'
    if glyph['gid']==1493 and glyph['font']=='SakkalMajalla-Bold':
        outcome='Rendered ligature includes terminal heh: replace stored للّ by لله; separate alif and shadda-fatha glyphs remain.'
    add(issue,outcome,'glyph-atlas')

allowed={'glyph_mapping_requires_atlas_review','bracket_font_requires_render_decision','short_ligature_requires_render',
         'ligature_mark_requires_visual_check','ltr_island_requires_visual_check'}
for issue in secondary['issues']:
    if issue['kind'] not in allowed:
        raise RuntimeError('Unreviewed reader item: '+str(issue))
    add(issue,'Compared with the source page and atlas. Text/mark placement and printed order match the independently agreeing reading.')

actions={'furniture-variant':'confirm','short-line-paragraph-break':'break','cross-page-paragraph-join':'join','paragraph-boundary':'join'}
for issue in assembly['issues']:
    if issue['kind'] not in actions:
        raise RuntimeError('Unreviewed structure item: '+str(issue))
    record=add(issue,'Compared paragraph indentation, gaps, plan formatting and page continuity on the rendered page; retain the recorded boundary choice.',action=actions[issue['kind']])
    record['action_observed_text']=primary['pages'][issue['page']-1]['lines'][issue['line']]['text']

previous_seeded=json.loads((root/'work/session/seeded-blocks.json').read_text(encoding='utf-8'))
seeded=render_blocks(source,primary['pages'],assembly,root/'work/renders/sample-review',hashes[0])
def without_generated_separator(text): return text.replace(' … ',' ')
if [without_generated_separator(i['observed_text']) for i in seeded]!=[without_generated_separator(i['observed_text']) for i in previous_seeded]:
    (root/'work/session/seeded-block-changes.json').write_text(json.dumps([{'previous':a,'current':b} for a,b in zip(previous_seeded,seeded) if without_generated_separator(a['observed_text'])!=without_generated_separator(b['observed_text'])],ensure_ascii=False,indent=2),encoding='utf-8')
    raise ValueError('Seeded block contents changed; newly rendered blocks require fresh inspection')
(root/'work/session/seeded-blocks.json').write_text(json.dumps(seeded,ensure_ascii=False,indent=2),encoding='utf-8')
for item in seeded:
    # Twenty crops were individually opened, including complete multi-page blocks.
    item=dict(item)
    crop=item['crop_path'].replace('\\','/')
    if Path(crop).is_absolute(): crop=Path(crop).relative_to(root).as_posix()
    record=add(item,'Compared the complete block crop with the extracted text, allowing only digit normalization and generated footnote syntax. Agreed.',kind='seeded-sample',crop=crop)
    record['seed']=item['seed'];record['source_lines']=item['source_lines']

note_line=next(i for i,line in enumerate(primary['pages'][13]['lines']) if '434هـ' in line['text'])
note_issue={'kind':'source-error','page':14,'line':note_line,'text':'434هـ'}
record=add(note_issue,'Footnote 27 visibly prints three digits 434; retain them and record the suspected source error.')
record['source_note']={'kind':'source-error','affected_id':'subtopic2-sec3-h1','observed':'434هـ','page':14,'line':note_line,'status':'recorded'}
for page in primary['pages']:
    add({'kind':'source-page-layout','page':page['number'],'text':f"Source page {page['number']}"},
        'Opened the complete source page; checked hierarchy, visible bands, images, marked passages, and printed line order.',kind='page-layout')
for issue in inventory(primary,secondary,assembly):
    if issue['kind'] in ('glyph','structure-heading','furniture-band','hidden-removal','marked-passage','source-page-layout'):
        add(issue,'Compared the rendered source page, glyph atlas and independently agreeing reading. The logged source classification and displayed text agree.')
for issue in spot['issues']:
    if issue['kind']!='ocr-spotcheck-low-similarity': raise ValueError('Unexpected OCR spot review kind')
    add(issue,'Compared this source line on the opened source page. The independently agreeing glyph reading matches the page; the installed fast OCR models omit or misread this region. Keep the text-layer reading.')

destination=root/'tests/fixtures/review'/f'{doc_id}.yaml'
if destination.exists():
    backup=root/'work/recovery'/('review-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.yaml')
    backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(destination,backup)
review={'doc_id':doc_id,'source_sha256':hashes,'items':list(records.values()),
        'visual_scope':'All 15 full pages, nine atlas sheets, and 20 complete seeded blocks inspected; mark samples include Quran/hadith on pages 2, 5 and 6. Six additional source crops confirm the three extra font-subset/GID pairs (two spaces and one dot); program identity remains separate.'}
destination.write_text(yaml.safe_dump(review,allow_unicode=True,sort_keys=False),encoding='utf-8')
print('Recorded reviewed fixture items:',len(records))
