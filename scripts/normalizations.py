"""Evidence-based normalization disclosures and v17 fixed reading notes."""
from __future__ import annotations
from collections import Counter
import re
import unicodedata as ud

CODES=[('vol','الجزء'),('book','الكتاب'),('div','القسم'),('part','الباب'),('ch','الفصل'),('topic','المبحث'),('subtopic','المطلب'),('sec','الفرع'),('h','عنوان بلا لفظ تقسيم'),('art','المادة'),('front','ما ورد قبل النص الرئيس'),('annex','الملحق'),('back','ما ورد بعد النص الرئيس'),('bis','مكرر')]
PARTS=[('running headers','ترويسات الصفحات'),('running footers','تذييلات الصفحات'),('page numbers','أرقام الصفحات'),('watermarks','العلامات المائية'),('cover decoration','زخارف الغلاف'),('hidden text','النص المخفي'),('source table of contents','فهرس المصدر'),('website export remnants','بقايا التصدير من الموقع الإلكتروني')]
CONTROLS=set('\u00ad\u061c\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff')


def _blocks(assembly):
    return list(assembly.get('cover',[]))+[b for unit in assembly.get('units',[]) for b in unit.get('blocks',[])]


def _fold(c):
    n=ord(c)
    if (0xFB50<=n<=0xFDFF or 0xFE70<=n<=0xFEFC) and not (0xFDF0<=n<=0xFDFC and n!=0xFDF2):
        return ud.normalize('NFKC',c).lstrip(' ـ') if (0xFC5E<=n<=0xFC63 or 0xFCF2<=n<=0xFCF4 or 0xFE70<=n<=0xFE7F) else ud.normalize('NFKC',c)
    return c


