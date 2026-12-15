"""Conservative geometry-assisted structure scan, with unresolved evidence retained."""

from collections import Counter, defaultdict
from copy import deepcopy
import re
from statistics import median
import unicodedata as ud


LEVELS = [('الجزء','vol'),('الكتاب','book'),('القسم','div'),('الباب','part'),
          ('الفصل','ch'),('المبحث','topic'),('المطلب','subtopic'),('الفرع','sec')]
TITLED = {'تقديم','مقدمه','المقدمه','تمهيد','الملخص','ملخص البحث','المستخلص','الاهداء',
          'شكر وتقدير','الخاتمه','خاتمه','الخاتمه والتوصيات','النتائج','التوصيات',
          'النتائج والتوصيات','المراجع','قائمه المراجع','المصادر','المصادر والمراجع',
          'قائمه المصادر والمراجع','احكام عامه','احكام ختاميه','احكام انتقاليه'}
SECTION = r'^(?:ال)?(?:مرسوم ملكي|امر ملكي|قرار مجلس الوزراء|قرار رقم|قرار وزاري|قرار وزير|قرار معالي|تعميم|تفاصيل النظام)'
ANNEX = r'^(?:ال)?(?:ملحق|ملاحق|جدول رقم|نموذج رقم)'
ORDINAL = r'^(?:اولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا|(?:ال)?حادي عشر|(?:ال)?ثاني عشر)\s*:'
MARK = re.compile(r'\(\s*([0-9٠-٩۰-۹]+|[*†‡※]+)\s*\)|([*†‡※]+)')


def mark_label(match):
    value=next(v for v in match.groups() if v is not None)
    return str(int(value)) if value.isdecimal() else value


# Words a bracketed number follows when it is not a footnote mark: «المادة (12)», «رقم (5)», «ص (3)».
NOT_A_MARK_BEFORE = re.compile(r'(?:ماد[ةه]|المواد|مواد|رقم|م/|فقر[ةه]|البند|بند|مرسوم|ص|صفح[ةه]|الجزء|ج|سور[ةه]|آي[ةه]|اي[ةه])\s*$')


def link_plain_marks(footnotes,units,row_lookup,referenced):
    """Link the notes no raised mark was found for: a footnote numbered N on page P whose only
    candidate on P is a full-size «(N)» glued to the word, quote or bracket before it («…المعلوماتية(1)،»,
    «»(1)», a heading ending «…(1)») and not an article, decree or page number. The mark becomes the
    note's reference in the paragraph or heading and in its source line, so the Markdown links it."""
    for f in footnotes:
        if f.get('mark_location') or not str(f.get('label','')).isdecimal():
            continue
        pattern=re.compile(r'(?<=[^\s\d(\[])\(\s*(?:'+f['label']+'|'+f['label'].translate(str.maketrans('0123456789','٠١٢٣٤٥٦٧٨٩'))+r')\s*\)')
        found=[]
        for unit in units:
            if unit.get('page')==f['page']:
                for m in pattern.finditer(unit.get('title','')):
                    if not NOT_A_MARK_BEFORE.search(unit['title'][:m.start()]):
                        found.append(('title',unit,m))
            for b in unit.get('blocks',[]):
                if b.get('kind')!='paragraph':
                    continue
                pages={b['page']}|{ref['page'] for ref in b.get('line_refs',[])}
                if f['page'] not in pages:
                    continue
                for m in pattern.finditer(b['text']):
                    if not NOT_A_MARK_BEFORE.search(b['text'][:m.start()]):
                        found.append(('block',b,m))
        if len(found)!=1:
            continue
        kind,owner,m=found[0]
        token='[^'+f['label_id']+']'
        mark=m.group(0)
        if kind=='title':
            owner['title']=owner['title'][:m.start()]+token+owner['title'][m.end():]
        else:
            owner['text']=owner['text'][:m.start()]+token+owner['text'][m.end():]
            refs=owner.get('line_refs') or [dict(page=owner['page'],line=i) for i in owner.get('lines',[])]
            rows=[row_lookup.get((ref['page'],ref['line'])) for ref in refs]
            holders=[row for row in rows if row is not None and pattern.search(row['text'])]
            if len(holders)==1:  # keep the source line equal to the paragraph text
                holders[0]['text']=pattern.sub(token,holders[0]['text'],count=1)
        f['reference_mark']=mark
        f['reference_order']=sum(referenced.values())
        f['mark_location']=(f['page'],f['lines'][0])
        f['plain_mark']=True
        referenced[(f['page'],f['label'])]+=1


def key(text):
    text=''.join(c for c in ud.normalize('NFC',text) if not ud.category(c).startswith('M') and c!='ـ')
    text=text.translate(str.maketrans('أإآٱىة','اااايه'))
    return re.sub(r'\s+',' ',text).strip()


def parse_number(text):
    """Parse the complete Arabic ordinal expression; unknown words never become 0."""
    value=key(text).strip(' ():،.-–')
    if value.isdecimal():
        return int(value)
    if value in ('تمهيدي','التمهيدي'):
        return 0
    if 'بعد' in value:
        first,last=value.split('بعد',1)
        a,b=parse_number(first),parse_number(last)
        return a+b if a is not None and b is not None else None
    units={}
    for n,forms in enumerate([('اول','اولي','حادي','حاديه','واحد','واحده'),('ثاني','ثانيه','اثنان','اثنين'),
                             ('ثالث','ثالثه','ثلاث'),('رابع','رابعه','اربع'),('خامس','خامسه','خمس'),
                             ('سادس','سادسه','ست'),('سابع','سابعه','سبع'),('ثامن','ثامنه','ثمان'),
                             ('تاسع','تاسعه','تسع'),('عاشر','عاشره','عشر','عشره')],1):
        for form in forms:
            units[form]=n
    tens={'عشرون':20,'عشرين':20,'ثلاثون':30,'ثلاثين':30,'اربعون':40,'اربعين':40,
          'خمسون':50,'خمسين':50,'ستون':60,'ستين':60,'سبعون':70,'سبعين':70,
          'ثمانون':80,'ثمانين':80,'تسعون':90,'تسعين':90}
    hundreds={'مائه':100,'مئه':100,'مائتين':200,'مائتان':200,'مئتين':200,'مئتان':200}
    for n,prefix in [(3,'ثلاث'),(4,'اربع'),(5,'خمس'),(6,'ست'),(7,'سبع'),(8,'ثمان'),(9,'تسع')]:
        hundreds[prefix+'مائه']=n*100
        hundreds[prefix+'مئه']=n*100
    tokens=[]
    for token in value.split():
        if token=='و':
            continue
        if token.startswith('و') and token[1:].startswith('ال'):
            token=token[1:]
        if token.startswith('ال'):
            token=token[2:]
        tokens.append(token)
    if not tokens:
        return None
    numbers=[]
    for token in tokens:
        if token in units: numbers.append(units[token])
        elif token in tens: numbers.append(tens[token])
        elif token in hundreds: numbers.append(hundreds[token])
        else: return None
    if len(numbers)>1 and all(n<10 for n in numbers):
        return None
    return sum(numbers)


