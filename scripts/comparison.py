"""Read-only comparisons of separately assembled sources and published units.

The caller remains responsible for fresh two-reader verification of compare
sources. This module never joins compare material into the main assembly.
"""
from __future__ import annotations
from copy import deepcopy
from difflib import SequenceMatcher
from html.parser import HTMLParser
import re
import unicodedata as ud


def _space(text):
    return ud.normalize('NFC',re.sub(r'\s+',' ',text).strip())


def _canonical_text(text):
    # Local page-qualified reference IDs are generated metadata, not wording.
    return _space(re.sub(r'\[\^(?:(?:p)?[0-9]+-)?([^\]]+)\]',r'[^\1]',text))


def apply_comparisons(config,assembly,comparisons):
    """Attach explicitly configured comparison notes without inserting its text."""
    reports=[]
    for source in comparisons:
        report=compare(config,assembly,source['data'],source['source_file'])
        reports.append({'source_file':source['source_file'],**report})
        assembly.setdefault('notes',[]).extend(report['notes'])
        assembly.setdefault('issues',[]).extend(report['compare_issues'])
    assembly['comparisons']=reports
    return assembly


def _block(block):
    kind=block.get('kind','paragraph')
    if kind=='table':
        rows=block.get('rows',[])
        return (kind,tuple(tuple(_canonical_text(c.get('text','') if isinstance(c,dict) else str(c)) for c in row) for row in rows))
    text=_canonical_text(block.get('text',''))
    label=block.get('label','') if kind=='footnote' else ''
    return (kind,str(label),text)


def _content(unit):
    return (_canonical_text(unit.get('title','')),tuple(_block(b) for b in unit.get('blocks',[])))


def _text(unit):
    values=[unit.get('title','')]
    for block in unit.get('blocks',[]):
        if block.get('kind')=='table':
            values.extend(' | '.join(c.get('text','') if isinstance(c,dict) else str(c) for c in row) for row in block.get('rows',[]))
        else:values.append(block.get('text',''))
    return '\n\n'.join(_canonical_text(v) for v in values if v)


def _index(units):
    result={}
    for unit in units:
        id_=unit['id']
        if id_ in result:raise ValueError('Duplicate unit ID in comparison input: '+id_)
        result[id_]=unit
    return result


def _word_diff(old,new):
    a=old.split();b=new.split()
    return [{'op':tag,'old':' '.join(a[i:j]),'new':' '.join(b[k:l]),
             'old_range':[i,j],'new_range':[k,l]}
            for tag,i,j,k,l in SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if tag!='equal']


def compare(config,main_assembly,compare_pages,source_name)->dict:
    """Compare source units without changing the inputs or approving differences."""
    if __package__:
        from .structure import assemble
    else:
        from structure import assemble
    pages=compare_pages.get('pages',[]) if isinstance(compare_pages,dict) else compare_pages
    alternate=assemble(deepcopy(config),deepcopy(pages),deepcopy(config.get('decisions',{})))
    main=main_assembly.get('units',[]);other=alternate.get('units',[])
    left=_index(main);right=_index(other)
    differences=[];notes=[];matched=0
    phrase='اختلاف بين ملفَّي المصدر' if len(config.get('source_files',[]))==2 else 'اختلاف بين ملفات المصدر'
    def difference(id_,kind,unit,other_unit):
        original=_text(unit) if unit else ''
        variant=_text(other_unit) if other_unit else ''
        delta=_word_diff(original,variant)
        observed=next((d['old'] or d['new'] for d in delta),'')
        if not observed and kind=='paragraph-boundaries':observed=original
        item={'affected_id':id_,'source_file':source_name,
              'page':other_unit.get('page') if other_unit else None,
              'observed':observed,'main_text':original,'compare_text':variant,'kind':kind}
        if kind=='unit-order':item['observed']=id_
        differences.append(item)
        notes.append({'kind':'two supplied files differ','phrase':phrase,'affected_id':id_,
                      'source_file':source_name,'page':item['page'],'observed':item['observed']})
    common_main=[u['id'] for u in main if u['id'] in right]
    common_other=[u['id'] for u in other if u['id'] in left]
    displaced={id_ for i,id_ in enumerate(common_main) if common_other[i]!=id_}
    for unit in main:
        id_=unit['id'];other_unit=right.get(id_)
        if other_unit is None:difference(id_,'missing-in-compare',unit,None);continue
        if _content(unit)!=_content(other_unit):
            same_words=_text(unit).split()==_text(other_unit).split()
            difference(id_,'paragraph-boundaries' if same_words else 'wording',unit,other_unit)
        elif id_ not in displaced:matched+=1
        if id_ in displaced:difference(id_,'unit-order',unit,other_unit)
    for unit in other:
        if unit['id'] not in left:difference(unit['id'],'missing-in-main',None,unit)
    return {'differences':differences,'notes':notes,'matched':matched,
            'outline':[{'title':u['title'],'page':u['page'],'heading_lines':u.get('heading_lines',[])} for u in other],
            'compare_issues':alternate.get('issues',[]),'fresh_two_reader_verification_required':True}


class _HTMLText(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[]
    def handle_data(self,data):self.parts.append(data)
    def handle_starttag(self,tag,attrs):
        if tag in ('br','p','tr','td','th'):self.parts.append(' ')


def _plain(markdown,id_):
    from markdown_it import MarkdownIt
    # Generated ID suffix and vault commentary do not change source wording.
    markdown=re.sub(r'(?m)^(\s*#{1,6}\s+.*?)\s+—\s+'+re.escape(id_)+r'\s*$',r'\1',markdown)
    markdown=re.sub(r'(?m)^> ملاحظة المستودع:.*(?:\n|$)','',markdown)
    markdown=re.sub(r'\[\^[^\]]+\](?!:)', '',markdown)
    markdown=re.sub(r'(?m)^\[\^([^\]]+)\]:\s*',r'\1 ',markdown)
    parser=MarkdownIt('commonmark').enable('table')
    rendered=parser.render(markdown)
    text=_HTMLText();text.feed(rendered)
    return _space(''.join(text.parts))


def _published_units(markdown):
    anchor=re.compile(r'''(?m)^\s*<a\b[^>]*\bid\s*=\s*["']([a-z][a-z0-9]*(?:-[a-z0-9]+)*)["'][^>]*>\s*</a>\s*$''')
    markers=list(anchor.finditer(markdown));units=[];seen=set()
    for i,match in enumerate(markers):
        id_=match.group(1)
        if id_ in seen:raise ValueError('Duplicate published anchor: '+id_)
        seen.add(id_)
        if id_ in ('top','toc','notes'):continue
        end=markers[i+1].start() if i+1<len(markers) else len(markdown)
        text=_plain(markdown[match.end():end],id_)
        units.append({'id':id_,'text':text})
    return units


def compare_published(old_md,new_md)->dict:
    """Return added/removed/changed units with word diffs; perform no writes."""
    old=_published_units(old_md);new=_published_units(new_md)
    left=_index(old);right=_index(new)
    return {'added':[u for u in new if u['id'] not in left],
            'removed':[u for u in old if u['id'] not in right],
            'changed':[{'id':u['id'],'old_text':left[u['id']]['text'],'new_text':u['text'],
                        'word_diff':_word_diff(left[u['id']]['text'],u['text'])}
                       for u in new if u['id'] in left and u['text']!=left[u['id']]['text']]}
