"""Independent, fail-closed Markdown/source acceptance checks.

No writer is used to derive expected Markdown. Ordered source events are compared
with fresh source evidence; a staged checksum is never accepted as evidence.
"""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata as ud

import yaml


NAMES={1:'Preflight',2:'Coverage',3:'Letter conservation',4:'Reader agreement',
       5:'Exact wording',6:'Order',7:'Structure',8:'IDs and links',
       9:'Markdown and characters',10:'Visual checks',11:'Determinism',12:'Mutation'}
_CONTROLS=set('\u00ad\u061c\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff')
_WORD_LIGATURES={chr(i) for i in range(0xFDF0,0xFDFD)}-{'ﷲ'}


class UniqueLoader(yaml.SafeLoader):
    pass


def _unique(loader,node,deep=False):
    result={}
    for k,v in node.value:
        name=loader.construct_object(k,deep=deep)
        if name in result:
            raise ValueError(f'Duplicate YAML key: {name}')
        result[name]=loader.construct_object(v,deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,_unique)


def _yaml(text):
    return yaml.load(text,Loader=UniqueLoader)


def _digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def _unescape(text):
    return re.sub(r'\\([!"#$%&\'()*+,\-./:;<=>?@\[\]\\^_`{|}~])',r'\1',text)


def _letters(text):
    return ''.join(c for c in ud.normalize('NFC',text) if ud.category(c).startswith('L'))


def _events(evidence):
    result=[]
    for b in evidence.get('cover',[]):
        result.append(('paragraph','cover',b['text'],''))
    for u in evidence.get('units',[]):
        result.append(('heading',u['id'],u['title'],u['level']))
        for b in u.get('blocks',[]):
            if b.get('kind')=='vault-note': continue
            if b.get('kind')=='footnote':
                result.append(('footnote',u['id'],b['text'],b.get('label_id',b.get('label',''))))
            elif b.get('kind')=='table':
                result.append(('table',u['id'],json.dumps(b['rows'],ensure_ascii=False),''))
            else:
                result.append(('paragraph',u['id'],b['text'],b.get('label','')))
    return result


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.value=[]
    def handle_data(self,data):
        self.value.append(data)