def normalization_rows(reader_data:dict,assembly:dict,config:dict)->list[dict]:
    counts=Counter(); furniture=Counter(); pages=reader_data.get('pages',[])
    lookup={(p.get('number'),i):(line,p) for p in pages for i,line in enumerate(p.get('lines',[]))}
    for page in pages:
        for line in page.get('lines',[]):
            glyphs=line.get('glyphs',[])
            raw=''.join(g.get('raw',g.get('stored_text',g.get('text',''))) for g in sorted(glyphs,key=lambda x:x.get('order',0)))
            for c in raw:
                if _fold(c)!=c or c in CONTROLS or c in 'کھ': counts['encoding']+=1
                if '\u0660'<=c<='\u0669' or '\u06f0'<=c<='\u06f9': counts['digits']+=1
                if c.isspace() and c!=' ': counts['spaces']+=1
            counts['spaces']+=len(re.findall(' {2,}',raw))
            counts['spaces']+=int(bool(raw) and (raw.startswith(' ') or raw.endswith(' ')))
            counts['tatweel']+=max(0,raw.count('ـ')-line.get('text','').count('ـ'))
            for g in glyphs:
                before=g.get('raw',g.get('stored_text',g.get('text','')));after=g.get('text','')
                if 'ی' in before and 'ي' in after: counts['encoding']+=1
    for item in reader_data.get('glyph_audit',reader_data.get('audit',{}).get('glyph_classes',[])):
        cmap=''.join(item.get('cmap',[]))
        if any('\u0660'<=c<='\u0669' or '\u06f0'<=c<='\u06f9' for c in cmap) and any(c in '0123456789' for c in item.get('text','')): counts['digits']+=1
    blocks=_blocks(assembly)
    for block in blocks:
        refs=block.get('line_refs',block.get('lines',[]))
        if block.get('kind') in ('paragraph','footnote') and len(refs)>1: counts['paragraph']+=len(refs)-1
        if block.get('kind')=='footnote': counts['footnotes']+=1
        if block.get('hemistichs') or block.get('kind')=='verse': counts['verse']+=1
        if block.get('ocr'):
            counts['ocr']+=int(block.get('marks_removed',0))
    # A source cover line printed before the title moves below the emitted H1.
    title_refs=assembly.get('title_lines',[])
    for block in assembly.get('cover',[]):
        refs=block.get('line_refs',[{'page':block.get('page'),'line':i} for i in block.get('lines',[])])
        for ref in refs:
            if any(t.get('page')==ref.get('page') and ref.get('line',0)<t.get('line',0) for t in title_refs): counts['move_above']+=1
    for unit in assembly.get('units',[]):
        if unit.get('kind')=='article' and any(b.get('page')==unit.get('page') and set(b.get('lines',[]))&set(unit.get('heading_lines',[])) for b in unit.get('blocks',[])): counts['split']+=1
    for move in assembly.get('moves',[]):
        kind=move.get('rule',move.get('kind',''))
        if kind in ('12a','above-heading','lines-above-heading'): counts['move_above']+=1
        if kind in ('12b','designation-split'): counts['split']+=1
        if kind in ('12c','division-before-article'): counts['move_division']+=1
    for item in assembly.get('removed',[])+assembly.get('removed_regions',[]):
        rule=str(item.get('rule',item.get('part',''))).lower()
        explicit=item.get('parts',[])
        if isinstance(explicit,str): explicit=[explicit]
        if 'running headers and footers' in rule or 'running headers and footers' in explicit:
            furniture['running headers']+=1; furniture['running footers']+=1; continue
        if explicit:
            selected=[part for part in explicit if part in dict(PARTS)]
            for part in selected:furniture[part]+=1
            if selected:continue
        matched=False
        for english,_ in PARTS:
            if english in rule: furniture[english]+=1; matched=True
        if matched: continue
        if any(k in rule for k in ('hidden','occluded')): furniture['hidden text']+=1
        elif 'watermark' in rule: furniture['watermarks']+=1
        elif 'cover' in rule and ('decor' in rule or 'shape' in rule): furniture['cover decoration']+=1
        elif 'contents' in rule or 'source-toc' in rule: furniture['source table of contents']+=1
        elif 'page-number' in rule: furniture['page numbers']+=1
        elif any(k in rule for k in ('navigation','website','export','furniture-pattern','decision-removal')): furniture['website export remnants']+=1
        elif any(k in rule for k in ('repeat-body','printed-repeat','structural-title-repeat','designation-repeat','repeated-display')): counts['repeat']+=1
        elif any(k in rule for k in ('header','footer','band','furniture')):
            found=lookup.get((item.get('page'),item.get('line')))
            if 'footer' in rule or found and found[0].get('top',0)>found[1].get('height',1)*.5: furniture['running footers']+=1
            elif 'header' in rule or found: furniture['running headers']+=1
    repairs=reader_data.get('repairs',reader_data.get('audit',{}).get('repairs',[]))
    for repair in repairs:
        if repair.get('old')==repair.get('new'): continue
        basis=str(repair.get('basis',repair.get('evidence',''))).lower()
        if 'redaction' in basis or 'hidden' in basis:
            furniture['hidden text']+=1
        else: counts['repair']+=1
    hidden=reader_data.get('audit',{}).get('hidden_spans',[])
    if hidden: furniture['hidden text']=max(furniture['hidden text'],len(hidden))
    for page in pages:
        for region in page.get('image_regions',[]):
            if region.get('role')=='decoration':
                evidence=region.get('evidence','')
                part=region.get('part')
                if part in dict(PARTS): furniture[part]+=1
                elif 'overlapping visible text' in evidence: furniture['watermarks']+=1
                elif 'band' in evidence:
                    bbox=region.get('bbox',[0,0,0,0]); furniture['running headers' if bbox[1]<page.get('height',1)*.5 else 'running footers']+=1
        counts['ocr']+=int(page.get('ocr_marks_removed',0))
        counts['digits']+=int(page.get('ocr_digits_folded',0))
    rows=[]
    def add(key,label,phrase,rule):
        if counts[key]: rows.append(dict(label=label,phrase=phrase,rule=rule,evidence_count=counts[key]))
    if counts['encoding'] and counts['spaces']: rows.append(dict(label='character encoding and spaces normalized',phrase='توحيد ترميز الحروف والمسافات',rule='3–5, 7',evidence_count=counts['encoding']+counts['spaces']))
    elif counts['encoding']: add('encoding','character encoding normalized','توحيد ترميز الحروف','3–5')
    elif counts['spaces']: add('spaces','spaces normalized','توحيد المسافات','7')
    add('digits','Western digits','كتابة الأرقام بصورتها الغربية (0–9)','6')
    add('tatweel','decorative tatweel removed','حذف الكشيدة الزخرفية','8')
    add('paragraph','paragraph lines joined','وصل أسطر الفقرة الواحدة','9')
    separator=assembly.get('hemistich_separator',config.get('hemistich_separator','…')).strip()
    add('verse','verse hemistichs separated','الفصل بين صدر البيت وعجزه بالعلامة «'+separator+'»','9')
    english=[];arabic=[];total=0
    both=furniture['running headers'] and furniture['running footers']
    for part,phrase in PARTS:
        if not furniture[part]: continue
        total+=furniture[part]
        if both and part=='running footers':continue
        if both and part=='running headers':part,phrase='running headers and footers','ترويسات الصفحات وتذييلاتها'
        english.append(part);arabic.append(phrase)
    if total:rows.append(dict(label='page furniture removed: '+', '.join(english),phrase='حذف '+' و'.join(arabic),rule='10',evidence_count=total))
    add('footnotes','footnotes as Markdown footnotes','تحويل الحواشي إلى حواشٍ بصيغة Markdown','11')
    add('move_above','lines above a heading moved below it','نقل ما طُبع فوق العنوان من أسطر تابعة له إلى ما بعده','12a')
    add('split','designations split from their text','فصل عنوان المادة عن نصها إذا طُبعا في سطر واحد','12b')
    add('move_division','division headings moved before their article','نقل عنوان التقسيم المطبوع بعد عنوان المادة إلى ما قبلها','12c')
    add('repair','text-layer repairs','استعادة ما أخطأت طبقة النص في ترميزه من الحروف كما يظهر في الصفحة المطبوعة','13')
    add('repeat','printed repeats published once','الاكتفاء بنسخة واحدة مما طُبع أكثر من مرة بالنص نفسه','14')
    add('ocr','OCR marks removed','حذف علامات التشكيل مما استُخرج بالتعرّف الضوئي على الحروف','15')
    return rows


