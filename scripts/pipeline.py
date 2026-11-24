"""Local Arabic PDF conversion with fail-closed publication."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

import yaml
try: from .markdowntext import escape_label
except ImportError: from markdowntext import escape_label

ROOT = Path(__file__).resolve().parents[1]


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f'Duplicate YAML key: {key}')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def load_yaml(text):
    return yaml.load(text, Loader=UniqueLoader)


class Key(str):
    pass


class ValueDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


ValueDumper.add_representer(str, lambda d,v:d.represent_scalar('tag:yaml.org,2002:str',v,style='"'))
ValueDumper.add_representer(Key, lambda d,v:d.represent_scalar('tag:yaml.org,2002:str',v))


def dump_yaml(data):
    return yaml.dump({Key(k):v for k,v in data.items()}, Dumper=ValueDumper,
                     allow_unicode=True,sort_keys=False,default_flow_style=False,width=10000)


def write_json(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def safe_doc_id(value):
    if not re.fullmatch('[A-Z][a-z0-9]*(-[a-z0-9]+)*',value):
        raise ValueError(f'Invalid document ID: {value}')
    return value


def escape_text(text, inline=False):
    text = re.sub(r'([\\*_`~&<>])',r'\\\1',text)
    text = re.sub(r'\[(?=\^)|(?<=!)\[|\[(?=[^\]]*\](?:\(|\[))',r'\\[',text)
    if not inline:
        text = re.sub(r'^(?=[#>+*~|<\-])',r'\\',text)
        text = re.sub(r'^(\d+)([.)])',r'\1\\\2',text)
    return text


def escape_with_refs(text, inline=False):
    chunks = re.split(r'(\[\^[A-Za-z0-9-]+\])',text)
    return ''.join(c if re.fullmatch(r'\[\^[A-Za-z0-9-]+\]',c) else escape_text(c,inline) for c in chunks)


def discover(root: Path, supplied: Path):
    """Inventory only; identities require an explicit proposal, never a filename guess."""
    result = {'pdfs':[],'other_files':[],'errors':[]}
    seen = {}
    excluded = {'.git','.venv','.qalam','input','vault','work','tests','config','scripts'} if supplied.resolve()==root.resolve() else {'.git','.venv'}
    for path in sorted(supplied.rglob('*'),key=lambda p:p.relative_to(supplied).as_posix()):
        if not path.is_file() or any(part in excluded for part in path.relative_to(supplied).parts[:-1]):
            continue
        relative = path.relative_to(supplied).as_posix()
        if path.suffix.lower() != '.pdf':
            result['other_files'].append(relative)
            continue
        digest = sha256(path)
        item = {'source_path':relative,'size':path.stat().st_size,'sha256':digest}
        if digest in seen:
            item['duplicate_of'] = seen[digest]
        else:
            seen[digest] = relative
            try:
                import pymupdf
                with pymupdf.open(path) as doc:
                    if doc.needs_pass:
                        raise ValueError('Password-protected source')
                    item['pages'] = len(doc)
                    spans = [s for p in list(doc)[:2] for b in p.get_text('dict')['blocks'] if 'lines' in b for l in b['lines'] for s in l['spans']]
                    item['title_candidates'] = [s['text'] for s in sorted(spans,key=lambda s:-s['size'])[:8]]
                    item['title_candidates_basis'] = 'Advisory only; confirm with geometry and render before configuring'
            except Exception as exc:
                item['blocked'] = str(exc)
                result['errors'].append({'source_path':relative,'error':str(exc)})
        result['pdfs'].append(item)
    write_json(root/'work/discovery/inventory.json',result)
    return result


def configure(root, source, doc_id, title_ar, title_en, doc_type='other'):
    safe_doc_id(doc_id)
    config_path = root/'config/documents'/f'{doc_id}.yaml'
    if config_path.exists():
        raise ValueError(f'Configuration already exists: {doc_id}')
    destination = root/'input'/doc_id/source.name
    destination.parent.mkdir(parents=True,exist_ok=True)
    digest = sha256(source)
    if destination.exists() and sha256(destination)!=digest:
        raise ValueError('Refusing to overwrite a different source')
    shutil.copy2(source,destination)
    if sha256(destination)!=digest:
        raise ValueError('Source copy hash mismatch')
    config = {'doc_id':doc_id,'doc_type':doc_type,'title_ar':title_ar,'title_en':title_en,
              'title_en_basis':'descriptive','source_files':[{'original_name':source.name,'sha256':digest,'source_path':source.name,'role':'part'}],
              'proposed':['title_ar','title_en','doc_id'],'calibration':{},'decisions':{}}
    config_path.parent.mkdir(parents=True,exist_ok=True)
    config_path.write_text(yaml.safe_dump(config,allow_unicode=True,sort_keys=False),encoding='utf-8')
    return config


def sources(root,config):
    result = []
    for item in config['source_files']:
        name = item['original_name']
        if Path(name).name!=name or '/' in name or '\\' in name:
            raise ValueError('Source original_name must be a basename')
        path = root/'input'/safe_doc_id(config['doc_id'])/name
        if sha256(path)!=item['sha256']:
            raise ValueError(f'Source SHA-256 changed: {name}')
        result.append((path,item))
    return result


def native(name: str) -> Path:
    configured = os.environ.get(f"BOOK_{name.upper()}")
    if configured:
        return Path(configured).resolve()
    # Check every candidate, so an Xpdf pdftotext earlier on PATH (Git for Windows) is skipped.
    try:
        from booktools import poppler, tesseract
    except ImportError:
        poppler = tesseract = None
    if poppler is not None:
        info = tesseract() if name == "tesseract" else poppler(name)
        if info:
            return Path(info["path"]).resolve()
    found = shutil.which(name)
    if found:
        return Path(found).resolve()
    bases = [Path(os.environ.get("LOCALAPPDATA", "C:/Users/rubaie/AppData/Local")),
             Path("C:/Program Files"), Path("C:/Program Files (x86)")]
    patterns = ([f"Microsoft/WinGet/Packages/*/*/Library/bin/{name}.exe",
                 f"Microsoft/WinGet/Packages/*/Library/bin/{name}.exe",
                 f"Microsoft/WinGet/Links/{name}.exe"] if name != "tesseract"
                else ["Tesseract-OCR/tesseract.exe"])
    for base in bases:
        for pattern in patterns:
            matches = sorted(base.glob(pattern))
            if matches:
                return matches[0].resolve()
    raise RuntimeError(f"Required native tool missing: {name}")


def command(args: list[str | Path]) -> str:
    result = subprocess.run([str(a) for a in args], capture_output=True,
                            encoding="utf-8", errors="replace", timeout=180)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {args[0]}\n{result.stderr}")
    return (result.stdout + result.stderr).strip()


def preflight(root: Path) -> dict:
    result = {"profile": "windows-local" if os.name == "nt" else "linux-repo",
              "python": sys.version, "packages": {}, "tools": {}, "errors": []}
    for package in ("pdfplumber", "pdfminer.six", "PyMuPDF", "python-bidi", "fonttools",
                    "PyYAML", "markdown-it-py", "mdit-py-plugins"):
        try:
            result["packages"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            result["errors"].append(f"Missing Python package: {package}")
    for name in ("pdftotext", "pdftoppm", "pdfinfo", "pdffonts", "tesseract"):
        try:
            path = native(name)
            version = command([path, "--version" if name == "tesseract" else "-v"])
            result["tools"][name] = {"path": str(path), "version": version}
            if name != "tesseract" and "poppler" not in version.lower():
                result["errors"].append(f"Not Poppler: {path}")
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            result["errors"].append(str(exc))
    if "tesseract" in result["tools"]:
        path = Path(result["tools"]["tesseract"]["path"])
        data = Path(os.environ.get("TESSDATA_PREFIX", str(path.parent / "tessdata")))
        result["tessdata"] = str(data)
        langs = command([path, "--tessdata-dir", data, "--list-langs"])
        result["languages"] = langs
        result["models"] = {}
        for language in ("ara", "script/Arabic"):
            model = data / f"{language}.traineddata"
            if language not in [v.replace("\\", "/") for v in langs.splitlines()] or not model.is_file():
                result["errors"].append(f"Missing OCR model: {model}")
            else:
                result["models"][language] = {"path": str(model), "bytes": model.stat().st_size}
    destination = root / "work/session/preflight.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


def read_config(root, doc_id):
    path = root/'config/documents'/f'{safe_doc_id(doc_id)}.yaml'
    config = load_yaml(path.read_text(encoding='utf-8'))
    if config.get('doc_id')!=doc_id:
        raise ValueError('Configuration ID does not match its filename')
    return config


def reader_decisions(config,source=None):
    result = dict(config.get('calibration',{}).get('glyph_decisions',{}))
    for decision in config.get('decisions',{}).values():
        if decision.get('kind')=='glyph':
            result[decision['font']+':'+str(decision['gid'])] = decision['resolution']
    result['settings'] = {k:v for k,v in config.get('calibration',{}).items() if k in ('brackets','gap_em','extra_letters','mark_order','pages')}
    local=config.get('calibration',{}).get('sources',{}).get(source,{})
    result.update(local.get('glyph_decisions',{}))
    result['settings'].update({k:v for k,v in local.items() if k in ('brackets','gap_em','extra_letters','mark_order','pages')})
    return result


def read_parts(root, config, reader, tools=None):
    pages, audits, issues, glyphs, repairs, spot_checks = [], [], [], [], [], []
    comparisons=[]
    seen_pages = set()
    for path,item in sources(root,config):
        data = reader(path,reader_decisions(config,item['original_name']))
        if tools is not None:
            from layout import enrich
            from structure import assemble
            preliminary = assemble(config,data['pages'],config.get('decisions',{}))
            data['cover_pages'] = sorted({b['page'] for b in preliminary['cover']})
            calibration=config.get('calibration',{})
            corrections=calibration.get('sources',{}).get(item['original_name'],{}).get('ocr_corrections',calibration.get('ocr_corrections',[]))
            corrections=[c for c in corrections if c.get('source_file',item['original_name'])==item['original_name']]
            data = enrich(path,data,tools,root/'work/renders'/config['doc_id']/item['sha256'][:12],ocr_corrections=corrections,review_root=root)
            from renderreview import render_evidence
            data['visual_evidence']=render_evidence(path,data,root/'work/renders'/config['doc_id']/item['sha256'][:12],item['sha256'],line_samples=False)
            for index,glyph in enumerate(data.get('glyph_audit',[])):
                glyph['atlas_sheet']=(root/'work/renders'/config['doc_id']/item['sha256'][:12]/f'font-atlas-{index//64+1}.png').relative_to(root).as_posix()
            if any(p.get('class') in ('text','visual','mixed') for p in data['pages']):
                from spotcheck import spotcheck
                spot=spotcheck(path,data,tools,root/'work/renders'/config['doc_id']/'spot'/item['sha256'][:12],root/'work/cache/ocr-build')
                data['issues'].extend(spot['issues'])
                spot_checks.append({'source_file':item['original_name'],**spot})
        count = len(data['pages'])
        first,last = item.get('pages',[1,count])
        if not 1<=first<=last<=count:
            raise ValueError(f'Invalid inclusive page range: {path.name}')
        from provenance import scoped
        data=scoped(data,first,last,(1 if item.get('role','part')=='compare' else len(pages)+1)-first,item['original_name'])
        if item.get('role','part')=='compare':
            comparison_data={**data,'pages':data['pages'][first-1:last]}
            for n,page in enumerate(comparison_data['pages'],1): page['source_page']=page['number'];page['number']=n
            comparisons.append({'source_file':item['original_name'],'data':comparison_data})
            issues.extend({**issue,'source_file':item['original_name'],'compare_source':True} for issue in data.get('issues',[]))
            continue
        for original in data['pages'][first-1:last]:
            key = (item['sha256'],original['number'])
            if key in seen_pages:
                raise ValueError('Overlapping part page ranges')
            seen_pages.add(key)
            page = dict(original)
            page['source_page'] = original['number']
            page['source_file'] = item['original_name']
            page['number'] = len(pages)+1
            pages.append(page)
        audits.append(data.get('audit',{}))
        issues.extend(data.get('issues',[]))
        glyphs.extend(data.get('glyph_audit',[]))
        repairs.extend(data.get('repairs',[]))
    combined={}
    for audit in audits:
        for key,value in audit.items():
            if isinstance(value,(int,float)): combined[key]=combined.get(key,0)+value
            elif isinstance(value,list): combined.setdefault(key,[]).extend(value)
    return {'pages':pages,'audit':combined,'audit_by_source':audits,'issues':issues,'glyph_audit':glyphs,'repairs':repairs,'spot_checks':spot_checks,'comparisons':comparisons}


def scan(root, config, tools):
    from primaryreader import read_pdf
    import pymupdf
    data = read_parts(root,config,read_pdf,tools)
    data['triage'] = []
    for path,item in sources(root,config):
        if item.get('role','part')=='compare':
            continue
        meta = {'source':path.name}
        for name in ('pdfinfo','pdffonts'):
            meta[name] = command([tools['tools'][name]['path'],path])
        advisory=root/'work/cache'/f"{item['sha256']}-poppler.txt"
        advisory.parent.mkdir(parents=True,exist_ok=True)
        command([tools['tools']['pdftotext']['path'],'-enc','UTF-8','-eol','unix',path,advisory])
        meta['advisory_text_path']=str(advisory)
        meta['advisory_characters']=len(advisory.read_text(encoding='utf-8'))
        with pymupdf.open(path) as doc:
            meta['outline'] = doc.get_toc()
            meta['pages'] = len(doc)
        data['triage'].append(meta)
    data['page_classes'] = []
    for page in data['pages']:
        text = ' '.join(l['text'] for l in page['lines'])
        category = page.get('class','text')
        if not text and category!='blank':
            category = 'image'
        elif re.search(r'\ufffd|\(cid:|[\ue000-\uf8ff]',text):
            category = 'garbled'
        page['class'] = category
        data['page_classes'].append({'page':page['number'],'class':category})
        if page.get('rotation'):
            data['issues'].append({'kind':'rotation','page':page['number'],'observed':str(page['rotation']),'status':'open'})
        key=hashlib.sha256(json.dumps([page['source_file'],[i['sha256'] for i in config['source_files']],
                                       page['source_page'],'pdfplumber',tools['packages']['pdfplumber'],
                                       reader_code_hash(),config.get('calibration',{})],sort_keys=True).encode()).hexdigest()
        write_json(root/'work/cache/pages'/f'{key}.json',page)
    write_json(root/'work/cache'/f"{config['doc_id']}-primary.json",data)
    path = root/'work/structure'/f"{config['doc_id']}.yaml"
    path.parent.mkdir(parents=True,exist_ok=True)
    summary = {k:v for k,v in data.items() if k!='pages'}
    path.write_text(yaml.safe_dump(summary,allow_unicode=True,sort_keys=False),encoding='utf-8')
    print(f"SCAN {config['doc_id']} pages={len(data['pages'])} issues={len(data['issues'])}")
    return data


def heading_modes(units):
    bold={u['id'] for u in units if u['level']>6 and u['kind']!='article'}
    ancestors=[]
    paths={}
    for unit in units:
        while ancestors and ancestors[-1]['level']>=unit['level']: ancestors.pop()
        paths[unit['id']]=list(ancestors)
        if unit['kind']=='article' and unit['level']>6:
            bold.update(a['id'] for a in ancestors if a['level']>=6)
        ancestors.append(unit)
    return {u['id']:('bold' if u['id'] in bold else min(6,u['level']-sum(a['id'] in bold for a in paths[u['id']]))) for u in units}


def printed_number(unit):
    fallback=re.search(r'(?:^|-)art([0-9]+)(-bis[0-9]*|-[0-9]+)?(?:-dup[0-9]+)?$',unit['id'])
    value=unit.get('number',fallback.group(1) if fallback else None)
    if value is None: return re.sub(r'^\s*المادة\s*','',re.sub(r'\[\^[^]]+\]','',unit['title'])).strip() or '؟'
    number=str(value)
    suffix=unit.get('number_suffix',(fallback.group(2) or '') if fallback else '')
    if suffix.startswith('-bis'): number+=' مكرر'+(' ('+suffix[4:]+')' if suffix[4:] else '')
    elif suffix.startswith('-') and suffix[1:].isdigit(): number+='/'+suffix[1:]
    return number


def render_markdown(config, assembled, page_count, tools, reader_data=None):
    try:
        from .normalizations import normalization_rows, reading_notes, CODES
    except ImportError:
        from normalizations import normalization_rows, reading_notes, CODES
    units = assembled['units']
    modes=heading_modes(units)
    assembled['bold_divisions']=[u['id'] for u in units if modes[u['id']]=='bold']
    rows=normalization_rows(reader_data or {'pages':[]},assembled,config)
    normalizations=[row['label'] for row in rows]
    codes={token for u in units for token in re.findall(r'(?:^|-)([a-z]+)(?=[0-9]|$)',u['id'])}
    id_codes=[c+' = '+g for c,g in CODES if c in codes]
    levels={}
    for unit in units:
        unit_code='art' if unit['kind']=='article' else unit.get('code')
        if not unit_code:
            tokens=[token for token in re.findall(r'(?:^|-)([a-z]+)(?=[0-9]|$)',unit['id']) if token not in ('bis','dup')]
            unit_code=tokens[-1] if tokens else None
        if unit_code in dict(CODES): levels.setdefault(modes[unit['id']],set()).add(unit_code)
    heading_levels=[('**' if level=='bold' else '#'*level)+' = '+', '.join(c for c,g in CODES if c in used) for level,used in sorted(levels.items(),key=lambda item:str(item[0]))]
    ocr_pages=[str(p['number']) for p in (reader_data or {}).get('pages',[]) if p.get('class') in ('image','garbled','mixed') and p.get('ocr')]
    meta = {'title':config['title_ar'],'doc_id':config['doc_id'],'doc_type':config['doc_type'],
            'title_en':config['title_en'],'title_en_basis':config['title_en_basis'],
            'source_files':[i['original_name'] for i in config['source_files']],
            'source_sha256':[i['sha256'] for i in config['source_files']],
            'pages':page_count,'extraction':'ocr' if assembled.get('all_pages_ocr') else 'mixed' if ocr_pages else 'text_layer',
            'readers':[f"pdfplumber {tools['packages']['pdfplumber']}",f"PyMuPDF {tools['packages']['PyMuPDF']}",
                       'Poppler '+re.search(r'version\s+(\S+)',tools['tools']['pdftotext']['version']).group(1)],
            'id_codes':id_codes,'heading_levels':heading_levels,
            'divisions':sum(u['kind']=='division' for u in units),'articles':sum(u['kind']=='article' for u in units),
            'footnotes':sum(b.get('kind')=='footnote' for u in units for b in u['blocks']),
            'normalizations':normalizations,'schema':'arabic-pdf-single-md/v17'}
    if not id_codes: meta.pop('id_codes')
    if config.get('source_origin'): meta['source_origin']=config['source_origin']
    if ocr_pages or (reader_data or {}).get('spot_checks'):
        version=tools.get('tools',{}).get('tesseract',{}).get('version','')
        match=re.search(r'tesseract\s+v?(\S+)',version,re.I)
        if match: meta['readers'].append('Tesseract '+match.group(1))
    if ocr_pages: meta['ocr_pages']=ocr_pages
    if any(s.get('source_path') for s in config['source_files']):
        meta['source_paths']=[s.get('source_path',s['original_name']) for s in config['source_files']]
    if assembled.get('page_labels'): meta['page_labels']=assembled['page_labels']
    if len([s for s in config['source_files'] if s.get('role','part')=='part'])>1 or any(s.get('pages') for s in config['source_files']):
        mapping=[]
        for source in config['source_files']:
            part_pages=[p for p in (reader_data or {}).get('pages',[]) if p.get('source_file')==source['original_name']]
            if part_pages:
                mapping.append(f"{part_pages[0]['number']}-{part_pages[-1]['number']} = {source['original_name']} {part_pages[0]['source_page']}-{part_pages[-1]['source_page']}")
        meta['source_pages']=mapping
    ordered_keys=('title','doc_id','doc_type','title_en','title_en_basis','source_origin','source_files','source_paths','source_sha256','pages','source_pages','page_labels','extraction','ocr_pages','readers','id_codes','heading_levels','divisions','articles','footnotes','normalizations','schema')
    meta={key:meta[key] for key in ordered_keys if key in meta}
    blocks = ['---\n'+dump_yaml(meta)+'---','<div dir="rtl">',
              '<a id="top" data-pages="'+','.join(str(n) for n in assembled.get('title_pages',[1]))+'"></a>\n# '+escape_text(config['title_ar'],True)]
    blocks.extend(escape_text(b['text']) for b in assembled.get('cover',[]))
    blocks.append('<a id="toc"></a>\n## الفهرس')
    assembled['generated_headings']=[u['title'] for u in units if u['id']=='text']
    blocks.extend(reading_notes(config,assembled,rows))
    index = []
    previous_article=False
    for position,u in enumerate(units):
        title = re.sub(r'\[\^[^]]+\]','',u['title'])
        title = escape_label(title)
        if u['kind']=='article':
            number=printed_number(u)
            entry = f"[{number}](#{u['id']})"
            if previous_article and previous_article==u['level']:
                index[-1]+='، '+entry
                continue
            entry='المواد: '+entry
            previous_article=u['level']
        else:
            entry = f"[{title}](#{u['id']})"
            descendants=[]
            for child in units[position+1:]:
                if child['level']<=u['level']: break
                if child['kind']=='article': descendants.append(child)
            if descendants:
                entry+=' — '+('المادة '+printed_number(descendants[0]) if len(descendants)==1 else 'المواد '+printed_number(descendants[0])+'–'+printed_number(descendants[-1]))
            previous_article=False
        index.append('  '*max(0,u['level']-2)+'- '+entry)
    notes=[n for n in assembled.get('notes',[]) if n['kind']!='repeated-display']
    if notes: index.append('- [ملاحظات على نص المصدر](#notes)')
    blocks.append('\n'.join(index))
    for u in units:
        page_range = str(u['page']) if u['page']==u['end_page'] else f"{u['page']}-{u['end_page']}"
        heading = escape_with_refs(u['title'],True)
        suffix=f" — {u['id']}" if u['id']!='text' and not re.fullmatch(r'back[0-9]+',u['id']) else ''
        line = ('**'+heading+suffix+'**' if modes[u['id']]=='bold' else '#'*modes[u['id']]+' '+heading+suffix)
        def ocr_begin(numbers):
            numbers=sorted(set(numbers))
            source=('صورة الصفحة '+str(numbers[0]) if len(numbers)==1 else 'صورتَي الصفحتين '+str(numbers[0])+' و'+str(numbers[1]) if len(numbers)==2 else 'صور الصفحات '+str(numbers[0])+'–'+str(numbers[-1]))
            return '> ملاحظة المستودع: استُخرج النص التالي بالتعرّف الضوئي على الحروف من '+source+'.'
        ocr_end='> ملاحظة المستودع: انتهى النص المستخرج بالتعرّف الضوئي على الحروف.'
        if u.get('heading_ocr') and not assembled.get('all_pages_ocr'): blocks.append(ocr_begin([u['page']]))
        blocks.append(f'<a id="{u["id"]}" data-pages="{page_range}"></a>\n'+line)
        if u.get('heading_ocr') and not assembled.get('all_pages_ocr'): blocks.append(ocr_end)
        pending=[n for n in notes if n.get('affected_id')==u['id'] and n['kind'] in ('unresolved reading','reading','unresolved heading position')]
        def unresolved_at(text,refs,heading=False):
            for note in list(pending):
                if note['kind']=='unresolved heading position':
                    if not heading: continue
                    if note['observed']!=re.sub(r'\[\^[^]]+\]','',text).strip(): continue
                    message='> ملاحظة المستودع: لم يُحسم موضع العنوان السابق في تقسيمات المصدر ('+note['item_id']+').'
                else:
                    if note['observed'] not in text: continue
                    if note.get('line') is not None and not any((ref['page'],ref['line'])==(note.get('page'),note['line']) for ref in refs): continue
                    message='> ملاحظة المستودع: في النص السابق موضع لم تُحسم قراءته: «'+escape_text(note['observed'],True)+'» ('+note['item_id']+').'
                blocks.append(message);pending.remove(note)
        unresolved_at(u['title'],[{'page':u['page'],'line':i} for i in u.get('heading_lines',[])],True)
        for b in u['blocks']:
            annotate_ocr=b.get('ocr') and not assembled.get('all_pages_ocr')
            if annotate_ocr: blocks.append(ocr_begin([r['page'] for r in b.get('line_refs',[])] or [b['page']]))
            if b.get('kind')=='footnote':
                blocks.append(f"[^{b.get('label_id',b['label'])}]: "+escape_text(b['text'],True))
            elif b.get('kind')=='table':
                if b.get('merged_cells'):
                    from html import escape
                    table=['<table dir="rtl">']
                    for row in b['cells']:
                        table.append('<tr>')
                        for cell in row:
                            if cell is None: continue
                            attributes=''.join(' '+key+'="'+str(cell.get(key,1))+'"' for key in ('rowspan','colspan') if cell.get(key,1)>1)
                            table.append('<td'+attributes+'>'+escape(cell['text']).replace('\n','<br>')+'</td>')
                        table.append('</tr>')
                    table.append('</table>');blocks.append('\n'.join(table))
                    continue
                rows=b['rows']
                table=[]
                for row_index,row in enumerate(rows):
                    values=[]
                    for column,cell in enumerate(row):
                        metadata=b.get('cells',[])
                        entry=metadata[row_index][column] if metadata and metadata[row_index][column] else {}
                        markup=entry.get('markup_text',escape_with_refs(str(cell),True))
                        values.append(markup.replace('|','\\|').replace('\n','<br>'))
                    table.append('| '+' | '.join(values)+' |')
                if table:
                    table.insert(1,'| '+' | '.join('---' for _ in rows[0])+' |')
                    blocks.append('\n'.join(table))
            elif b.get('kind')=='vault-note':
                blocks.append(b['text'])
            else:
                if b.get('label')=='source-annotation':
                    blocks.append('**ملاحظة من المصدر:**')
                blocks.append(escape_with_refs(b['text']))
            if annotate_ocr: blocks.append(ocr_end)
            unresolved_at(b.get('text',''),b.get('line_refs',[]) or [{'page':b['page'],'line':i} for i in b.get('lines',[])])
        if pending: raise ValueError('Unresolved note is not bound to a source span in '+u['id'])
    if notes:
        phrases={'source-error':'خطأ محتمل في المصدر، نُقل كما ورد',
                 'suspected source error, kept as printed':'خطأ محتمل في المصدر، نُقل كما ورد',
                 'numbering-gap':'انقطاع في تسلسل الترقيم في المصدر','numbering gap':'انقطاع في تسلسل الترقيم في المصدر',
                 'duplicate-number':'رقم واحد لنصّين مختلفين في المصدر',
                 'order-break':'خلل في ترتيب الترقيم في المصدر',
                 'unreadable-heading-number':'تعذّرت قراءة رقم العنوان','unresolved heading position':'موضع عنوان غير محسوم',
                 'unresolved reading':'قراءة غير محسومة','reading':'قراءة غير محسومة',
                 'two supplied files differ':'اختلاف بين ملفَّي المصدر' if len(config['source_files'])==2 else 'اختلاف بين ملفات المصدر'}
        blocks.append('<a id="notes"></a>\n## ملاحظات على نص المصدر')
        by_id={u['id']:u for u in units}
        note_lines=[]
        for note in notes:
            unit=by_id[note['affected_id']]
            title=re.sub(r'\[\^[^]]+\]','',unit['title']).rstrip(':– ')
            title=escape_label(title)
            phrase=phrases.get(note['kind'])
            if phrase is None: raise ValueError('Unsupported note kind: '+note['kind'])
            note_lines.append('- ['+title+'](#'+unit['id']+'): «'+escape_text(note['observed'],True)+'» — '+phrase+'.')
        blocks.append('\n'.join(note_lines))
    blocks.append('</div>')
    return '\n\n'.join(blocks)+'\n'


def build(root, config, tools):
    from structure import assemble
    from reviews import active_actions,source_notes
    data = scan(root,config,tools)
    assembled = assemble(config,data['pages'],active_actions(root,config))
    from comparison import apply_comparisons
    apply_comparisons(config,assembled,data.get('comparisons',[]))
    assembled.setdefault('notes',[]).extend(source_notes(root,config))
    assembled['source_notes']=[n for n in assembled['notes'] if n['kind']!='repeated-display']
    assembled['reader_issues'] = data['issues']
    from renderreview import render_blocks
    page_sources={p['number']:{'path':root/'input'/config['doc_id']/p['source_file'],'source_page':p['source_page']} for p in data['pages']}
    block_samples=render_blocks(next(iter(page_sources.values()))['path'],data['pages'],assembled,root/'work/renders'/config['doc_id']/'seeded-blocks',config['source_files'][0]['sha256'],page_sources=page_sources) if page_sources else []
    from reviews import inventory,item_id,observed
    pending={}
    hashes=[s['sha256'] for s in config['source_files']]
    for issue in inventory(data,{'issues':[]},assembled):
        identifier=item_id(config['doc_id'],hashes,issue)
        crop=issue.get('atlas_sheet')
        page=next((p for p in data['pages'] if p['number']==issue.get('page')),None) if not issue.get('compare_source') else None
        name=issue.get('source_file') or (page or {}).get('source_file')
        source=next((s for s in config['source_files'] if s['original_name']==name),None)
        if not crop and source:
            number=issue.get('source_page',(page or {}).get('source_page',issue.get('page')))
            crop=f"work/renders/{config['doc_id']}/{source['sha256'][:12]}/source-page-{number}.png"
        record=pending.setdefault(identifier,{**issue,'item_id':identifier,'observed_text':observed(issue),'observed_values':[],
                        'source_sha256':hashes,'status':'open','crop':crop})
        if observed(issue) not in record['observed_values']: record['observed_values'].append(observed(issue))
    for item in block_samples:
        item['source_sha256']=hashes
        item['crop']=Path(item['crop_path']).relative_to(root).as_posix()
    write_json(root/'work/review'/f"{config['doc_id']}-candidates.json",{'doc_id':config['doc_id'],'items':list(pending.values())+block_samples,'approvals_created':False})
    destination = root/'work/staging'/f"{config['doc_id']}.md"
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(render_markdown(config,assembled,len(data['pages']),tools,data),encoding='utf-8',newline='\n')
    published=root/'vault'/destination.name
    if published.exists():
        from comparison import compare_published
        changes=compare_published(published.read_text(encoding='utf-8'),destination.read_text(encoding='utf-8'))
        changes.update(old_sha256=sha256(published),new_sha256=sha256(destination))
        write_json(root/'work/reports'/f"{config['doc_id']}-changes.json",changes)
    write_json(root/'work/cache'/f"{config['doc_id']}-assembly.json",assembled)
    print(f"BUILD {config['doc_id']} staged={destination} issues={len(assembled.get('issues',[]))}")
    return assembled


def deterministic_build(root,config,tools):
    """Execute two builds; move cache aside instead of deleting recovery evidence."""
    code_before=reader_code_hash()
    build(root,config,tools)
    code_between=reader_code_hash()
    path = root/'work/staging'/f"{config['doc_id']}.md"
    first = sha256(path)
    cache = root/'work/cache'
    if cache.exists():
        recovery = root/'work/recovery'/('cache-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
        if not cache.resolve().is_relative_to(root.resolve()) or not recovery.resolve().is_relative_to(root.resolve()):
            raise ValueError('Cache recovery paths must stay inside the selected project root')
        recovery.parent.mkdir(parents=True,exist_ok=True)
        cache.rename(recovery)
    build(root,config,tools)
    code_after=reader_code_hash()
    second = sha256(path)
    record = {'doc_id':config['doc_id'],'first_sha256':first,'second_sha256':second,
              'passed':first==second and code_before==code_between==code_after,'second_cache_empty_at_start':True,
              'config_sha256':hashlib.sha256(json.dumps(config,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
              'source_sha256':[s['sha256'] for s in config['source_files']],
              'reader_code_sha256':code_after,'code_before':code_before,'code_between':code_between,'code_after':code_after,'packages':tools['packages']}
    write_json(root/'work/session'/f"{config['doc_id']}-determinism.json",record)
    return record


def reader_code_hash():
    return hashlib.sha256(b''.join(p.read_bytes() for p in sorted((ROOT/'scripts').glob('*.py')))).hexdigest()


def verify_document(root,config,tools):
    from verifier import verify
    result = verify(root,config,tools)
    write_json(root/'work/reports'/f"{config['doc_id']}-verification.json",result)
    for line in result['lines']:
        print(line)
    return result


def publish(root,config,tools):
    result = verify_document(root,config,tools)
    if not result['passed']:
        return result
    doc_id = config['doc_id']
    source = root/'work/staging'/f'{doc_id}.md'
    destination = root/'vault'/f'{doc_id}.md'
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        recovery = root/'work/recovery'/f'{doc_id}-{sha256(destination)}.md'
        recovery.parent.mkdir(parents=True,exist_ok=True)
        if not recovery.exists():
            shutil.copy2(destination,recovery)
    temporary = destination.with_suffix('.pending')
    shutil.copy2(source,temporary)
    temporary.replace(destination)
    print(f'PUBLISH {doc_id} sha256={sha256(destination)}')
    return result


def fixture(root, tools):
    doc_id = 'Moral-damage-compensation'
    fixture_root = root/'tests/fixtures'
    config = load_yaml((fixture_root/'configs'/f'{doc_id}.yaml').read_text(encoding='utf-8'))
    sample = fixture_root/'samples'/f'{doc_id}.pdf'
    with tempfile.TemporaryDirectory(prefix='arabic-pdf-fixture-') as temp:
        target = Path(temp)
        destination = target/'input'/doc_id/config['source_files'][0]['original_name']
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(sample,destination)
        if sha256(destination)!=config['source_files'][0]['sha256']:
            raise ValueError('Fixture source copy hash mismatch')
        config_path = target/'config/documents'/f'{doc_id}.yaml'
        config_path.parent.mkdir(parents=True,exist_ok=True)
        config_path.write_text(yaml.safe_dump(config,allow_unicode=True,sort_keys=False),encoding='utf-8')
        review = fixture_root/'review'/f'{doc_id}.yaml'
        if review.exists():
            out = target/'work/review'/review.name
            out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(review,out)
        renders=root/'work/renders'
        if renders.exists():
            shutil.copytree(renders,target/'work/renders',dirs_exist_ok=True)
        deterministic_build(target,config,tools)
        assembled = json.loads((target/'work/cache'/f'{doc_id}-assembly.json').read_text(encoding='utf-8'))
        result = verify_document(target,config,tools)
        preview = root/'work/staging'/f'{doc_id}.md'
        preview.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(target/'work/staging'/preview.name,preview)
        for directory in ('reports','structure','review'):
            origin = target/'work'/directory
            if origin.exists():
                shutil.copytree(origin,root/'work/fixture-results'/directory,dirs_exist_ok=True)
        write_json(root/'work/fixture-results/assembly.json',assembled)
        result['fixture'] = True
        write_json(root/'work/fixture-results/result.json',result)
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=['preflight','discover','configure','scan','build','verify','publish','report','fixture'])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument('--source',type=Path)
    parser.add_argument('--doc')
    parser.add_argument('--all',action='store_true')
    parser.add_argument('--title-ar')
    parser.add_argument('--title-en')
    parser.add_argument('--doc-type',default='other',choices=['law','regulation','decision','guide','research','other'])
    args = parser.parse_args()
    root = args.root.resolve()
    if args.stage=='discover':
        result = discover(root,(args.source or root).resolve())
        print(f"DISCOVERY pdfs={len(result['pdfs'])} other={len(result['other_files'])} blocked={len(result['errors'])}")
        return int(bool(result['errors']))
    if args.stage=='configure':
        if not all((args.source,args.doc,args.title_ar,args.title_en)):
            parser.error('configure requires --source --doc --title-ar --title-en')
        configure(root,args.source.resolve(),args.doc,args.title_ar,args.title_en,args.doc_type)
        return 0
    if args.stage=='report':
        path = root/'work/reports/latest-run.json'
        print(path.read_text(encoding='utf-8') if path.exists() else 'no run recorded')
        return 0
    if args.all and args.stage in ('scan','build','verify','publish') and not list((root/'config/documents').glob('*.yaml')):
        print('no document configured')
        return 0
    tools = preflight(root)
    if tools['errors']:
        return 1
    if args.stage=='preflight':
        return 0
    if args.stage=='fixture':
        return int(not fixture(root,tools)['passed'])
    if args.all:
        documents = [p.stem for p in sorted((root/'config/documents').glob('*.yaml'))]
    elif args.doc:
        documents = [safe_doc_id(args.doc)]
    else:
        parser.error('stage requires --doc or --all')
    if not documents:
        print('no document configured')
        return 0
    results = []
    for doc_id in documents:
        try:
            config = read_config(root,doc_id)
            frozen = config.get('frozen',{}).get('published_sha256')
            if frozen:
                passed = sha256(root/'vault'/f'{doc_id}.md')==frozen
                result = {'passed':passed,'doc_id':doc_id,'frozen':True}
            elif args.stage=='scan':
                scan(root,config,tools)
                result = {'passed':True,'doc_id':doc_id,'stage':'scan'}
            elif args.stage=='build':
                deterministic_build(root,config,tools)
                result = {'passed':True,'doc_id':doc_id,'stage':'build'}
            elif args.stage=='verify':
                result = verify_document(root,config,tools)
            else:
                result = publish(root,config,tools)
            results.append(result)
        except Exception as exc:
            print(f'DOC {doc_id} BLOCKED {type(exc).__name__}: {exc}')
            results.append({'doc_id':doc_id,'passed':False,'error':str(exc)})
    failed = sum(not r['passed'] for r in results)
    print(f"RUN {'FAIL' if failed else 'PASS'} documents={len(documents)} failed={failed}")
    write_json(root/'work/reports/latest-run.json',{'started':datetime.now(timezone.utc).isoformat(),'stage':args.stage,'results':results,'failed':failed})
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