def _label(text):
    clean=key(text).lstrip('(')
    for rank,(word,code) in enumerate(LEVELS):
        match=re.match(r'^(?:'+word+'|'+word.removeprefix('ال')+r')\s+(.+)',clean)
        if match:
            rest=match.group(1).split(':',1)[0]
            # A same-line title may follow the ordinal without a separator.
            tokens=rest.strip('() ').split()
            for stop in range(len(tokens),0,-1):
                number=parse_number(' '.join(tokens[:stop]))
                if number is not None:
                    return code,number,rank
            return code,None,rank
    return None


def _article(text):
    clean=key(text)
    match=re.match(r'^ا?(?:ال)?ماد[هه]\s*(.*)',clean)
    if not match:
        return None
    tail=match.group(1)
    bis=re.search(r'مكررا?(?!ه)(?:\s*\(\s*(\d+)\s*\))?',tail)
    before=tail[:bis.start()] if bis else tail
    before=re.split(r'[:–]',before,1)[0].strip('() ')
    tokens=before.split()
    number=None
    for stop in range(len(tokens),0,-1):
        number=parse_number(' '.join(tokens[:stop]))
        if number is not None: break
    suffix=''
    if bis: suffix='-bis'+(bis.group(1) or '')
    return number,suffix


def _color(line):
    color=line.get('color')
    if color is None and line.get('glyphs'):
        color=line['glyphs'][0].get('color')
    return str(color)


def _hemistichs(line):
    glyphs=sorted((g for g in line.get('glyphs',[]) if g['text'].strip()),key=lambda g:g['x0'])
    gaps=[(b['x0']-a['x1'],(a['x1']+b['x0'])/2) for a,b in zip(glyphs,glyphs[1:])
          if b['x0']-a['x1']>=2.5*line['size']]
    if len(gaps)!=1: return None
    try:
        from .layout import region_text
    except ImportError:
        from layout import region_text
    boundary=gaps[0][1]
    all_glyphs=line['glyphs']
    right=region_text([g for g in all_glyphs if (g['x0']+g['x1'])/2>boundary],line)
    left=region_text([g for g in all_glyphs if (g['x0']+g['x1'])/2<=boundary],line)
    # Cell geometry retains the original decorative elongation. Apply the
    # permitted word-internal normalization here just as for complete lines.
    return [ud.normalize('NFC',re.sub(' +',' ',re.sub(r'(?<=[ء-غف-ي])ـ+(?=[ء-غف-ي])','',t)).strip()) for t in (right,left)] if right and left else None