def reading_notes(config:dict,assembly:dict,rows:list[dict])->list[str]:
    parts=[s for s in config.get('source_files',[]) if s.get('role','part')=='part']
    source='ملف المصدر (PDF)' if len(parts)<=1 else 'ملفَّي المصدر (PDF)' if len(parts)==2 else 'ملفات المصدر (PDF)'
    first='> ملاحظة المستودع: نُقل نص هذا الملف بصياغته وترتيبه من '+source
    # The specification has no no-change template; omit its optional change claim
    # rather than inventing a normalization when no applicable rule was observed.
    notes=[first+('، ولم يُغيَّر فيه إلا ما يلي: '+'، و'.join(r['phrase'] for r in rows) if rows else '')+'.']
    units=[u for u in assembly.get('units',[]) if u.get('id') and u['id']!='text']
    if units:
        division=next((u for u in units if u.get('kind')=='division' and u.get('code')!='h'),None)
        examples=[]
        if division:
            examples=[division]
            other=next((u for u in units if u.get('kind')=='article'),None)
            if other is None:other=next((u for u in units if u['id'].startswith(division['id']+'-')),None)
            if other:examples.append(other)
        if len(examples)<2:examples=units[:2]
        names=' و'.join('«#'+u['id']+'»' for u in examples)
        notes.append('> ملاحظة المستودع: العناوين ومستوياتها مأخوذة من تقسيمات المصدر، وفي آخر عنوان كل تقسيم ومادة معرّفه الثابت بعد «—»، ويُحال إليه برابط يتكوّن من الرمز # متبوعاً بالمعرّف، مثل '+names+'.')
    used=set()
    for unit in units:
        used.update(re.findall(r'(?:^|-)([a-z]+)(?:[0-9]|$)',unit['id']))
        if unit.get('code'):used.add(unit['code'])
        if 'bis' in unit['id']:used.add('bis')
    glosses=[(c,g) for c,g in CODES if c in used and c!='bis']
    for instrument in config.get('instruments',[]):
        if instrument.get('code') in used:glosses.append((instrument['code'],instrument['name_ar']))
    if 'bis' in used:glosses.append(('bis','مكرر'))
    if glosses:notes.append('> ملاحظة المستودع: رموز المعرّفات: '+'، '.join(c+' = '+g for c,g in glosses)+'.')
    generated=assembly.get('generated_headings',[])
    fourth='> ملاحظة المستودع: الفهرس، والمعرّفات'
    for heading in generated:fourth+='، وعنوان «'+(heading.get('title',heading.get('text','')) if isinstance(heading,dict) else heading)+'»'
    if assembly.get('source_notes'):fourth+='، وقائمة «ملاحظات على نص المصدر»'
    labels=any(b.get('label')=='source-annotation' for b in _blocks(assembly))
    if labels:fourth+='، وعبارة «ملاحظة من المصدر:»'
    fourth+='، والأسطر التي تبدأ بعبارة «ملاحظة المستودع» من إعداد المستودع، وليست من نص المصدر'
    if labels:fourth+='؛ أما ما يلي عبارة «ملاحظة من المصدر:» فمن نص المصدر نفسه'
    notes.append(fourth+'.')
    all_ocr=assembly.get('all_pages_ocr') or config.get('extraction')=='ocr'
    if assembly.get('page_count') and len(set(assembly.get('ocr_pages',[])))==assembly['page_count']:all_ocr=True
    if all_ocr:notes.append('> ملاحظة المستودع: استُخرج نص هذا الملف من صور صفحات المصدر بالتعرّف الضوئي على الحروف، فقد يختلف فيه بعض الحروف أو الأرقام أو علامات الترقيم عن الأصل.')
    return notes


def normalization_audit(reader_data:dict,assembly:dict,config:dict)->dict:
    """Return reviewable disclosures; counts are positive evidence witnesses.

    Different rules count different events (glyph changes, joins, or removals),
    so their evidence counts must not be treated as a total changed-character count.
    """
    rows=normalization_rows(reader_data,assembly,config)
    return {'rows':rows,'applied_rows':len(rows),
            'evidence_by_rule':{r['rule']:r['evidence_count'] for r in rows},
            'always_applied_reading_rules_not_listed':['1','2'],
            'count_basis':'observed glyph differences, logged operations, or assembled block references'}
