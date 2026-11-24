"""Source-bound review inventory and strict outcome matching."""
import hashlib
import json
from pathlib import Path
import yaml
import unicodedata as ud


def observed(issue):
    value=issue.get('observed_text',issue.get('text',issue.get('observed',issue.get('mark',''))))
    if isinstance(value,dict): value=value.get('text','')
    return str(value) if value is not None else ''


def item_id(doc_id,hashes,issue):
    kind=issue.get('kind',issue.get('issue_type','other'))
    glyph_kinds={'glyph','glyph_mapping_requires_atlas_review','bracket_font_requires_render_decision',
                 'short_ligature_requires_render','possible_joining_connector_requires_render',
                 'space_mapped_nonspace_requires_render','initial_medial_alef_maksura_requires_render'}
    if issue.get('font') is not None and issue.get('gid') is not None and kind in glyph_kinds:
        identity={'kind':'glyph','font':issue['font'].split('+')[-1],'gid':issue['gid']}
        full_name=issue.get('font_identity',issue['font'])
        if '+' in full_name: identity['font_program']=full_name
    else:
        identity={'kind':kind,'page':issue.get('page'),'line':issue.get('line'),
                  'order':issue.get('order'),'text':observed(issue)}
        if issue.get('line') is None and issue.get('bbox') is not None: identity['bbox']=issue['bbox']
    if issue.get('compare_source'): identity['compare_file']=issue.get('source_file')
    return hashlib.sha256(json.dumps([doc_id,hashes,identity],ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:20]


def outcome_matches(record,issue,doc_id,hashes):
    return (record.get('item_id')==item_id(doc_id,hashes,issue) and record.get('source_sha256')==hashes
            and (record.get('status')=='resolved' or permitted_open(record) and record.get('kind')==issue.get('kind') and record.get('page')==issue.get('page') and record.get('line')==issue.get('line')) and bool(record.get('outcome'))
            and observed(issue) in record.get('observed_values',[record.get('observed_text','')]))


def permitted_open(record):
    note=record.get('source_note',{})
    return (record.get('status')=='open' and record.get('kind') not in ('annotation-boundary','composite-annotation-match')
            and note.get('kind') in ('unresolved reading','unresolved heading position')
            and note.get('item_id')==record.get('item_id') and bool(note.get('observed')) and bool(note.get('affected_id')))


def source_notes(root,config):
    hashes=[s['sha256'] for s in config['source_files']]
    return [r['source_note'] for r in load_records(root,config) if r.get('source_note') and r.get('source_sha256')==hashes and (r.get('status')=='resolved' or permitted_open(r))]


def unresolved(issues,records,doc_id,hashes):
    return [issue for issue in issues if not any(outcome_matches(r,issue,doc_id,hashes) for r in records)]


def load_records(root,config):
    path=Path(root)/'work/review'/f"{config['doc_id']}.yaml"
    if not path.exists(): return []
    data=yaml.safe_load(path.read_text(encoding='utf-8'))
    return data.get('items',[]) if isinstance(data,dict) else data or []


def active_actions(root,config):
    hashes=[s['sha256'] for s in config['source_files']]
    actions={}
    for record in load_records(root,config):
        if record.get('source_sha256')==hashes and record.get('status')=='resolved' and record.get('action') and record.get('page') is not None and record.get('line') is not None:
            actions[f"{record['page']}:{record['line']}"]={'action':record['action'],'observed_text':record.get('action_observed_text',record.get('observed_text')), 'source_sha256':hashes}
    actions.update(config.get('decisions',{}))
    return actions


def inventory(primary,second,assembly):
    """Enumerate obligations from fresh evidence; no outcome is inferred here."""
    result=[{**glyph,'kind':'glyph'} for glyph in primary.get('glyph_audit',[])]
    for comparison in primary.get('comparisons',[]):
        source=comparison['source_file'];data=comparison['data']
        items=[{**g,'kind':'glyph'} for g in data.get('glyph_audit',[])]+data.get('issues',[])
        items.extend({'kind':'source-page-layout','page':p['number'],'text':f"Source page {p['number']}"} for p in data['pages'])
        report=next((r for r in assembly.get('comparisons',[]) if r['source_file']==source),{})
        items.extend({'kind':'structure-heading','page':u['page'],'line':u.get('heading_lines',[0])[0],'text':u['title']} for u in report.get('outline',[]) if u.get('heading_lines'))
        result.extend({**item,'compare_source':True,'source_file':source} for item in items)
    result.extend(primary.get('issues',[]));result.extend(second.get('issues',[]));result.extend(assembly.get('issues',[]))
    for page in primary['pages']:
        result.append({'kind':'source-page-layout','page':page['number'],'text':f"Source page {page['number']}"})
        marks=sum(ud.category(c).startswith('M') for line in page['lines'] for c in line['text'])
        if marks>=30:
            result.append({'kind':'marked-passage','page':page['number'],'text':'\n'.join(line['text'] for line in page['lines'] if any(ud.category(c).startswith('M') for c in line['text']))})
    for unit in assembly['units']:
        result.append({'kind':'structure-heading','page':unit['page'],'line':unit.get('heading_lines',[0])[0],'text':unit['title']})
    bands=set()
    for removed in assembly.get('removed',[]):
        if 'furniture' in removed['rule'] and removed['text'] not in bands:
            bands.add(removed['text'])
            result.append({'kind':'furniture-band','page':removed['page'],'line':removed['line'],'text':removed['text']})
    for repair in primary.get('repairs',[]):
        if 'redaction' in repair.get('basis',''):
            result.append({'kind':'hidden-removal','page':repair['page'],'order':repair.get('glyph'),'text':repair['old']})
    return result