def assemble(config: dict, pages: list[dict], decisions: dict | None=None) -> dict:
    """Scan all source lines before grouping; never silently resolve ambiguous evidence."""
    pages=deepcopy(pages)
    decisions=decisions or {}
    result=dict(units=[],cover=[],title_pages=[],title_lines=[],removed=[],issues=[],notes=[],counts={})
    result['page_count']=len(pages)
    result['ocr_pages']=[p['number'] for p in pages if p.get('lines') and all(l.get('source')=='ocr' or l.get('hidden') for l in p['lines'])]
    result['all_pages_ocr']=bool(pages) and len(result['ocr_pages'])==len(pages)
    units,issues=result['units'],result['issues']
    rows=[]
    def row_decision(row):
        direct=decisions.get(f"{row['page']}:{row['index']}")
        options=[direct] if isinstance(direct,dict) else []
        options.extend(d for d in decisions.values() if isinstance(d,dict) and
                       (d.get('location')==f"page[{row['page']}]:L{row['index']}" or
                        (d.get('page'),d.get('line'))==(row['page'],row['index'])))
        expected_hashes=[s['sha256'] for s in config.get('source_files',[])]
        for d in options:
            if d.get('observed_text',d.get('observed',row['text']))!=row.get('source_text',row['text']): continue
            if expected_hashes and d.get('source_sha256',d.get('source_hashes'))!=expected_hashes: continue
            return d
        return {}
    def issue(kind,row,**extra):
        decision=row_decision(row)
        action=decision.get('action',decision.get('resolution'))
        if action in ('join','break','confirm','keep','accept') and decision.get('kind',kind)==kind:
            result.setdefault('resolved',[]).append(dict(kind=kind,page=row['page'],line=row['index'],action=action,text=row['text'],**extra))
            return
        issues.append(dict(kind=kind,page=row['page'],line=row['index'],text=row['text'],status='open',**extra))
    def remove(row,rule,**provenance):
        row['removed']=True
        result['removed'].append(dict(page=row['page'],line=row['index'],text=row['text'],rule=rule,**provenance))
    for page in pages:
        for index,line in enumerate(page['lines']):
            line.update(page=page['number'],index=index,width=page['width'],height=page['height'])
            line['source_text']=line['text']
            line.setdefault('size',12)
            line.setdefault('bold',False)
            rows.append(line)
            if line.get('hidden'): remove(line,'hidden-text')
        for table in page.get('tables',[]):
            issue('table-review',dict(page=page['number'],index=-1,text=''),table=table)
            indices=table.get('source_lines',[])
            if not indices:
                issue('table-source-lines-missing',dict(page=page['number'],index=-1,text=''))
                continue
            for r in rows:
                if r['page']==page['number'] and r['index'] in indices:
                    if r.get('table'): issue('overlapping-tables',r)
                    r['table']=table
    original_rows=list(rows)
    # Use complete line assignments; split-line column evidence needs a visual decision.
    for page in pages:
        columns=page.get('columns',[])
        if not columns: continue
        on_page=[r for r in rows if r['page']==page['number']]
        assignments=[i for col in columns for i in col.get('line_indices',[])]
        if len(assignments)!=len(set(assignments)):
            issue('column-segment-boundary',on_page[0] if on_page else dict(page=page['number'],index=-1,text=''),
                  observed='A source line spans columns; retain glyph text pending segment reconciliation')
            continue
        ordered=[]
        starts=[s['bbox'][1] for col in columns for s in col.get('source_order',[])]
        top=min(starts) if starts else 0
        unassigned=[r for r in on_page if r['index'] not in assignments]
        ordered.extend(r for r in unassigned if r['top']<top)
        for col in columns:
            indices=list(dict.fromkeys(s['line'] for s in col.get('source_order',[]))) or col.get('line_indices',[])
            ordered.extend(next(r for r in on_page if r['index']==i) for i in indices)
        ordered.extend(r for r in unassigned if r['top']>=top)
        rows=[r for r in rows if r['page']<page['number']]+ordered+[r for r in rows if r['page']>page['number']]
        result.setdefault('column_order',[]).append(dict(page=page['number'],lines=[r['index'] for r in ordered]))
    sizes=Counter()
    for r in rows:
        if not r.get('removed') and .12*r['height']<r['top']<.8*r['height']:
            sizes[round(r['size'],1)]+=sum(c.isalpha() for c in r['text'])
    body_size=sizes.most_common(1)[0][0] if sizes else 12
    body_rows=[r for r in rows if not r.get('removed') and abs(r['size']-body_size)<.8 and .12*r['height']<r['top']<.88*r['height']]
    left=median(r['x0'] for r in body_rows) if body_rows else 0
    right=median(r['x1'] for r in body_rows) if body_rows else 600
    column_width=max(right-left,1)
    def centered(r):
        return abs((r['x0']+r['x1'])/2-r['width']/2)<r['width']*.07 and r['x1']-r['x0']<column_width*.85
    def style(r):
        return (r.get('font',''),round(r['size'],1),r['bold'],_color(r))
    page_number_candidates=[r for r in rows if not r.get('removed') and not r.get('table') and
        (r['top']<r['height']*.12 or r['top']>r['height']*.88) and re.fullmatch(r'-?\s*\d{1,4}\s*-?',r['text'])]
    offsets=defaultdict(set)
    for r in page_number_candidates: offsets[int(r['text'].strip('- '))-r['page']].add(r['page'])
    confirmed_numbers={(r['page'],r['index']) for r in page_number_candidates if int(r['text'].strip('- '))==r['page'] or
        any(b==a+1 for a,b in zip(sorted(offsets[int(r['text'].strip('- '))-r['page']]),sorted(offsets[int(r['text'].strip('- '))-r['page']])[1:]))}
    printed_labels={}
    # Footnotes have priority over all band/furniture rules.
    footnotes=[]
    for page in pages:
        current=None
        for r in [x for x in rows if x['page']==page['number']]:
            if r.get('removed'): continue
            if (r['page'],r['index']) in confirmed_numbers:
                current=None;continue
            small=r['size']<=body_size*config.get('footnote_size_ratio',.78) and r['top']>r['height']*.55
            mark=MARK.match(r['text']) if small else None
            if mark:
                current=dict(text=r['text'][mark.end():].strip(),page=r['page'],lines=[r['index']],
                             kind='footnote',label=mark_label(mark),source_label=mark.group(0))
                footnotes.append(current)
                r['footnote']=current
            elif small and current:
                current['text']+=' '+r['text']
                if current['page']==r['page']:
                    current['lines'].append(r['index'])
                else:
                    current.setdefault('line_refs',[dict(page=current['page'],line=i) for i in current['lines']])
                    current['line_refs'].append(dict(page=r['page'],line=r['index']))
                    current['end_page']=r['page']
                r['footnote']=current
            elif small and not current and footnotes and footnotes[-1]['page']==r['page']-1:
                if row_decision(r).get('action')=='continue-footnote':
                    current=footnotes[-1]
                    current.setdefault('line_refs',[dict(page=current['page'],line=i) for i in current['lines']])
                    current['line_refs'].append(dict(page=r['page'],line=r['index']))
                    current['text']+=' '+r['text']
                    current['end_page']=r['page']
                    r['footnote']=current
                else: issue('footnote-continuation-candidate',r)
            elif not small:
                current=None
    labels=Counter(f['label'] for f in footnotes)
    same_page_labels=Counter()
    for f in footnotes:
        f['label_id']=(str(f['page'])+'-' if labels[f['label']]>1 else '')+f['label']
        same_page_labels[(f['page'],f['label'])]+=1
        occurrence=same_page_labels[(f['page'],f['label'])]
        if occurrence>1: f['label_id']+='-'+str(occurrence)
    clusters=[]
    for r in rows:
        if r.get('removed') or r.get('footnote') or r.get('table') or not (r['top']<r['height']*.12 or r['top']>r['height']*.88): continue
        letters=''.join(c for c in key(r['text']) if c.isalpha())
        if not letters: continue
        group=next((c for c in clusters if c['key']==letters and c['style']==style(r)
                    and abs(c['top']-r['top'])<=max(r['size'],8)),None)
        if group is None:
            group=dict(key=letters,style=style(r),top=r['top'],rows=[])
            clusters.append(group)
        group['rows'].append(r)
    repeated=[c for c in clusters if len({r['page'] for r in c['rows']})>=3
              or len({r['page'] for r in c['rows']})>=2 and len({r['page'] for r in c['rows']})>=len(pages)/2]
    for r in rows:
        if r.get('removed') or r.get('footnote') or r.get('table'): continue
        for cluster in repeated:
            if style(r)==cluster['style'] and abs(r['top']-cluster['top'])<=max(r['size'],8):
                remove(r,'repeated-furniture')
                if r not in cluster['rows']: issue('furniture-variant',r)
                break
        if r.get('removed'): continue
        if re.search(r'تاريخ التصدير\s*:|^مشاركة المادة$',r['text']) or any(re.search(p,r['text']) for p in config.get('furniture_patterns',[])):
            remove(r,'navigation')
        elif (r['top']<r['height']*.12 or r['top']>r['height']*.88) and re.fullmatch(r'-?\s*\d{1,4}\s*-?',r['text']):
            if (r['page'],r['index']) in confirmed_numbers:
                remove(r,'page-number');printed_labels[r['page']]=int(r['text'].strip('- '))
            else: issue('page-number-sequence',r)
    for page in pages:
        page_rows=[r for r in rows if r['page']==page['number'] and not r.get('removed') and not r.get('footnote')]
        contents=any(key(r['text']).rstrip(':') in {'فهرس','الفهرس','المحتويات','فهرس المحتويات','فهرس الموضوعات','قائمه المحتويات'} for r in page_rows)
        if contents and sum(bool(re.search(r'\.{2,}\s*\d+\s*$|\s\d+\s*$',r['text'])) for r in page_rows)>=2:
            for r in page_rows: remove(r,'source-contents')
        elif contents:
            for r in page_rows:
                if 'فهرس' in key(r['text']) or 'محتويات' in key(r['text']): issue('contents-classification',r)
    title_key=key(config.get('title_ar','')).replace(' ','')
    title_rows=[]
    for r in rows:
        value=key(r['text']).replace(' ','')
        # a real piece of the title (not a lone decorative letter such as «ا»), on one of the front pages:
        # a stray match deep in the book would pull every earlier page into the cover
        if (title_key and len(value)>=4 and value in title_key and r['size']>body_size*1.15
                and r['page']<=max(10,len(pages)//10)):
            title_rows.append(r)
    if title_rows:
        first_page=min(r['page'] for r in title_rows)
        for r in title_rows:
            if r['page']==first_page:
                r['title']=True
                result['title_lines'].append(dict(page=r['page'],line=r['index'],text=r['text']))
                if r['page'] not in result['title_pages']: result['title_pages'].append(r['page'])
            else: remove(r,'structural-title-repeat')
        for page_number in result['title_pages']:
            on_page=[r for r in rows if r['page']==page_number]
            if not any(_label(r['text']) or _article(r['text']) for r in on_page):
                for r in on_page:
                    if not r.get('title'): r['cover']=True
    # Calibrate each labeled level from its strongest observed typography.
    level_sizes=defaultdict(float)
    for r in rows:
        label=_label(r['text'])
        if label and not r.get('removed') and not r.get('footnote'):
            if config.get('heading_font_cue') and not (r['bold'] or r.get('font_cue')):
                continue  # a contents/plan line in body type must not set the heading size
            level_sizes[label[0]]=max(level_sizes[label[0]],r['size'])
    titled=TITLED|{key(t).rstrip(':') for t in config.get('titled_headings',[])}
    article_styles={style(r) for r in rows if _article(r['text'])}
    instrument=None
    main_designation_styles=set()
    main_expected=None
    for r in rows:
        if r.get('removed') or r.get('footnote') or r.get('table') or r.get('title') or r.get('cover'): continue
        clean=key(r['text'])
        switch=next((ins for ins in config.get('instruments',[]) if clean in {key(v) for v in ins.get('source_labels',[])}
                     or any(re.search(pattern,r['text']) for pattern in ins.get('heading_patterns',[]))),None)
        if switch:
            if not re.fullmatch(r'[a-z][a-z0-9]*',switch.get('code','')): raise ValueError('Invalid configured instrument code')
            instrument=switch
            r['instrument_switch']=switch['code']
            r['instrument']=switch['code']
            if any(re.search(pattern,r['text']) for pattern in switch.get('heading_patterns',[])):
                r['heading']=dict(kind='section',code=switch['code'],instrument_section=True)
            continue
        art=_article(r['text'])
        if art and instrument and style(r) in main_designation_styles and art[0]==main_expected:
            instrument=None
        if art and not instrument:
            main_designation_styles.add(style(r))
            if art[0] is not None: main_expected=art[0]+1
        r['instrument']=instrument['code'] if instrument else ''
        item=re.match(r'^(\d+)\s*/\s*(\d+)\s+',clean) if (instrument or config).get('item_numbering') else None
        ordinal_number=parse_number(clean)
        if art is None and ordinal_number is not None and style(r) in article_styles and not re.match(ORDINAL,clean) and not clean.endswith('ا'):
            art=(ordinal_number,'')
            issue('ordinal-only-designation',r)
        if item:
            art=(int(item.group(1)),'-'+str(int(item.group(2))))
        label=_label(r['text'])
        strong=r['bold'] and (r['size']>body_size*.99 or centered(r))
        if config.get('heading_font_cue') and r.get('font_cue'):
            strong=True  # set in a distinct heading typeface (pdfbook.typography_cues)
        if art and not strong and config.get('articles_require_strong'):
            # Research papers quote articles in running text; only typographically strong lines open an article.
            art=None
        if art and not strong and re.search(r'[()]\s*من\s+هذ[اه]\s+',clean):
            # A wrapped cross-reference in body style is not a new designation.
            art=None
        if art:
            r['heading']=dict(kind='article',number=art[0],suffix=art[1],instrument=r['instrument'],
                              repeated_display=bool(re.search(r'\(\s*مكرره\s*\)',clean)))
        elif label and strong and (r['size']>=level_sizes[label[0]]-.6 or (config.get('heading_font_cue') and r.get('font_cue'))):
            r['heading']=dict(kind='division',code=label[0],number=label[1],rank=label[2])
        elif label:
            r['plan']=True
        elif re.match(SECTION,clean) and strong:
            r['heading']=dict(kind='section',code='front')
        elif re.match(ANNEX,clean) and strong:
            r['heading']=dict(kind='section',code='annex')
        elif any(re.search(pattern,clean) for pattern in config.get('ordinal_headings',[])):
            r['heading']=dict(kind='division',code='h',ordinal=True)
        elif strong and (re.match(ORDINAL,clean) or re.match(r'^\d+\s*[-–.]',clean) and r['size']>body_size+.5):
            r['heading']=dict(kind='division',code='h',ordinal=True)
        elif strong and (clean.rstrip(':') in titled or
                         len(clean)<90 and clean.endswith(':') and not clean.startswith(('و','ف'))
                         or r['size']>body_size+1 and centered(r)):
            r['heading']=dict(kind='division',code='h',ordinal=False)
        decision=row_decision(r)
        if decision.get('role')=='body': r.pop('heading',None)
        if decision.get('role')=='heading': r['heading']=decision['heading']
    labeled_styles=[r for r in rows if r.get('heading',{}).get('kind')=='division' and r['heading'].get('code')!='h']
    for r in rows:
        h=r.get('heading',{})
        if h.get('code')=='h' and not h.get('ordinal') and key(r['text']).rstrip(':') in titled:
            matches=[s for s in labeled_styles if style(s)==style(r) and centered(s)==centered(r)]
            if matches: h['matched_rank']=min(s['heading']['rank'] for s in matches)
    # Join a multi-line title only at the same style, without swallowing a fresh level start.
    for pos,r in enumerate(rows):
        h=r.get('heading')
        if not h or h.get('code')=='h' or h['kind']=='article': continue
        cursor=pos+1
        while cursor<len(rows):
            other=rows[cursor]
            continuation=other.get('heading',{}).get('code')=='h' and not other['heading'].get('ordinal') and not other['text'].endswith(':')
            if (other['page']!=r['page'] or other.get('heading') and not continuation or other.get('removed') or
                other.get('footnote') or style(other)!=style(r) or not other['bold'] or
                abs(other['top']-rows[cursor-1]['bottom'])>r['size']*1.5): break
            r['text']+=' '+other['text']
            r.setdefault('logical_glyphs',list(r.get('glyphs',[]))).extend(other.get('logical_glyphs',other.get('glyphs',[])))
            r.setdefault('heading_lines',[r['index']]).append(other['index'])
            other['heading_continuation']=True
            cursor+=1
    # Exact duplicate source copies only: loose letter keys cannot authorize deletion.
    article_positions=[i for i,r in enumerate(rows) if r.get('heading',{}).get('kind')=='article']
    original_copies={}
    for at,start in enumerate(article_positions):
        heading=rows[start]
        stop=next((i for i in range(start+1,len(rows)) if rows[i].get('heading') and not rows[i].get('heading_continuation')),len(rows))
        body=[r for r in rows[start+1:stop] if not any(r.get(k) for k in ('removed','footnote','table','heading_continuation','instrument_switch'))]
        if len(body)>=2:
            cuts=[i for i in range(1,len(body)) if abs(body[i]['size']-body[0]['size'])>.5]
            for cut in cuts:
                first=' '.join(ud.normalize('NFC',r['text']) for r in body[:cut])
                second=' '.join(ud.normalize('NFC',r['text']) for r in body[cut:])
                if first==second:
                    kept=[dict(page=r['page'],line=r['index']) for r in body[:cut]]
                    for r in body[cut:]: remove(r,'doubled-body',kept_locations=kept)
                    body=body[:cut]
                    break
        descriptor=heading['heading']
        enclosing=next((r['text'] for r in reversed(rows[:start]) if r.get('heading',{}).get('kind')=='division'),'')
        identity=(descriptor.get('instrument',''),enclosing,descriptor['number'],descriptor['suffix'])
        signature=' '.join(ud.normalize('NFC',r['text']) for r in body)
        if any(r.get('table') for r in rows[start+1:stop]): signature=''
        prior=original_copies.get(identity)
        if prior and signature and signature==prior['signature']:
            kept=[dict(page=prior['row']['page'],line=prior['row']['index'])]+prior['locations']
            for r in [heading]+body: remove(r,'repeated-display',kept_locations=kept)
            result['notes'].append(dict(kind='repeated-display',page=heading['page'],line=heading['index'],
                                        observed=heading['text'],affected_location=kept[0],status='recorded'))
        elif prior and descriptor.get('repeated_display'):
            issue('repeated-display-differs',heading)
        else:
            original_copies[identity]=dict(signature=signature,row=heading,locations=[dict(page=r['page'],line=r['index']) for r in body])
    stack=[]
    counters=Counter()
    seen=Counter()
    last_article=None
    previous=None
    note_map=defaultdict(list)
    for f in footnotes: note_map[f['page']].append(f)
    referenced=Counter()
    symbolic_labels=0
    previous_numbers={}
    pending_prefix={}
    restart_prefix={}
    emitted_tables=set()
    gaps=[]
    for p in pages:
        content=[r for r in rows if r['page']==p['number'] and not r.get('removed') and not r.get('footnote')]
        gaps.extend(b['baseline']-a['baseline'] for a,b in zip(content,content[1:]) if 0<b['baseline']-a['baseline']<body_size*2)
    line_gap=median(gaps) if gaps else body_size*1.5
    def block(r,text=None):
        return dict(text=r['text'] if text is None else text,page=r['page'],lines=[r['index']],kind='paragraph',ocr=r.get('source')=='ocr')
    def current_unit(r):
        if units: return units[-1]
        unit=dict(id='text',title='نص ورد قبل أول عنوان' if any(x.get('heading') for x in rows) else 'نص المصدر',
                  level=2,page=r['page'],end_page=r['page'],kind='section',blocks=[])
        units.append(unit)
        return unit
    def replace_references(r,text,glyphs=None,bounds=None):
        # Preserve the distinction between literal Markdown and references
        # actually recognized from raised source marks.
        try: from .markdowntext import escape_source
        except ImportError: from markdowntext import escape_source
        markup=[];cursor=0
        ordered_glyphs=glyphs if glyphs is not None else r.get('logical_glyphs',r.get('glyphs',[]))
        def content_count(value): return sum(ud.category(c)[0] in 'LN' or c in '*†‡※' for c in value)
        offsets=[];offset=0
        for glyph in ordered_glyphs:
            width=content_count(glyph['text']);offsets.append((offset,offset+width,glyph));offset+=width
        def replace(match):
            nonlocal symbolic_labels,cursor
            label=mark_label(match)
            notes=[f for f in note_map[r['page']] if f['label']==label]
            candidates=[f for f in notes if not f.get('mark_location')] or (notes if len(notes)==1 else [])
            if not candidates: return match.group(0)
            group=1 if match.group(1) is not None else 2
            start=content_count(text[:match.start(group)]);end=start+content_count(match.group(group))
            marked=[g for a,b,g in offsets if a<end and b>start]
            if not marked or not all(g.get('size',r['size'])<=r['size']*.8 and g.get('baseline',r['baseline'])<r['baseline']-1 for g in marked): return match.group(0)
            f=candidates[0]
            if not f.get('mark_location'):
                f['reference_mark']=match.group(0)
                f['reference_order']=sum(referenced.values())
                if not label.isdecimal(): symbolic_labels+=1;f['label_id']='n'+str(symbolic_labels)
                f['mark_location']=(r['page'],r['index'])
            f.setdefault('reference_occurrences',[]).append(dict(page=r['page'],line=r['index'],context=text,start=match.start(),end=match.end(),bounds=bounds))
            referenced[(r['page'],label)]+=1
            token='[^'+f['label_id']+']'
            markup.extend((escape_source(text[cursor:match.start()]),token));cursor=match.end()
            return token
        converted=MARK.sub(replace,text)
        markup.append(escape_source(text[cursor:]));r['_reference_markup']=''.join(markup)
        return converted
    row_lookup={(row['page'],row['index']):row for row in rows}
    for pos,r in enumerate(rows):
        if r.get('removed'):
            repeated=next((n for n in result['notes'] if n['kind']=='repeated-display' and (n['page'],n['line'])==(r['page'],r['index'])),None)
            if repeated:
                target=next((u for u in units if u['page']==repeated['affected_location']['page'] and repeated['affected_location']['line'] in u.get('heading_lines',[])),None)
                if target:
                    title=re.sub(r'\[\^[^]]+\]','',target['title']).rstrip(':– ')
                    try: from .markdowntext import escape_label
                    except ImportError: from markdowntext import escape_label
                    title=escape_label(title)
                    current=current_unit(r)
                    current['blocks'].append(dict(kind='vault-note',text='> ملاحظة المستودع: أعاد المصدر هنا إيراد ['+title+'](#'+target['id']+') بالنص نفسه.',page=r['page'],lines=[]))
                    current['end_page']=max(current['end_page'],r['page'])
            continue
        if r.get('footnote') or r.get('title') or r.get('heading_continuation'): continue
        if r.get('table'):
            table=r['table']; identity=(r['page'],tuple(table.get('bbox',[])))
            if identity not in emitted_tables:
                try: from .layout import region_text
                except ImportError: from layout import region_text
                for table_row,cells in zip(table['rows'],table.get('cells',[])):
                    for column,cell in enumerate(cells):
                        if not cell: continue
                        a,b,c,d=cell['bbox'];parts=[];markup_parts=[]
                        for index in cell['source_lines']:
                            source=row_lookup[r['page'],index]
                            glyphs=[g for g in source.get('logical_glyphs',source.get('glyphs',[])) if a<=(g['x0']+g['x1'])/2<c and b<=(g['top']+g['bottom'])/2<d]
                            if glyphs:
                                parts.append(replace_references(source,region_text(glyphs,source),glyphs,cell['bbox']))
                                markup_parts.append(source['_reference_markup'])
                        if parts: table_row[column]='\n'.join(parts);cell['text']=table_row[column];cell['markup_text']='\n'.join(markup_parts)
                unit=current_unit(r)
                unit['blocks'].append(dict(kind='table',rows=table['rows'],bbox=table['bbox'],
                                          page=r['page'],lines=table.get('source_lines',[]),
                                          cells=table.get('cells',[]),merged_cells=table.get('merged_cells',False)))
                unit['end_page']=max(unit['end_page'],r['page']);emitted_tables.add(identity)
            previous=None
            continue
        if r.get('cover'):
            result['cover'].append(block(r))
            continue
        h=r.get('heading')
        r['text']=replace_references(r,r['text'])
        if h and h.get('code')=='h' and last_article and h.get('matched_rank') is None:
            following=next((x for x in rows[pos+1:] if not x.get('removed') and not x.get('footnote') and not x.get('heading_continuation')),None)
            if not following or not following.get('heading',{}).get('kind')=='article': h=None;r.pop('heading',None)
        if h:
            previous=None
            if h['kind']=='article':
                number=h['number']
                instrument_code=h.get('instrument','')
                if number is not None and not h['suffix']:
                    old=previous_numbers.get(('article',instrument_code))
                    if old is not None and number not in (old,old+1): issue('article-number-sequence',r,previous=old,number=number)
                    previous_numbers[('article',instrument_code)]=number
                if number is None:
                    counters['article-unreadable']+=1
                    token='artu'+str(counters['article-unreadable'])
                    issue('unparsed-designation',r)
                else: token='art'+str(number)+h['suffix']
                parent=stack[-1] if stack else None
                prefix=instrument_code or restart_prefix.get(instrument_code,'')
                if number==1 and not h['suffix'] and old is not None and old>=1:
                    following=next((x for x in rows[pos+1:] if x.get('heading',{}).get('kind')=='article' and not x.get('removed') and x['heading'].get('instrument','')==instrument_code),None)
                    if following and following['heading']['number']==2 and not following['heading']['suffix']:
                        # The earliest enclosing division opened since the preceding article owns the restart.
                        previous_article=next((u for u in reversed(units) if u['kind']=='article' and u.get('instrument','')==instrument_code),None)
                        opened=[s for s in stack if not previous_article or (s['page'],min(s.get('heading_lines',[0])))>(previous_article['page'],min(previous_article.get('heading_lines',[0])))]
                        if opened:
                            restart_prefix[instrument_code]=opened[0]['id']
                            prefix=instrument_code or opened[0]['id']
                            result.setdefault('numbering_findings',[]).append(dict(kind='article-number-restart',page=r['page'],line=r['index'],observed=r['text'],affected_id=prefix+'-'+token,status='recorded'))
                            issues[:]=[finding for finding in issues if not (finding['kind']=='article-number-sequence' and finding['page']==r['page'] and finding['line']==r['index'])]
                        else: issue('article-restart-boundary',r)
                id_=(prefix+'-' if prefix else '')+token
                if not prefix and parent and parent['kind']=='section' and parent['id']!='text': id_=parent['id']+'-'+token
                last_article=True
            else:
                last_article=None
                code=h['code']
                if code=='h':
                    if h.get('matched_rank') is not None:
                        while stack and (stack[-1].get('code')=='h' or stack[-1].get('rank',-1)>=h['matched_rank']): stack.pop()
                    elif h.get('ordinal'):
                        while stack and stack[-1].get('ordinal'): stack.pop()
                    else:
                        rank=(r['size'],bool(r.get('box')),centered(r),bool(r.get('underline')))
                        while stack and stack[-1].get('code')=='h' and stack[-1].get('style_rank',(0,))<=rank: stack.pop()
                        if key(r['text']).rstrip(':') in titled and stack and r['size']>=stack[0].get('size',body_size): stack=[]
                elif h['kind']=='division':
                    while stack and (stack[-1].get('code')=='h' or stack[-1].get('rank',-1)>=h['rank']): stack.pop()
                else: stack=[]
                parent=stack[-1] if stack else None
                parent_id=parent['id'] if parent else ''
                if h.get('instrument_section'):
                    token=code
                elif code=='h' or h['kind']=='section':
                    counters[(parent_id,code)]+=1
                    token=code+str(counters[(parent_id,code)])
                elif h['number'] is None:
                    counters[(parent_id,code,'unknown')]+=1
                    token=code+'u'+str(counters[(parent_id,code,'unknown')])
                    issue('unparsed-division-number',r)
                else: token=code+str(h['number'])
                id_=parent_id+'-'+token if parent else token
                if h.get('number') is not None:
                    number_key=(parent_id,code)
                    old=previous_numbers.get(number_key)
                    if old is not None and h['number']!=old+1: issue('division-number-sequence',r,previous=old,number=h['number'])
                    previous_numbers[number_key]=h['number']
            seen[id_]+=1
            if seen[id_]>1:
                issue('duplicate-number',r,id=id_)
                id_+='-dup'+str(seen[id_])
            unit=dict(id=id_,title=r['text'],level=(parent['level']+1 if parent else 2),
                      page=r['page'],end_page=r['page'],kind=h['kind'],blocks=[],
                      heading_lines=r.get('heading_lines',[r['index']]),**{k:v for k,v in h.items() if k not in ('kind','number','suffix')},size=r['size'])
            unit['heading_ocr']=r.get('source')=='ocr'
            if h['kind']=='article':
                unit['number']=h['number']
                unit['number_suffix']=h['suffix']
            if h.get('code')=='h': unit['style_rank']=(r['size'],bool(r.get('box')),centered(r),bool(r.get('underline')))
            units.append(unit)
            if h['kind']=='article':
                separator=re.search(r'[:–]',r['text'])
                if separator and r['text'][separator.end():].strip():
                    unit['title']=r['text'][:separator.end()]
                    unit['blocks'].append(block(r,r['text'][separator.end():].strip()))
            if h['kind']!='article': stack.append(unit)
            continue
        # Before the first structural heading, title-page material stays with the cover.
        if not units and result['title_pages'] and r['page']<=max(result['title_pages']):
            result['cover'].append(block(r))
            continue
        unit=current_unit(r)
        text=r['text']
        verse=_hemistichs(r) if centered(r) and not r.get('plan') and not r.get('instrument_switch') else None
        if verse:
            if any('…' in item['source_text'] for item in original_rows):
                issue('hemistich-separator-conflict',r)
                verse=None
            elif key(' '.join(verse)).replace(' ','')!=key(text).replace(' ',''):
                issue('hemistich-reading-disagreement',r)
                verse=None
            else: text=' … '.join(verse)
        starts=bool(r.get('instrument_switch') or r.get('paragraph_start') or re.match(r'^(?:\d+\s*[-–.)]|\([0-9]+\)|[اأبجدهوزحطيكلم]\s*[-–.)]|–\s)',text))
        starts=starts or bool(verse)
        annotation=bool(re.match(r'^(?:[–\[\s]*)(?:تم تعديل|جري تعديل|عدلت|تم الغاء|الغيت|تم حذف|حذفت|تمت اضافه|تم اضافه|اضيفت|تم احلال|اعيد ترقيم|تم بموجب|تضمن المرسوم)',key(text)))
        if 'بموجب' in key(text) and re.search(r'تعديل|الغاء|حذف|اضافه|احلال|ترقيم',key(text)) and not annotation:
            issue('annotation-boundary',r)
        target=unit['blocks']
        join=False
        if previous and target and target[-1]['kind']=='paragraph' and not starts and not annotation:
            same_page=previous['page']==r['page']
            vertical=r['baseline']-previous['baseline'] if same_page else line_gap
            short=previous['x0']>left+column_width*.1
            indent=r['x1']<right-column_width*.06
            size_change=abs(previous['size']-r['size'])>.8
            terminal=bool(re.search(r'[.:؛!؟]["»”\])]*$',previous['text']))
            full=previous['x0']<=left+column_width*.05
            # A gap past the book's learned paragraph spacing (below the default 1.5) breaks only where the
            # line above ends a sentence or stops short: a full line ending mid-sentence goes on.
            ratio=config.get('paragraph_gap_ratio',1.5)
            gap_break=vertical>line_gap*1.5 or (vertical>line_gap*ratio and (terminal or not full))
            # A size change alone does not end a full line that stops mid-sentence (a run-in label
            # in a larger font changes the size measured for its line) when the book opts in.
            size_break=size_change and not (config.get('sentence_continuation') and full and not terminal)
            join=not(short or indent or gap_break or size_break or terminal and not full)
            if (not join and config.get('list_continuation') and not terminal and not size_change
                    and vertical<=line_gap*1.5 and target[-1].get('list_item')):
                # A list item that wraps: its second line is indented under the item's text (a hanging
                # indent), which the paragraph rule reads as a new paragraph.
                join=True
            if short and not terminal: issue('short-line-paragraph-break',r)
            if full and (terminal or size_change) and join: issue('paragraph-boundary',r)
            if join and not same_page: issue('cross-page-paragraph-join',r,previous_page=previous['page'])
        action=row_decision(r).get('action')
        if action in ('join','break'):
            join=action=='join' and bool(target and target[-1]['kind']=='paragraph')
            result.setdefault('resolved',[]).append(dict(kind='paragraph-boundary',page=r['page'],line=r['index'],action=action))
        if join:
            target[-1]['text']+=' '+text
            target[-1]['lines'].append(r['index'])
            target[-1].setdefault('line_refs',[{'page':target[-1]['page'],'line':i} for i in target[-1]['lines'][:-1]])
            target[-1]['line_refs'].append(dict(page=r['page'],line=r['index']))
        else:
            b=block(r)
            b['text']=text
            if config.get('list_continuation') and re.match(r'^(?:[-–•]\s|\d{1,3}\s*[-–.)]\s|\(\d{1,3}\)\s|[أبجدهوزحطي]\s*[-–)]\s)',text):
                b['list_item']=True
            if verse:
                b['hemistich_separator']='…'
                b['hemistichs']=verse
            if annotation: b['label']='source-annotation'
            target.append(b)
        unit['end_page']=r['page']
        previous=None if verse else r
    link_plain_marks(footnotes,units,row_lookup,referenced)
    for f in sorted(footnotes,key=lambda f:f.get('reference_order',float('inf'))):
        location=f.get('mark_location',(f['page'],f['lines'][0]))
        matching=[u for u in units if (u['page'],min(u.get('heading_lines',[0])))<=location]
        target=matching[-1] if matching else current_unit(dict(page=f['page']))
        target['blocks'].append(f)
        target['end_page']=max(target['end_page'],f.get('end_page',f['page']))
        if not f.get('mark_location'):
            issue('unpaired-footnote',dict(page=f['page'],index=f['lines'][0],text=f['text']),label=f['label'],marks=referenced[(f['page'],f['label'])])
    for f in footnotes:
        if labels[f['label']]>1:
            issue('footnote-number-restart',dict(page=f['page'],index=f['lines'][0],text=f['text']),label=f['label'])
    for i,u in enumerate(units):
        paragraphs=[b for b in u['blocks'] if b['kind']=='paragraph']
        texts=[key(b['text']).replace(' ','') for b in paragraphs]
        if len(texts)>1 and len(texts)%2==0 and texts[:len(texts)//2]==texts[len(texts)//2:]:
            issue('duplicate-body-review',dict(page=u['page'],index=u.get('heading_lines',[0])[0],text=u['title']))
        for child in units[i+1:]:
            if child['level']<=u['level']: break
            u['end_page']=max(u['end_page'],child['end_page'])
    result['classification'] = []
    for row in rows:
        role = ('removed' if row.get('removed') else 'title' if row.get('title') else
                'footnote' if row.get('footnote') else 'table-cell' if row.get('table') else 'cover' if row.get('cover') else
                'heading-continuation' if row.get('heading_continuation') else
                'heading' if row.get('heading') else 'instrument-label' if row.get('instrument_switch') else 'body')
        result['classification'].append(dict(page=row['page'],line=row['index'],role=role,text=row['text']))
    for finding in issues+result.get('resolved',[]):
        if finding['kind']=='footnote-number-restart':
            result.setdefault('numbering_findings',[]).append(dict(kind=finding['kind'],page=finding['page'],line=finding['line'],observed=finding['text']))
        elif 'number' in finding['kind'] or finding['kind'] in ('unparsed-designation','unparsed-division-number'):
            position=(finding['page'],finding['line'])
            affected=next((u for u in reversed(units) if (u['page'],min(u.get('heading_lines',[0])))<=position),None)
            kind=finding['kind'];observed=finding['text']
            if kind in ('article-number-sequence','division-number-sequence'):
                kind='numbering-gap' if finding['number']>finding['previous']+1 else 'order-break'
                observed=str(finding['previous'])+'، '+str(finding['number'])
            elif kind in ('unparsed-designation','unparsed-division-number'): kind='unreadable-heading-number'
            result['notes'].append(dict(kind=kind,affected_id=affected['id'] if affected else 'text',
                                        observed=observed,page=finding['page'],line=finding['line'],status='recorded' if finding.get('action') else 'open'))
    for note in result['notes']:
        if 'affected_id' not in note:
            location=note.get('affected_location',dict(page=note['page'],line=note['line']))
            owner=next((u for u in units if u['page']==location['page'] and location['line'] in u.get('heading_lines',[])),None)
            note['affected_id']=owner['id'] if owner else 'text'
    result['counts']=dict(divisions=sum(u['kind']=='division' for u in units),articles=sum(u['kind']=='article' for u in units),
                          footnotes=len(footnotes),removed=len(result['removed']),issues=len(issues))
    ranges=[]
    for document_page,printed_page in sorted(printed_labels.items()):
        if ranges and document_page==ranges[-1][1]+1 and printed_page==ranges[-1][3]+1:
            ranges[-1][1]=document_page;ranges[-1][3]=printed_page
        else: ranges.append([document_page,document_page,printed_page,printed_page])
    result['page_labels']=[(str(a) if a==b else f'{a}-{b}')+' = '+(str(c) if c==d else f'{c}-{d}') for a,b,c,d in ranges]
    result['calibration']=dict(body_size=body_size,line_gap=line_gap,column=[left,right],level_sizes=dict(level_sizes))
    return result
