"""Resolve bidi over complete paragraphs, then reorder each physical line (L2)."""
from copy import deepcopy
import re
import unicodedata as ud
from bidi import algorithm


def visual_lines(lines):
    text=' '.join(lines)
    storage=algorithm.get_empty_storage()
    storage['base_level']=algorithm.get_base_level(text)
    storage['base_dir']='R' if storage['base_level'] else 'L'
    algorithm.get_embedding_levels(text,storage)
    for i,char in enumerate(storage['chars']): char['source_index']=i
    algorithm.explicit_embed_and_overrides(storage)
    algorithm.resolve_weak_types(storage)
    algorithm.resolve_neutral_types(storage,False)
    algorithm.resolve_implicit_levels(storage,False)
    output=[];start=0
    for line in lines:
        selected=[deepcopy(c) for c in storage['chars'] if start<=c['source_index']<start+len(line)]
        part={'base_level':storage['base_level'],'base_dir':storage['base_dir'],'chars':selected,'runs':[]}
        if selected:
            algorithm.reorder_resolved_levels(part,False)
            algorithm.apply_mirroring(part,False)
        output.append(''.join(c['ch'] for c in part['chars']))
        start+=len(line)+1
    return output


def reduced(text):
    result=[]
    for c in ud.normalize('NFC',text):
        if c.isspace() or ud.category(c).startswith('M') or c=='ـ' or ud.category(c)=='Cf': continue
        if c in '()[]{}«»‹›': c='B'
        if 0x660<=ord(c)<=0x669 or 0x6f0<=ord(c)<=0x6f9: c=str(ud.digit(c))
        result.append(c)
    return ''.join(result)


def page_visual(line):
    parts=[]
    for glyph in sorted(line['glyphs'],key=lambda g:g['x0']):
        text=glyph['text']
        if any(ud.bidirectional(c)=='AL' for c in text): text=''.join(reversed(text))
        parts.append(text)
    return reduced(''.join(parts))


def check_line(text,line):
    return reduced(visual_lines([text])[0])==page_visual(line)


def check_document(pages,assembly):
    lookup={(p['number'],i):line for p in pages for i,line in enumerate(p['lines'])}
    groups=[];used=set()
    for unit in assembly['units']:
        refs=[(unit['page'],i) for i in unit.get('heading_lines',[])]
        if refs: groups.append(refs);used.update(refs)
        for block in unit['blocks']:
            refs=[(r['page'],r['line']) for r in block.get('line_refs',[])] or [(block['page'],i) for i in block.get('lines',[])]
            if refs: groups.append(refs);used.update(refs)
    groups.extend([[ref] for ref in lookup if ref not in used])
    findings=[];checked=0;negatives=0;caught=0
    for group in groups:
        valid=[ref for ref in group if ref in lookup]
        strings=[lookup[ref]['text'] for ref in valid]
        if not strings: continue
        visual=visual_lines(strings)
        for i,ref in enumerate(valid):
            line=lookup[ref]
            if line.get('source')=='ocr': continue
            if not any(ud.bidirectional(c) in ('L','EN','AN') for c in line['text']): continue
            checked+=1
            printed=page_visual(line)
            if reduced(visual[i])!=printed:
                findings.append({'page':ref[0],'line':ref[1],'text':line['text'],'expected_visual':printed,'computed_visual':reduced(visual[i])})
            match=next((m for m in re.finditer(r'\d{2,}|[A-Za-z]{2,}',strings[i]) if m.group()!=m.group()[::-1]),None)
            if match:
                wrong=list(strings)
                wrong[i]=strings[i][:match.start()]+''.join(reversed(match.group()))+strings[i][match.end():]
                negatives+=1
                caught+=reduced(visual_lines(wrong)[i])!=printed
    return {'checked':checked,'mismatches':findings,'negative_controls':negatives,'negative_controls_caught':caught,'method':'paragraph W1-W7/N1-N2/I1-I2; L1-L2 and mirroring per physical line'}