class TableReader(HTMLParser):
    """Parse emitted HTML spans without using PDF table or writer routines."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[];self.occupied={};self.row=-1;self.column=0;self.cell=None;self.errors=[]
    def handle_starttag(self,tag,attrs):
        attributes=dict(attrs)
        if tag=='table':
            if attributes!={'dir':'rtl'}: self.errors.append('Table direction differs')
        elif tag=='tr': self.row+=1;self.column=0;self.rows.append([])
        elif tag in ('td','th'):
            while (self.row,self.column) in self.occupied: self.column+=1
            try:
                rs=int(attributes.get('rowspan',1));cs=int(attributes.get('colspan',1))
                if not 1<=rs<=1000 or not 1<=cs<=1000: raise ValueError()
                self.cell=[self.column,rs,cs,[]]
            except ValueError: self.errors.append('Invalid span');self.cell=[self.column,1,1,[]]
        elif tag=='br' and self.cell is not None: self.cell[3].append('\n')
        else: self.errors.append('Unexpected table tag: '+tag)
    def handle_data(self,data):
        if self.cell is not None: self.cell[3].append(data)
        elif data.strip(): self.errors.append('Text outside cell')
    def handle_endtag(self,tag):
        if tag not in ('td','th'): return
        if self.cell is None: self.errors.append('Unexpected cell close');return
        column,rs,cs,parts=self.cell
        for y in range(self.row,self.row+rs):
            for x in range(column,column+cs):
                if (y,x) in self.occupied: self.errors.append('Overlapping span')
                self.occupied[y,x]=''.join(parts) if (y,x)==(self.row,column) else ''
        self.column=column+cs;self.cell=None
    def values(self):
        width=max((x+1 for y,x in self.occupied),default=0)
        if any(y>=len(self.rows) for y,x in self.occupied): self.errors.append('Span extends beyond table')
        return [[self.occupied.get((y,x),'') for x in range(width)] for y in range(len(self.rows))]


def validate_text(text: str, config: dict, independent_evidence: dict) -> dict:
    """Pure content check. Evidence is source text/units, never expected Markdown.

    ``checks`` maps acceptance numbers to lists of deficiencies (empty is good).
    External A1/A4/A10/A11 are deliberately handled by verify, not asserted here.
    """
    checks={n:[] for n in (2,3,5,6,7,8,9)}
    def fail(number,message): checks[number].append(message)
    expected=_events(independent_evidence)
    # Reconstruct the source ancestor paths independently of the writer.
    source_units=independent_evidence.get('units',[])
    source_by_id={u['id']:u for u in source_units}
    bold_ids={u['id'] for u in source_units if u['level']>6 and u.get('kind')!='article'}
    paths={};stack=[]
    for u in source_units:
        while stack and stack[-1]['level']>=u['level']: stack.pop()
        paths[u['id']]=list(stack)
        if u.get('kind')=='article' and u['level']>6: bold_ids.update(a['id'] for a in stack if a['level']>=6)
        stack.append(u)
    if not independent_evidence.get('units'):
        fail(5,'Independent source unit evidence missing')
    front=re.match(r'\A---\r?\n(.*?)\r?\n---\r?\n',text,re.S)
    meta={}
    if not front:
        fail(9,'Missing delimited YAML frontmatter')
        body=text
    else:
        body=text[front.end():]
        try:
            meta=_yaml(front.group(1))
            if not isinstance(meta,dict): raise ValueError('Frontmatter is not a mapping')
            if any(isinstance(v,dict) or isinstance(v,list) and any(isinstance(i,(dict,list)) for i in v) for v in meta.values()):
                fail(9,'Frontmatter must be flat (scalar values or scalar lists)')
            for k,wanted in (('doc_id',config.get('doc_id')),('title',config.get('title_ar'))):
                if wanted is not None and meta.get(k)!=wanted: fail(9,f'Frontmatter {k} differs from configuration')
            if config.get('source_files'):
                if meta.get('source_files')!=[s['original_name'] for s in config['source_files']]: fail(9,'Source filename metadata differs')
                if meta.get('source_sha256')!=[s['sha256'] for s in config['source_files']]: fail(9,'Source hash metadata differs')
            if meta.get('schema'):
                order=('title','doc_id','doc_type','title_en','title_en_basis','source_origin','source_files','source_paths','source_sha256','pages','source_pages','page_labels','extraction','ocr_pages','readers','id_codes','heading_levels','divisions','articles','footnotes','normalizations','schema')
                if list(meta)!=[key for key in order if key in meta]: fail(9,'Metadata key order or schema keys differ')
                for key,wanted in (('divisions',sum(u.get('kind')=='division' for u in source_units)),('articles',sum(u.get('kind')=='article' for u in source_units)),('footnotes',sum(b.get('kind')=='footnote' for u in source_units for b in u['blocks']))):
                    if meta.get(key)!=wanted: fail(9,'Metadata source count differs: '+key)
                if independent_evidence.get('page_labels') and meta.get('page_labels')!=independent_evidence['page_labels']: fail(9,'Printed page-label mapping differs')
        except (ValueError,yaml.YAMLError,TypeError) as exc:
            fail(9,str(exc))
    if body.count('<div dir="rtl">')!=1 or body.count('</div>')!=1 or body.rstrip().splitlines()[-1:]!=['</div>']:
        fail(9,'Exactly one RTL wrapper must close on the last line')
    phrases={'source-error':'خطأ محتمل في المصدر، نُقل كما ورد',
             'suspected source error, kept as printed':'خطأ محتمل في المصدر، نُقل كما ورد',
             'numbering-gap':'انقطاع في تسلسل الترقيم في المصدر','numbering gap':'انقطاع في تسلسل الترقيم في المصدر',
             'duplicate-number':'رقم واحد لنصّين مختلفين في المصدر','order-break':'خلل في ترتيب الترقيم في المصدر',
             'unreadable-heading-number':'تعذّرت قراءة رقم العنوان','unresolved heading position':'موضع عنوان غير محسوم',
             'unresolved reading':'قراءة غير محسومة','reading':'قراءة غير محسومة',
             'two supplied files differ':'اختلاف بين ملفَّي المصدر' if len(config.get('source_files',[]))==2 else 'اختلاف بين ملفات المصدر'}
    expected_notes=[(n['affected_id'],n['observed'],phrases.get(n['kind'],'UNSUPPORTED')) for n in independent_evidence.get('notes',[]) if n['kind']!='repeated-display']
    note_section=body.split('<a id="notes"></a>',1)[1] if '<a id="notes"></a>' in body else ''
    actual_notes=[(unit,_unescape(value),phrase) for unit,value,phrase in re.findall(r'(?m)^- .+?\]\(#([^)]+)\): «(.*)» — (.*)\.$',note_section)]
    if expected_notes!=actual_notes: fail(9,'Source notes differ from source-bound findings or comparison evidence')
    anchors=re.findall(r'<a\s+id="([^"]+)"(?:\s+data-pages="([^"]*)")?\s*></a>',body)
    ids=[a[0] for a in anchors]
    if len(ids)!=len(set(ids)): fail(8,'Duplicate anchor ID')
    invalid=[i for i in ids if not re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*',i)]
    if invalid: fail(8,'Invalid IDs: '+', '.join(invalid))
    wanted_ids=[u['id'] for u in independent_evidence.get('units',[])]
    if Counter(ids)!=Counter(['top','toc']+wanted_ids+(['notes'] if 'notes' in ids else [])):
        fail(8,'Anchors do not match source units and generated anchors')
    links=re.findall(r'(?<!\\)\]\(#([^)]+)\)',body)
    index_start=body.find('<a id="toc"></a>')
    next_anchor=re.search(r'<a\s+id="(?!toc")',body[index_start+len('<a id="toc"></a>'):]) if index_start>=0 else None
    index_end=index_start+len('<a id="toc"></a>')+next_anchor.start() if next_anchor else len(body)
    index_links=re.findall(r'(?<!\\)\]\(#([^)]+)\)',body[index_start:index_end])
    if Counter(index_links)!=Counter(wanted_ids+(['notes'] if 'notes' in ids else [])): fail(8,'Index must link every source unit exactly once')
    if index_links!=wanted_ids+(['notes'] if 'notes' in ids else []): fail(8,'Index link order differs from source order')
    def number_label(unit):
        match=re.search(r'(?:^|-)art([0-9]+)(-bis[0-9]*|-[0-9]+)?(?:-dup[0-9]+)?$',unit['id'])
        number=unit.get('number',match.group(1) if match else None)
        if number is None: return re.sub(r'^\s*المادة\s*','',re.sub(r'\[\^[^]]+\]','',unit['title'])).strip() or '؟'
        suffix=unit.get('number_suffix',(match.group(2) or '') if match else '')
        result=str(number)
        if suffix.startswith('-bis'): result+=' مكرر'+(' ('+suffix[4:]+')' if suffix[4:] else '')
        elif suffix.startswith('-') and suffix[1:].isdigit(): result+='/'+suffix[1:]
        return result
    labels=[(_unescape(label),identifier,tail) for label,identifier,tail in re.findall(r'\[((?:\\.|[^\]])*)\]\(#([^)]+)\)([^\n]*)',body[index_start:index_end])]
    # Parse each line's individual links too: article lists contain several links.
    actual_labels=[(_unescape(label),identifier) for label,identifier in re.findall(r'\[((?:\\.|[^\]])*)\]\(#([^)]+)\)',body[index_start:index_end])]
    expected_labels=[(number_label(u) if u.get('kind')=='article' else re.sub(r'\[\^[^]]+\]','',u['title']),u['id']) for u in source_units]
    if 'notes' in ids: expected_labels.append(('ملاحظات على نص المصدر','notes'))
    if actual_labels!=expected_labels: fail(8,'Index labels differ from printed headings or numbers')
    for position,u in enumerate(source_units):
        if u.get('kind')=='article': continue
        articles=[]
        for child in source_units[position+1:]:
            if child['level']<=u['level']: break
            if child.get('kind')=='article': articles.append(child)
        suffix=(' — المادة '+number_label(articles[0]) if len(articles)==1 else ' — المواد '+number_label(articles[0])+'–'+number_label(articles[-1])) if articles else ''
        tails=[tail for label,identifier,tail in labels if identifier==u['id']]
        if tails!=[suffix]: fail(8,'Index article range differs for '+u['id'])
    if any(link not in ids for link in links): fail(8,'Broken local link')
    definitions=re.findall(r'^\[\^([^]]+)\]:',body,re.M)
    reference_body=re.sub(r'^\[\^[^]]+\]:.*$','',body,flags=re.M)
    references=re.findall(r'(?<!\\)\[\^([^]]+)\]',reference_body)
    if len(definitions)!=len(set(definitions)): fail(8,'Duplicate footnote definition')
    if set(definitions)!=set(references): fail(8,'Footnote references/definitions do not pair')
    found=[]
    unit='cover'
    in_index=False
    in_notes=False
    label=''
    h1=[]
    previous_level=1
    raw_source=[];vault_notes=[];index_notes=[]
    for chunk in re.split(r'\n\s*\n',body.strip()):
        lines=chunk.splitlines()
        kept=[]
        for line in lines:
            if line in ('<div dir="rtl">','</div>'): continue
            anchor=re.fullmatch(r'<a\s+id="([^"]+)"(?:\s+data-pages="[^"]*")?\s*></a>',line)
            if anchor:
                if anchor.group(1)=='notes': in_notes=True
                continue
            kept.append(line)
        chunk='\n'.join(kept)
        if not chunk: continue
        division=re.fullmatch(r'\*\*(.*) — ([a-z][a-z0-9-]*)\*\*',chunk)
        if division:
            title,unit=division.groups()
            if unit not in bold_ids: fail(7,'Unexpected bold division: '+unit)
            source=source_by_id.get(unit,{})
            found.append(('heading',unit,_unescape(title),source.get('level',0)))
            in_index=False
            continue
        heading=re.match(r'^(#{1,6}) (.*)$',chunk)
        if heading:
            level=len(heading.group(1)); value=_unescape(heading.group(2))
            if level==1:
                h1.append(value)
                continue
            if value=='الفهرس': in_index=True; continue
            if value=='ملاحظات على نص المصدر' and in_notes: continue
            match=re.fullmatch(r'(.*) — ([a-z][a-z0-9-]*)',value)
            if match:
                title,unit=match.groups()
            elif value in ('نص المصدر','نص ورد قبل أول عنوان'):
                title,unit=value,'text'
            else:
                fail(7,'Unrecognized source heading: '+value)
                title,unit=value,'?'
            in_index=False
            if unit in source_by_id:
                source=source_by_id[unit]
                wanted=min(6,source['level']-sum(a['id'] in bold_ids for a in paths[unit]))
                if unit in bold_ids or level!=wanted: fail(7,'Incorrect heading depth or division form: '+unit)
            if level>previous_level+1: fail(7,'Skipped heading level')
            previous_level=level
            found.append(('heading',unit,title,source_by_id.get(unit,{}).get('level',level)))
            continue
        if in_notes: continue
        if in_index:
            if all(re.match(r'^\s*- ',l) for l in chunk.splitlines()): continue
            if chunk.startswith('> ملاحظة المستودع: استُخرج النص التالي'):
                vault_notes.append((_unescape(chunk),len(found)));continue
            if chunk.startswith('> ملاحظة المستودع:'):
                index_notes.append(chunk);continue
            fail(7,'Unexpected generated-index content')
            continue
        if chunk.startswith('<table'):
            parser=TableReader();parser.feed(chunk);rows=parser.values()
            if parser.errors: fail(9,'Invalid HTML table: '+str(parser.errors))
            found.append(('table',unit,json.dumps(rows,ensure_ascii=False),''))
            continue
        if chunk.startswith('|'):
            from markdown_it import MarkdownIt
            tokens=MarkdownIt('commonmark').enable('table').parse(chunk)
            if not tokens or tokens[0].type!='table_open':
                fail(9,'Invalid Markdown table');continue
            rows=[]; row=None
            for token in tokens:
                if token.type=='tr_open': row=[]
                elif token.type=='inline' and row is not None:
                    value=''
                    for child in token.children or []:
                        if child.type in ('text','code_inline'): value+=child.content
                        elif child.type in ('softbreak','hardbreak'): value+='\n'
                        elif child.type=='html_inline' and re.fullmatch(r'<br\s*/?>',child.content,re.I): value+='\n'
                        else: fail(9,'Unsupported source formatting in table cell')
                    row.append(value)
                elif token.type=='tr_close': rows.append(row);row=None
            found.append(('table',unit,json.dumps(rows,ensure_ascii=False),''))
            continue
        if chunk=='**ملاحظة من المصدر:**':
            if label: fail(7,'Consecutive source annotation labels')
            label='source-annotation'
            continue
        if chunk.startswith('> ملاحظة المستودع:'):
            vault_notes.append((_unescape(chunk),len(found)));continue
        foot=re.match(r'^\[\^([^]]+)\]: (.*)$',chunk,re.S)
        if foot:
            found.append(('footnote',unit,_unescape(foot.group(2)),foot.group(1)))
            raw_source.append((foot.group(2),_unescape(foot.group(2))))
            continue
        value=_unescape(chunk)
        if re.match(r'^(?:[–\[\s]*)(?:تم تعديل|تم إلغاء|ألغيت|تم حذف|حذفت|تمت إضافة|تم إضافة|أضيفت|تم إحلال|أعيد ترقيم|تضمن المرسوم)',value) and not label:
            fail(7,'Unlabeled source annotation')
        if re.match(r'^(?:#{1,6}\s|>\s|[-+*]\s|\d+[.)]\s|<)',chunk):
            fail(9,'Unescaped source Markdown block syntax')
        if '\n' in chunk: fail(9,'Unexpected adjacent nonblank source lines')
        found.append(('paragraph',unit,value,label))
        raw_source.append((chunk,value))
        label=''
    if label: fail(7,'Source annotation label has no paragraph')
    wanted_vault_notes=[]
    def ocr_notes(numbers):
        numbers=sorted(set(numbers))
        page_description=('صورة الصفحة '+str(numbers[0]) if len(numbers)==1 else 'صورتَي الصفحتين '+str(numbers[0])+' و'+str(numbers[1]) if len(numbers)==2 else 'صور الصفحات '+str(numbers[0])+'–'+str(numbers[-1]))
        return ['> ملاحظة المستودع: استُخرج النص التالي بالتعرّف الضوئي على الحروف من '+page_description+'.',
                '> ملاحظة المستودع: انتهى النص المستخرج بالتعرّف الضوئي على الحروف.']
    event_position=len(independent_evidence.get('cover',[]))
    def want(message): wanted_vault_notes.append((_unescape(message),event_position))
    for u in independent_evidence.get('units',[]):
        heading_pair=ocr_notes([u['page']]) if u.get('heading_ocr') and not independent_evidence.get('all_pages_ocr') else []
        if heading_pair: want(heading_pair[0])
        event_position+=1
        if heading_pair: want(heading_pair[1])
        pending=[n for n in independent_evidence.get('notes',[]) if n.get('affected_id')==u['id'] and n['kind'] in ('unresolved reading','reading','unresolved heading position')]
        def span_notes(value,refs,heading=False):
            for note in list(pending):
                if note['kind']=='unresolved heading position':
                    if not heading: continue
                    if note['observed']!=re.sub(r'\[\^[^]]+\]','',value).strip(): continue
                    want('> ملاحظة المستودع: لم يُحسم موضع العنوان السابق في تقسيمات المصدر ('+note['item_id']+').')
                else:
                    if note['observed'] not in value: continue
                    if note.get('line') is not None and not any((ref['page'],ref['line'])==(note.get('page'),note['line']) for ref in refs): continue
                    want('> ملاحظة المستودع: في النص السابق موضع لم تُحسم قراءته: «'+note['observed']+'» ('+note['item_id']+').')
                pending.remove(note)
        span_notes(u['title'],[{'page':u['page'],'line':i} for i in u.get('heading_lines',[])],True)
        for b in u['blocks']:
            pair=ocr_notes([r['page'] for r in b.get('line_refs',[])] or [b['page']]) if b.get('ocr') and not independent_evidence.get('all_pages_ocr') else []
            if pair: want(pair[0])
            if b.get('kind')=='vault-note': want(b['text'])
            else: event_position+=1
            if pair: want(pair[1])
            span_notes(b.get('text',''),b.get('line_refs',[]) or [{'page':b['page'],'line':i} for i in b.get('lines',[])])
        if pending: fail(9,'Source note is not bound to an emitted span')
    if vault_notes!=wanted_vault_notes: fail(9,'In-place vault notes differ from source findings')
    if h1!=[config.get('title_ar')]: fail(7,'Exactly one matching H1 required')
    if found!=expected:
        mismatch=next((i for i,(a,b) in enumerate(zip(found,expected)) if a!=b),min(len(found),len(expected)))
        fail(5,f'Ordered source blocks differ at event {mismatch}; expected={len(expected)}, found={len(found)}')
    expected_keys=Counter(_letters(e[2]) for e in expected)
    found_keys=Counter(_letters(e[2]) for e in found)
    if expected_keys!=found_keys: fail(3,'Source line/block letter-key multiset differs')
    if [e for e in found if e[0]=='heading']!=[e for e in expected if e[0]=='heading']:
        fail(7,'Printed heading skeleton differs from independent source evidence')
    for u in independent_evidence.get('units',[]):
        if not u.get('blocks') and not any(v['id'].startswith(u['id']+'-') for v in independent_evidence['units']):
            fail(7,'Unit has neither text nor children: '+u['id'])
    for event in found:
        if event[0]=='heading': continue
        text_=re.sub(r'\[\^[^]]+\]','',event[2])
        if event[0]=='table': text_=' '.join(cell for row in json.loads(event[2]) for cell in row)
        stack=[]
        pairs={')':'(',']':'[','}':'{','»':'«','›':'‹'}
        for pos,c in enumerate(text_):
            if c in pairs.values(): stack.append(c)
            elif c in pairs:
                if c==')' and not stack and re.match(r'^\s*(?:\d+|[اأبجدهوزحطيكلم])\)$',text_[:pos+1]): continue
                if not stack or stack.pop()!=pairs[c]:
                    fail(6,'Unpaired or reversed source bracket in '+event[1]); break
        if stack: fail(6,'Open source bracket in '+event[1])
    source_text='\n'.join(e[2] for e in found)
    for c in source_text:
        cp=ord(c)
        if c in _CONTROLS or c=='\ufffd' or 0xE000<=cp<=0xF8FF or 0x0660<=cp<=0x0669 or 0x06F0<=cp<=0x06F9:
            fail(9,f'Forbidden source character U+{cp:04X}'); break
        if (0xFB50<=cp<=0xFDFF or 0xFE70<=cp<=0xFEFC) and c not in _WORD_LIGATURES and ud.normalize('NFKC',c)!=c:
            fail(9,f'Unnormalized presentation form U+{cp:04X}'); break
        if ud.category(c)=='Lo' and 'ARABIC' in ud.name(c,'') and c not in _WORD_LIGATURES and not (0x0621<=cp<=0x063A or 0x0641<=cp<=0x064A or cp==0x0671 or c in config.get('extra_letters','')):
            fail(9,f'Undecided Arabic look-alike U+{cp:04X}'); break
    if '(cid:' in source_text: fail(9,'Undecoded CID in source')
    if re.search(r'\\u[0-9A-Fa-f]{4}',text): fail(9,'Literal Unicode escape')
    if any(line.rstrip()!=line for line in text.splitlines()): fail(9,'Trailing whitespace')
    try:
        from markdown_it import MarkdownIt
        from mdit_py_plugins.footnote import footnote_plugin
        parser=MarkdownIt('commonmark').enable('table').use(footnote_plugin)
        for raw,wanted in raw_source:
            # References are generated, and source punctuation must survive rendering.
            raw=re.sub(r'(?<!\\)\[\^([^]]+)\]',r'FOOTNOTE-\1',raw)
            wanted=re.sub(r'\[\^([^]]+)\]',r'FOOTNOTE-\1',wanted)
            html=parser.render(raw)
            reader=_Text(); reader.feed(html)
            if ''.join(reader.value).strip()!=wanted:
                fail(9,'Markdown render round-trip changes source text'); break
    except ImportError as exc:
        fail(9,'Render round-trip dependency missing: '+str(exc))
    return dict(passed=not any(checks.values()),checks=checks,events=found,metadata=meta,titles=h1,index_notes=index_notes)


def source_conservation(validation,evidence,pages):
    """Check raw fresh PDF lines, even if the assembler made the same mistake twice."""
    native={(p['number'],i):line['text'] for p in pages for i,line in enumerate(p['lines'])}
    removed={(r['page'],r['line']) for r in evidence.get('removed',[])}
    kept=set(native)-removed
    footnotes=[b for u in evidence.get('units',[]) for b in u['blocks'] if b['kind']=='footnote']
    labels={b.get('label_id',b.get('label')):('\0footnote:'+str(b.get('label_id',b.get('label')))+'\0' if b.get('reference_occurrences') else b.get('reference_mark',b.get('source_label',b.get('label','')))) for b in footnotes}
    reading_rank={}
    for page in pages:
        sequence=list(range(len(page['lines'])))
        columns=page.get('columns',[])
        if columns:
            assigned=[i for col in columns for i in col.get('line_indices',[])]
            if len(assigned)==len(set(assigned)):
                first=min((s['bbox'][1] for col in columns for s in col.get('source_order',[])),default=0)
                untouched=[i for i in sequence if i not in assigned]
                sequence=[i for i in untouched if page['lines'][i]['top']<first]
                sequence.extend(i for col in columns for i in dict.fromkeys(s['line'] for s in col.get('source_order',[])))
                sequence.extend(i for i in untouched if page['lines'][i]['top']>=first)
        reading_rank.update({(page['number'],index):(page['number'],rank) for rank,index in enumerate(sequence)})
    def printed_references(text,refs,bounds=None):
        groups={}
        for note in footnotes:
            identifier=note.get('label_id',note.get('label'))
            for occurrence in note.get('reference_occurrences',[]):
                if (occurrence['page'],occurrence['line']) not in refs: continue
                if occurrence.get('bounds')!=bounds: continue
                identity=(occurrence['page'],occurrence['line'],occurrence['context'])
                groups.setdefault(identity,[]).append((occurrence['start'],occurrence['end'],labels[identifier]))
        for (page,line,context),spans in sorted(groups.items(),key=lambda item:reading_rank.get(item[0][:2],item[0][:2])):
            converted=context
            for start,end,token in sorted(spans,reverse=True): converted=converted[:start]+token+converted[end:]
            text=text.replace(context,converted,1)
        return text
    def key(text):
        text=re.sub(r'\[\^([^]]+)\]',lambda m:str(labels.get(m.group(1),m.group(1))),text)
        return ''.join(c for c in ud.normalize('NFC',text) if not c.isspace() and c!='ـ')
    def literal(text):
        text=re.sub(r'\[\^([^]]+)\]',lambda m:str(labels.get(m.group(1),m.group(1))),text)
        return re.sub(r'\s+',' ',ud.normalize('NFC',text)).strip()
    specs=[]
    for block in evidence.get('cover',[]): specs.append(('paragraph',block))
    for unit in evidence.get('units',[]):
        specs.append(('heading',{'page':unit['page'],'lines':unit.get('heading_lines',[]),'generated':unit['id']=='text'}))
        specs.extend((b['kind'],b) for b in unit['blocks'] if b['kind']!='vault-note')
    actual=validation.get('events',[])
    errors=[]
    if len(actual)!=len(specs): return ['Published source-event count does not cover fresh PDF blocks']
    entries=[];covered=set()
    footnote_prefixes={}
    for (kind,block),event in zip(specs,actual):
        refs=[(r['page'],r['line']) for r in block.get('line_refs',[])] or [(block['page'],i) for i in block.get('lines',[])]
        if block.get('generated'): continue
        if not refs:
            errors.append('Source block lacks fresh PDF-line provenance');continue
        if any(ref not in native or ref in removed for ref in refs):
            errors.append('Source block points at missing or removed PDF lines');continue
        if kind=='table':
            try:
                rows=json.loads(event[2])
                cells=block.get('cells',[])
                if not cells or len(rows)!=len(cells): raise ValueError('missing cell evidence')
                rectangles=[cell['bbox'] for row in cells for cell in row if cell]
                for ref in refs:
                    for glyph in pages[ref[0]-1]['lines'][ref[1]].get('glyphs',[]):
                        if not glyph['text'].strip(): continue
                        x=(glyph['x0']+glyph['x1'])/2;y=(glyph['top']+glyph['bottom'])/2
                        if sum(a<=x<c and b<=y<d for a,b,c,d in rectangles)!=1:
                            raise ValueError('source glyph omitted from cells or assigned twice')
                try: from .layout import region_text
                except ImportError: from layout import region_text
                for row_index,row in enumerate(cells):
                    if len(rows[row_index])!=len(row): raise ValueError('cell count differs')
                    for col_index,cell in enumerate(row):
                        if cell is None:
                            if rows[row_index][col_index]: raise ValueError('text in merged placeholder')
                            continue
                        x0,y0,x1,y1=cell['bbox']; readings=[]
                        for ref in refs:
                            line=pages[ref[0]-1]['lines'][ref[1]]
                            glyphs=[g for g in line.get('glyphs',[]) if x0<=(g['x0']+g['x1'])/2<x1 and y0<=(g['top']+g['bottom'])/2<y1]
                            if glyphs: readings.append(region_text(glyphs,line))
                        expected_cell=printed_references('\n'.join(readings),refs,cell['bbox'])
                        if literal(expected_cell)!=literal(rows[row_index][col_index]): raise ValueError('fresh cell glyph reading differs')
                covered.update(refs)
            except (ValueError,KeyError,IndexError,TypeError) as exc:
                errors.append('Table source conservation: '+str(exc))
            continue
        covered.update(refs)
        if kind=='footnote': footnote_prefixes[refs[0]]=str(block.get('source_label',''))
        value=event[2]
        if block.get('hemistichs'): value=value.replace(' '+block.get('hemistich_separator','…')+' ',' ')
        entries.append({'refs':refs,'text':value,'spacing_change':bool(block.get('hemistichs'))})
    title_refs=[(r['page'],r['line']) for r in evidence.get('title_lines',[])]
    if title_refs:
        covered.update(title_refs)
        entries.append({'refs':title_refs,'text':' '.join(validation.get('titles',[]))})
    elif validation.get('titles'):
        errors.append('H1 title has no matching printed-title provenance')
    uncovered=kept-covered
    if uncovered: errors.append(f'Kept PDF lines absent from emitted source: {len(uncovered)}')
    # A designation and its inline wording share a line. Join only overlapping
    # provenance components before comparing their independently read strings.
    components=[]
    for entry in entries:
        hits=[c for c in components if set(entry['refs'])&c['refs']]
        if not hits: components.append({'refs':set(entry['refs']),'entries':[entry]});continue
        owner=hits[0];owner['refs'].update(entry['refs']);owner['entries'].append(entry)
        for other in hits[1:]:
            owner['refs'].update(other['refs']);owner['entries'].extend(other['entries']);components.remove(other)
    for component in components:
        expected=[];source_strings=[]
        ordered_refs=sorted(component['refs'],key=lambda ref:reading_rank.get(ref,ref))
        for ref in ordered_refs:
            text=native[ref]
            prefix=footnote_prefixes.get(ref)
            if prefix and text.startswith(prefix): text=text[len(prefix):].lstrip()
            source_strings.append(text)
        source_text=printed_references(' '.join(source_strings),component['refs'])
        printed=key(source_text)
        published=''.join(key(e['text']) for e in component['entries'])
        if printed!=published:
            errors.append('Fresh PDF line conservation mismatch at '+str(sorted(component['refs'])[0]))
        if len(component['entries'])==1 and not component['entries'][0].get('spacing_change'):
            if literal(source_text)!=literal(component['entries'][0]['text']):
                errors.append('Fresh PDF literal spacing differs at '+str(sorted(component['refs'])[0]))
    return errors


def mutation_cases(text: str, evidence: dict) -> list[dict]:
    """Actual temporary mutations; inapplicable cases contain no fabricated result."""
    paragraphs=[e[2] for e in _events(evidence) if e[0]=='paragraph']
    candidates=[]
    def add(name,old,new):
        changed=text.replace(old,new,1) if old and old in text and old!=new else None
        candidates.append(dict(name=name,applicable=changed is not None,text=changed))
    available=[p for p in paragraphs if p in text]
    def select(pattern):
        return next((p for p in available if re.search(pattern,p)),'')
    source=select(r'[\u0621-\u063a\u0641-\u064a]')
    letter=re.search(r'[\u0621-\u063a\u0641-\u064a]',source)
    add('changed-letter',source,source[:letter.start()]+('ب' if letter.group()!='ب' else 'ت')+source[letter.end():] if letter else source)
    source=select(r'[\u064b-\u065f]')
    mark=re.search(r'[\u064b-\u065f]',source)
    add('moved-mark',source,source[:mark.start()]+source[mark.end():]+mark.group() if mark else source)
    source=select(' ')
    add('space-removed',source,source.replace(' ','',1))
    source=select(r'[\u0621-\u063a\u0641-\u064a]{2,}')
    word=re.search(r'[\u0621-\u063a\u0641-\u064a]{2,}',source)
    add('space-added',source,source[:word.start()+1]+' '+source[word.start()+1:] if word else source)
    source=next((p for p in available if any(m.group()!=m.group()[::-1] for m in re.finditer(r'\d{2,}',p))),'')
    digits=next((m for m in re.finditer(r'\d{2,}',source) if m.group()!=m.group()[::-1]),None)
    add('reversed-digit-run',source,source[:digits.start()]+digits.group()[::-1]+source[digits.end():] if digits and digits.group()!=digits.group()[::-1] else source)
    source=select(r'\([^)]*\)|\[[^]^][^]]*\]')
    bracket=re.search(r'\([^)]*\)|\[[^]^][^]]*\]',source)
    add('swapped-bracket-pair',source,source[:bracket.start()]+bracket.group()[-1]+bracket.group()[1:-1]+bracket.group()[0]+source[bracket.end():] if bracket else source)
    ligature=next((p for p in paragraphs if 'لا' in p and p in text),'')
    add('reversed-ligature-text',ligature,ligature.replace('لا','ال',1))
    source=available[0] if available else ''
    add('dropped-line',source,'')
    second=next((p for p in available[1:] if p!=source),'')
    if source and second and source!=second:
        swapped=text.replace(source,'MUTATION-SWAP-TEMP',1).replace(second,source,1).replace('MUTATION-SWAP-TEMP',second,1)
        candidates.append(dict(name='moved-paragraph',applicable=True,text=swapped))
    else: candidates.append(dict(name='moved-paragraph',applicable=False,text=None))
    source=next((p for p in available if p.find(' ',max(1,len(p)//3))>0),'')
    split=source.find(' ',max(1,len(source)//3))
    add('paragraph-split',source,source[:split]+'\n\n'+source[split+1:] if split>0 else source)
    heading=re.search(r'^#{2,6} .+ — [a-z][a-z0-9-]*$',text,re.M)
    add('duplicated-heading',heading.group() if heading else '',heading.group()+'\n\n'+heading.group() if heading else '')
    link=re.search(r'\]\(#[^)]+\)',text)
    add('broken-link',link.group() if link else '','](#missing-mutation-target)')
    definition=re.search(r'^\[\^[^]]+\]: .+(?:\n|$)',text,re.M)
    add('removed-footnote-definition',definition.group() if definition else '','')
    header=next((r['text'] for r in evidence.get('removed',[]) if 'furniture' in r.get('rule','')),'')
    source=available[0] if available else ''
    add('header-left-in-text',source,source+'\n\n'+header if header else source)
    return candidates


def _read_sources(root,config,reader,tools=None):
    pages=[]; issues=[]; audits=[]; glyph_audit=[]; repairs=[]
    comparisons=[]
    seen=set()
    decisions=dict(config.get('calibration',{}).get('glyph_decisions',{}))
    decisions['settings']={k:v for k,v in config.get('calibration',{}).items() if k in ('brackets','gap_em','extra_letters','mark_order','pages')}
    for d in config.get('decisions',{}).values():
        if isinstance(d,dict) and d.get('kind')=='glyph': decisions[d['font']+':'+str(d['gid'])]=d['resolution']
    for source in config['source_files']:
        name=source['original_name']
        if Path(name).name!=name or '/' in name or '\\' in name: raise ValueError('Source must be a basename')
        path=root/'input'/config['doc_id']/name
        if _digest(path)!=source['sha256']: raise ValueError('Source SHA-256 mismatch: '+name)
        local=config.get('calibration',{}).get('sources',{}).get(name,{})
        source_decisions={**decisions,**local.get('glyph_decisions',{})}
        source_decisions['settings']={**decisions['settings'],**{k:v for k,v in local.items() if k in ('brackets','gap_em','extra_letters','mark_order','pages')}}
        fresh=reader(path,source_decisions)
        if tools is not None:
            try:
                from .layout import enrich
                from .structure import assemble
            except ImportError:
                from layout import enrich
                from structure import assemble
            preliminary=assemble(config,fresh['pages'],config.get('decisions',{}))
            fresh['cover_pages']=sorted({b['page'] for b in preliminary['cover']})
            calibration=config.get('calibration',{})
            corrections=calibration.get('sources',{}).get(name,{}).get('ocr_corrections',calibration.get('ocr_corrections',[]))
            corrections=[c for c in corrections if c.get('source_file',name)==name]
            fresh=enrich(path,fresh,tools,root/'work/renders'/config['doc_id']/source['sha256'][:12],ocr_corrections=corrections,review_root=root)
            if tools.get('models') and tools.get('tools',{}).get('tesseract') and any(p.get('class') in ('text','visual','mixed') for p in fresh['pages']):
                try:
                    from .spotcheck import spotcheck
                except ImportError:
                    from spotcheck import spotcheck
                spot=spotcheck(path,fresh,tools,root/'work/renders'/config['doc_id']/'spot-verify'/source['sha256'][:12],root/'work/cache/ocr-verify')
                fresh['issues'].extend(spot['issues'])
        if source.get('role','part')=='compare':
            first,last=source.get('pages',[1,len(fresh['pages'])])
            if not 1<=first<=last<=len(fresh['pages']): raise ValueError('Invalid compare page range')
            try: from .provenance import scoped
            except ImportError: from provenance import scoped
            fresh=scoped(fresh,first,last,1-first,name)
            selected={**fresh,'pages':fresh['pages'][first-1:last]}
            for n,page in enumerate(selected['pages'],1): page['source_page']=page['number'];page['number']=n
            comparisons.append({'source_file':name,'data':selected})
            issues.extend({**issue,'source_file':name,'compare_source':True} for issue in fresh.get('issues',[]))
            continue
        first,last=source.get('pages',[1,len(fresh['pages'])])
        if not 1<=first<=last<=len(fresh['pages']): raise ValueError('Invalid inclusive source page range')
        try: from .provenance import scoped
        except ImportError: from provenance import scoped
        fresh=scoped(fresh,first,last,len(pages)+1-first,name)
        for original in fresh['pages'][first-1:last]:
            identity=(source['sha256'],original['number'])
            if identity in seen: raise ValueError('Overlapping source page ranges')
            seen.add(identity)
            page=dict(original); page['source_page']=original['number'];page['source_file']=name;page['number']=len(pages)+1
            pages.append(page)
        issues.extend(fresh.get('issues',[])); audits.append(fresh.get('audit',{}))
        glyph_audit.extend(fresh.get('glyph_audit',[]))
        repairs.extend(fresh.get('repairs',[]))
    aggregate={}
    for audit in audits:
        for key,value in audit.items():
            if isinstance(value,(int,float)): aggregate[key]=aggregate.get(key,0)+value
            elif isinstance(value,list): aggregate.setdefault(key,[]).extend(value)
    return dict(pages=pages,issues=issues,audits=audits,audit=aggregate,glyph_audit=glyph_audit,repairs=repairs,comparisons=comparisons)


def verify(root: Path, config: dict, preflight: dict, staged: Path | None=None) -> dict:
    """Fresh independent source reading plus all twelve acceptance gates."""
    root=Path(root)
    staged=Path(staged) if staged is not None else root/'work/staging'/f"{config['doc_id']}.md"
    failures=defaultdict(list)
    def fail(n,message): failures[n].append(message)
    try:
        from . import secondreader,primaryreader
        from .structure import assemble
        from .reviews import load_records,active_actions,unresolved,item_id,inventory,source_notes,permitted_open
    except ImportError:
        import secondreader,primaryreader
        from structure import assemble
        from reviews import load_records,active_actions,unresolved,item_id,inventory,source_notes,permitted_open
    independent={}; primary={}; evidence={}; text=''; validation={};order_result={};outline_result={};review_items=[]
    try:
        for source in config.get('source_files',[]):
            if _digest(root/'input'/config['doc_id']/source['original_name'])!=source['sha256']:
                fail(1,'Source hash mismatch: '+source['original_name'])
        if not config.get('source_files'): fail(1,'No configured sources')
        if not preflight.get('python'): fail(1,'Python version is not recorded')
        for package in ('pdfplumber','pdfminer.six','PyMuPDF','python-bidi','fonttools','PyYAML','markdown-it-py','mdit-py-plugins'):
            if not preflight.get('packages',{}).get(package): fail(1,'Missing recorded package version: '+package)
        for name in ('pdftotext','pdftoppm','pdfinfo','pdffonts','tesseract'):
            tool=preflight.get('tools',{}).get(name,{})
            if not Path(tool.get('path','')).is_file() or not tool.get('version'): fail(1,'Missing recorded native tool: '+name)
            if name!='tesseract' and 'poppler' not in tool.get('version','').lower(): fail(1,'Unconfirmed Poppler: '+name)
        for model in ('ara','script/Arabic'):
            if not Path(preflight.get('models',{}).get(model,{}).get('path','')).is_file(): fail(1,'Missing installed model: '+model)
        if preflight.get('errors'): fail(1,'Preflight errors: '+str(preflight['errors']))
        independent=_read_sources(root,config,secondreader.read_pdf,preflight)
        evidence=assemble(config,independent['pages'],active_actions(root,config))
        try: from .comparison import apply_comparisons
        except ImportError: from comparison import apply_comparisons
        apply_comparisons(config,evidence,independent.get('comparisons',[]))
        source_hashes=[s['sha256'] for s in config['source_files']]
        evidence.setdefault('notes',[]).extend(source_notes(root,config))
        text=staged.read_text(encoding='utf-8')
        validation=validate_text(text,config,evidence)
        if validation.get('metadata',{}).get('schema')!='arabic-pdf-single-md/v17': fail(9,'Missing or incorrect v17 metadata schema')
        if validation.get('metadata',{}).get('pages')!=len(independent['pages']): fail(9,'Metadata document page count differs from fresh source')
        for number,items in validation['checks'].items(): failures[number].extend(items)
        failures[3].extend(source_conservation(validation,evidence,independent['pages']))
        primary=_read_sources(root,config,primaryreader.read_pdf,preflight)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as exc:
        for n in (1,2,3,4,5,6,7,8,9): fail(n,'Fresh verification could not complete: '+str(exc))
    if independent:
        expected_locations={(p['number'],i) for p in independent['pages'] for i in range(len(p['lines']))}
        located=Counter((r['page'],r['line']) for r in evidence.get('classification',[]))
        for r in evidence.get('title_lines',[]):
            if not evidence.get('classification'): located[(r['page'],r['line'])]+=1
        for r in evidence.get('removed',[]): located[(r['page'],r['line'])]+=1
        for b in evidence.get('cover',[]):
            for i in b.get('lines',[]): located[(b['page'],i)]+=1
        # Title source lines must be separately classified; inferred title pages are insufficient.
        for u in evidence.get('units',[]):
            for i in u.get('heading_lines',[]): located[(u['page'],i)]+=1
            for b in u.get('blocks',[]):
                refs=b.get('line_refs') or [dict(page=b['page'],line=i) for i in b.get('lines',[])]
                for ref in refs: located[(ref['page'],ref['line'])]+=1
        if evidence.get('classification'):
            located=Counter((r['page'],r['line']) for r in evidence['classification'])
        uncovered=expected_locations-set(located)
        duplicated=[p for p,n in located.items() if n!=1]
        if uncovered or duplicated: fail(2,f'Line classification incomplete: unclassified={len(uncovered)}, multiple={len(duplicated)} (title/inline shared-line provenance requires explicit classes)')
        if any(not r.get('rule') for r in evidence.get('removed',[])): fail(2,'Removed line lacks a rule')
        a=[(p['number'],l['text']) for p in primary.get('pages',[]) for l in p['lines']]
        b=[(p['number'],l['text']) for p in independent['pages'] for l in p['lines']]
        if a!=b: fail(4,f'Fresh primary/second line readings disagree; primary={len(a)}, second={len(b)}')
        compare_readings=lambda data:[(s['source_file'],p['number'],l['text']) for s in data.get('comparisons',[]) for p in s['data']['pages'] for l in p['lines']]
        if compare_readings(primary)!=compare_readings(independent): fail(4,'Fresh readers disagree on a comparison source')
        records=load_records(root,config)
        hashes=[s['sha256'] for s in config['source_files']]
        unreviewed=unresolved(independent.get('issues',[])+primary.get('issues',[]),records,config['doc_id'],hashes)
        if unreviewed: fail(4,f'Reader issues require source-bound visual resolutions: {len(unreviewed)}')
        if any(not p['lines'] and p.get('class')!='blank' for p in independent['pages']): fail(3,'Nonblank image/empty pages lack independently verified OCR evidence')
        try:
            try:
                from .ordercheck import check_document
            except ImportError:
                from ordercheck import check_document
            order_result=check_document(independent['pages'],evidence)
            if order_result['mismatches']: fail(6,f"Paragraph-context bidi mismatches={len(order_result['mismatches'])}")
            if order_result['negative_controls']!=order_result['negative_controls_caught']:
                fail(6,'Paragraph-context negative controls survived')
        except (ValueError,AssertionError,KeyError) as exc:
            fail(6,'Paragraph-context order check failed: '+str(exc))
        import pymupdf
        outlines=[]
        for source in config['source_files']:
            with pymupdf.open(root/'input'/config['doc_id']/source['original_name']) as document:
                outlines.extend(document.get_toc())
        if len(outlines)>=len(evidence.get('units',[]))*.5 and outlines:
            titles=[row[1] for row in outlines]
            source_titles=[u['title'] for u in evidence['units']]
            if titles!=source_titles: fail(7,'Outline text/order differs from source hierarchy; recorded decision required')
        tagged=[];roles=Counter()
        for page in primary.get('pages',[]):
            for index,line in enumerate(page['lines']):
                glyphs=[g for g in line.get('glyphs',[]) if any(ud.category(c)[0]=='L' for c in g['text'])]
                roles.update(str(g['tag']) for g in glyphs if g.get('tag'))
                if glyphs and sum(bool(re.fullmatch(r'H[1-6]',str(g.get('tag','')))) for g in glyphs)>len(glyphs)/2:
                    tagged.append((page['number'],index))
        heading_refs={(u['page'],i) for u in evidence.get('units',[]) for i in u.get('heading_lines',[])}
        usable=bool(heading_refs) and len(tagged)>=len(heading_refs)*.5
        if usable and set(tagged)!=heading_refs: fail(7,'Usable PDF heading tags disagree with the source hierarchy locations')
        outline_result={'outline_entries':len(outlines),'source_headings':len(evidence.get('units',[])),
                        'outcome':'compared' if outlines else 'skipped: fresh PDF has no outline',
                        'tagged_heading_lines':len(tagged),'observed_tag_glyph_counts':dict(roles),
                        'tag_outcome':'compared' if usable else 'skipped: observed heading-tag coverage is below half of source heading lines'}
        structure_open=unresolved(evidence.get('issues',[]),records,config['doc_id'],hashes)
        if structure_open: fail(7,f"Fresh structure has {len(structure_open)} unmarked unresolved items")
        try:
            try:
                from .normalizations import normalization_rows,reading_notes
            except ImportError:
                from normalizations import normalization_rows,reading_notes
            primary_assembly=assemble(config,primary['pages'],active_actions(root,config))
            apply_comparisons(config,primary_assembly,primary.get('comparisons',[]))
            primary_assembly['source_notes']=[n for n in primary_assembly.get('notes',[]) if n['kind']!='repeated-display']+source_notes(root,config)
            rows=normalization_rows(primary,primary_assembly,config)
            if validation.get('metadata',{}).get('normalizations')!=[r['label'] for r in rows]:
                fail(9,'Applied numbered normalization rows differ from fresh source evidence')
            primary_assembly['generated_headings']=[u['title'] for u in primary_assembly['units'] if u['id']=='text']
            expected_notes=reading_notes(config,primary_assembly,rows)
            if validation.get('index_notes')!=expected_notes:
                fail(9,'Fixed reading notes differ from applied normalizations or source structure')
        except (ValueError,KeyError,TypeError) as exc:
            fail(9,'Normalization audit could not complete: '+str(exc))
    review=root/'work/review'/f"{config['doc_id']}.yaml"
    open_count=0
    try:
        review_data=_yaml(review.read_text(encoding='utf-8'))
        items=review_data.get('items',[]) if isinstance(review_data,dict) else review_data
        if not isinstance(items,list) or not items: raise ValueError('No recorded visual outcomes')
        review_items=items
        identifiers=[i.get('item_id') for i in items]
        if None in identifiers or len(identifiers)!=len(set(identifiers)): fail(10,'Missing or duplicate visual item_id')
        hashes=[s['sha256'] for s in config['source_files']]
        kinds=Counter()
        for item in items:
            kinds[item.get('kind',item.get('issue_type',''))]+=1
            if item.get('status')!='resolved':
                open_count+=1
                if not permitted_open(item): fail(10,'Unmarked unresolved visual item: '+str(item.get('item_id')))
            if item.get('source_sha256')!=hashes: fail(10,'Visual decision is not bound to ordered source hashes')
            crop=root/item.get('crop','')
            if not crop.is_file() or not item.get('observed_text') or not item.get('outcome',item.get('decision_applied')):
                fail(10,'Visual item lacks inspected crop, observed text, or recorded outcome')
        blocks=sum(len(u.get('blocks',[])) for u in evidence.get('units',[]))+len(evidence.get('cover',[]))
        if kinds['seeded-sample']<min(20,blocks): fail(10,'Insufficient reproducibly seeded agreed-block visual sample')
        if primary and independent and evidence:
            required=inventory(primary,independent,evidence)
            missing=unresolved(required,items,config['doc_id'],hashes)
            open_count+=len(missing)
            if missing: fail(10,f'Fresh required visual inventory lacks matching outcomes: {len(missing)}')
            from random import Random
            candidates=list(evidence.get('cover',[]))
            for u in evidence['units']:
                if u.get('heading_lines'): candidates.append({'text':u['title'],'page':u['page'],'lines':u.get('heading_lines',[])})
                candidates.extend(b for b in u['blocks'] if b.get('kind')!='vault-note')
            selected=Random(int(hashes[0][:16],16)).sample(candidates,min(20,len(candidates)))
            expected_refs=[]
            for b in selected:
                refs=b.get('line_refs') or [{'page':b['page'],'line':n} for n in b.get('lines',[])]
                expected_refs.append(refs)
            actual_refs=[r.get('source_lines') for r in items if r.get('kind')=='seeded-sample']
            if any(refs not in actual_refs for refs in expected_refs):
                fail(10,'Seeded complete-block sample differs from independently recomputed selection')
    except (OSError,ValueError,TypeError,yaml.YAMLError) as exc:
        fail(10,'Source-bound visual review unavailable: '+str(exc))
    try:
        determinism=json.loads((root/'work/session'/f"{config['doc_id']}-determinism.json").read_text(encoding='utf-8'))
        code_hash=hashlib.sha256(b''.join(p.read_bytes() for p in sorted(Path(__file__).parent.glob('*.py')))).hexdigest()
        config_hash=hashlib.sha256(json.dumps(config,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        if not (determinism['first_sha256']==determinism['second_sha256']==_digest(staged)
                and determinism['second_cache_empty_at_start'] and determinism['reader_code_sha256']==code_hash
                and determinism.get('code_before')==determinism.get('code_between')==determinism.get('code_after')==code_hash
                and determinism['config_sha256']==config_hash and determinism['packages']==preflight['packages']
                and determinism['source_sha256']==[s['sha256'] for s in config['source_files']]):
            fail(11,'Fresh-build determinism evidence is stale or differs from the staged file')
    except (OSError,ValueError,KeyError) as exc:
        fail(11,'Two executed fresh builds unavailable: '+str(exc))
    mutation_report=[]
    if text and evidence:
        baseline=validate_text(text,config,evidence)
        if not baseline['passed']: fail(12,'Baseline content validation fails; mutation rejection is not valid evidence')
        for case in mutation_cases(text,evidence):
            if case['applicable']:
                rejected=not validate_text(case['text'],config,evidence)['passed']
                mutation_report.append(dict(name=case['name'],status='rejected' if rejected else 'survived'))
                if not rejected: fail(12,'Mutation survived: '+case['name'])
            else: mutation_report.append(dict(name=case['name'],status='N/A'))
    else: fail(12,'No independently validated baseline for mutation tests')
    checks=[dict(number=n,name=NAMES[n],passed=not failures[n],details=failures[n] or ['Checked with fresh source evidence']) for n in range(1,13)]
    passed=all(c['passed'] for c in checks)
    counts=evidence.get('counts',{})
    lines=[f"DOC {config['doc_id']} pages={len(independent.get('pages',[]))} divisions={counts.get('divisions',0)} articles={counts.get('articles',0)} footnotes={counts.get('footnotes',0)}"]
    lines.extend(f"A{c['number']} {c['name']}: deficiencies={len(failures[c['number']])} {'PASS' if c['passed'] else 'FAIL'}" for c in checks)
    rejected=sum(m['status']=='rejected' for m in mutation_report)
    not_applicable=[m['name'] for m in mutation_report if m['status']=='N/A']
    lines[-1]=f"A12 Mutation: rejected={rejected} N/A={len(not_applicable)} deficiencies={len(failures[12])} {'PASS' if not failures[12] else 'FAIL'}"+(' inapplicable='+','.join(not_applicable) if not_applicable else '')
    lines.append(f"RESULT {config['doc_id']} {'PASS' if passed else 'FAIL'} open={open_count}")
    return dict(passed=passed,checks=checks,open=open_count,lines=lines,mutations=mutation_report,
                counts=counts,page_classes=dict(Counter(p.get('class','text') for p in independent.get('pages',[]))),
                glyph_audit_count=len(primary.get('glyph_audit',[])),repair_count=len(primary.get('repairs',[])),
                reader_issue_counts={'primary':len(primary.get('issues',[])),'second':len(independent.get('issues',[]))},
                order=order_result,source_structure=outline_result,
                visual_review_counts=dict(Counter(i.get('kind','other') for i in review_items)),
                staged_sha256=_digest(staged) if staged.exists() else None)
