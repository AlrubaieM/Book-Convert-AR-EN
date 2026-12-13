"""Independent PyMuPDF glyph reading; never imports the primary reader.

Coordinates are unrotated page coordinates, matching get_texttrace. Decisions
may use ``font:gid`` keys (replacement strings or dictionaries containing text
and evidence); settings live under ``settings``. No visual approval is inferred.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
import re
import unicodedata as ud

import pymupdf
from fontTools.ttLib import TTFont

_REMOVED = set('\u00ad\u061c\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff')
_KEPT = set(chr(n) for n in range(0xFDF0, 0xFDFD)) - {'ﷲ'}


def _arabic(c):
    return '\u0621' <= c <= '\u063a' or '\u0641' <= c <= '\u064a' or c == '\u0671'


def _mark(text):
    return bool(text) and all(ud.category(c) in ('Mn', 'Me') for c in text)


def normalize(text, issues, audit, extra_letters=''):
    folded=[]
    for c in text:
        n=ord(c)
        if c in _REMOVED:
            audit['format_controls_removed']=audit.get('format_controls_removed',0)+1
            continue
        if (0xFB50 <= n <= 0xFDFF or 0xFE70 <= n <= 0xFEFC) and c not in _KEPT:
            value=ud.normalize('NFKC',c)
            if 0xFC5E <= n <= 0xFC63 or 0xFCF2 <= n <= 0xFCF4 or 0xFE70 <= n <= 0xFE7F:
                value=value.lstrip(' ـ')
            if n in (0xFEEB,0xFEEC):
                audit['initial_heh_folded']=audit.get('initial_heh_folded',0)+1
            c=value
        folded.append(c)
    text=''.join(folded).replace('ک','ك').replace('ھ','ه')
    # The following base letter establishes initial/medial position; marks do not.
    text=re.sub('ی(?=[\u064b-\u065f]*[\u0621-\u063a\u0641-\u064a\u06cc])','ي',text)
    result=[]
    for c in text:
        if '\u0660' <= c <= '\u0669' or '\u06f0' <= c <= '\u06f9':
            c=str(ud.digit(c)); audit['digits_folded']=audit.get('digits_folded',0)+1
        if c.isspace(): c=' '
        result.append(c)
    text=''.join(result)
    # Keep marked kashida and the abbreviation heh-tatweel.
    pattern=r'([\u0621-\u063a\u0641-\u064a])(?:ـ(?: +(?=ـ))?)+(?=[\u0621-\u063a\u0641-\u064a])'
    text,count=re.subn(pattern,r'\1',text)
    audit['decorative_tatweel_runs_removed']=audit.get('decorative_tatweel_runs_removed',0)+count
    for c in set(text):
        if ud.category(c)=='Lo' and ('ARABIC' in ud.name(c,'')) and not _arabic(c) and c not in extra_letters and c not in _KEPT and c != 'ـ':
            issues.append({'kind':'lookalike_requires_render_decision','text':c})
    return ud.normalize('NFC',re.sub(' +',' ',text).strip())


def trace_glyphs(span):
    result=[]
    for index,(code,gid,origin,box) in enumerate(span.get('chars',())):
        char=chr(code) if 0 <= code <= 0x10ffff else '\ufffd'
        if gid == -1 and result:
            result[-1]['text']+=char
            result[-1]['stored_text']+=char
            result[-1]['continuations']=result[-1].get('continuations',0)+1
            continue
        result.append(dict(text=char,gid=gid,x0=float(box[0]),x1=float(box[2]),
            top=float(box[1]),bottom=float(box[3]),baseline=float(origin[1]),
            stored_text=char,origin_x=float(origin[0]),size=float(span.get('size',0)),font=span.get('font',''),
            order=(span.get('seqno',0),span.get('_span_index',0),index),advance=max(0,float(box[2]-box[0])),
            seqno=span.get('seqno',0),span_type=span.get('type',0),opacity=span.get('opacity',1),
            color=span.get('color'),direction=span.get('dir',(1,0))))
    return result


def deduplicate(glyphs,audit):
    result=[]; previous=defaultdict(list)
    for g in glyphs:
        key=(g['font'],round(g['size'],4),g['gid'],g['text'])
        duplicate=None
        if g['text'] and not g['text'].isspace():
            for p in reversed(previous[key]):
                dx=abs(g.get('origin_x',g['x0'])-p.get('origin_x',p['x0']))
                dy=abs(g['baseline']-p['baseline'])
                advance=min(g.get('advance',0),p.get('advance',0))
                if (advance>0 and dy<max(.1,g['size']*.03) and dx<advance*.25) or (advance==0 and dx<.05 and dy<.05):
                    duplicate=p
                    if {p.get('span_type'),g.get('span_type')}=={0,1} and abs(p.get('seqno',0)-g.get('seqno',0))==1:
                        p['bold_cue']='fill-and-stroke'
                        audit['fill_stroke_pairs_merged']=audit.get('fill_stroke_pairs_merged',0)+1
                    break
                elif dy<.1 and dx<max(1,g['size']*.1):
                    audit.setdefault('near_duplicates_kept',[]).append({'font':g['font'],'gid':g['gid'],'order':g['order'],'dx':dx,'dy':dy})
        if duplicate:
            duplicate['bold']=True
            audit['duplicates_removed']=audit.get('duplicates_removed',0)+1
            audit.setdefault('duplicate_locations',[]).append({'font':g['font'],'gid':g['gid'],'order':g['order'],'x':g['x0'],'y':g['baseline']})
        else:
            result.append(g); previous[key].append(g)
    return result


def _order_line(glyphs, issues, inherited_rtl=False):
    rtl=any(ud.bidirectional(c) in ('R','AL') for g in glyphs for c in g['text'])
    if inherited_rtl and not any(ud.bidirectional(c)=='L' for g in glyphs for c in g['text']): rtl=True
    ordered=sorted(glyphs,key=lambda g:g['x0'],reverse=rtl)
    # Word can start text-show commands with a squeezed space over a glyph
    # in the final word. That word may continue in another command, so the
    # boundary must be resolved across commands, never at the run's first x.
    stream=sorted(glyphs,key=lambda g:g['order'])
    leading=[]
    seen_nonspace=set()
    for g in stream:
        run=g.get('seqno',0)
        if g['text'].isspace():
            if run not in seen_nonspace:
                run_bases=[h for h in stream if h.get('seqno',0)==run and not h['text'].isspace()]
                if run_bases:
                    first=run_bases[0]
                    if any(_arabic(c) for c in first['text']) and min(g['x1'],first['x1'])-max(g['x0'],first['x0'])>.15: leading.append(g)
        else: seen_nonspace.add(run)
    stable=[g for g in ordered if g['text'].isspace() and all(g is not h for h in leading)]
    for space in leading:
        candidates=[g for g in stable if g['x1']<=space['x1']]
        if candidates:
            boundary=max(candidates,key=lambda g:g['x1'])
            space['_reading_x']=boundary['x0']
        else:
            space['_reading_x']=min(g['x0'] for g in glyphs)-.001
    ordered=sorted(glyphs,key=lambda g:g.get('_reading_x',g['x0']),reverse=rtl)
    if not rtl: return ordered
    # Resolve weak and neutral bidi classes over glyph tokens. Each glyph stays atomic.
    classes=[]
    for g in ordered:
        values=[ud.bidirectional(c) for c in g['text'] if not ud.combining(c)]
        classes.append(next((v for v in values if v in ('AL','R','L','EN','AN')),values[0] if values else 'NSM'))
    for i,c in enumerate(classes):
        if c=='EN':
            strong=next((v for v in reversed(classes[:i]) if v in ('L','AL','R')),'AL')
            classes[i]='L' if strong=='L' else 'AN' if strong=='AL' else 'EN'
    # Single common numeric separators and ES/ET in contiguous numeric groups.
    for i in range(1,len(classes)-1):
        if classes[i] in ('CS','ES','ET') and classes[i-1] in ('AN','EN') and classes[i+1]==classes[i-1]: classes[i]=classes[i-1]
    # Neutrals between L characters are part of Latin islands; spaces and slash
    # within date strings retain their printed relative positions.
    for i,c in enumerate(list(classes)):
        if c in ('WS','ON','CS','ES','ET','BN'):
            left=next((v for v in reversed(classes[:i]) if v in ('L','R','AL','AN','EN')),None)
            right=next((v for v in classes[i+1:] if v in ('L','R','AL','AN','EN')),None)
            if left==right=='L': classes[i]='L'
            elif left in ('L','AN','EN') and right in ('L','AN','EN') and 'L' in (left,right): classes[i]='L'
    result=[]; i=0
    while i<len(ordered):
        if classes[i] in ('L','AN','EN'):
            j=i+1
            while j<len(ordered) and classes[j] in ('L','AN','EN'): j+=1
            result.extend(reversed(ordered[i:j])); i=j
        else: result.append(ordered[i]); i+=1
    return result


def build_lines(glyphs,audit,issues,settings):
    bases=[]; marks=[]
    for original in glyphs:
        g=dict(original)
        raw=g['text']
        if any(c in 'ﯨﯩ' for c in raw):
            issues.append({'kind':'initial_medial_alef_maksura_requires_render','font':g['font'],'gid':g['gid'],'text':raw})
        g['joining_forms']=[ud.name(c,'').rsplit(' ',2)[-2:] for c in raw if ' FORM' in ud.name(c,'')]
        g['text']=normalize(raw,issues,audit,settings.get('extra_letters','')) if not raw.isspace() else ' '
        if g.get('preserve_mark_kashida') and _mark(g['text']):
            if g.get('advance',0)>0: g['text']='ـ'+g['text']
            else: issues.append({'kind':'mark-carrier-without-positive-advance','font':g['font'],'gid':g['gid'],'text':raw})
        bracket_mode=settings.get('brackets',{}).get(g['font'],settings.get('brackets',{}).get(g['font'].split('+')[-1]))
        if any(ud.mirrored(c) for c in g['text']):
            if bracket_mode=='visual':
                mirror=str.maketrans('()[]{}<>«»‹›',' )(][}{><»«›‹'.replace(' ',''))
                g['text']=g['text'].translate(mirror)
            elif bracket_mode!='logical':
                issues.append({'kind':'bracket_font_requires_render_decision','font':g['font'],'gid':g['gid'],'text':g['text']})
        if not g['text']: continue
        (marks if _mark(g['text']) else bases).append(g)
    groups=[]
    for g in sorted(bases,key=lambda g:(g['baseline'],-g['x0'])):
        candidates=[line for line in groups if abs(line[0]['baseline']-g['baseline'])<=(.85 if any(ud.bidirectional(c)=='L' for c in g['text']) and any(ud.bidirectional(c)=='L' for h in line for c in h['text']) else max(.8,g['size']*.13)) and .8<=g['size']/max(line[0]['size'],.001)<=1.25]
        if candidates: min(candidates,key=lambda line:abs(line[0]['baseline']-g['baseline'])).append(g)
        else: groups.append([g])
    # Superscript citation clusters use a smaller font and a raised baseline.
    # Only compact digit/bracket groups qualify, never a complete small line.
    for small in list(groups):
        token=''.join(g['text'] for g in small).strip()
        if not token or len(token)>12 or not all(c.isdigit() or c in '()[] .-' for c in token): continue
        targets=[line for line in groups if line is not small and line[0]['size']>small[0]['size']/ .8 and abs(line[0]['baseline']-small[0]['baseline'])<line[0]['size']*.6 and min(g['x0'] for g in line)-line[0]['size']<=min(g['x0'] for g in small)<=max(g['x1'] for g in line)+line[0]['size']]
        if targets:
            target=min(targets,key=lambda line:abs(line[0]['baseline']-small[0]['baseline']))
            for g in small: g['raised']=True
            target.extend(small); groups.remove(small)
            audit['raised_groups_attached']=audit.get('raised_groups_attached',0)+1
    policies={}
    for font in {g['font'] for g in marks}:
        counts=Counter()
        for mark in [g for g in marks if g['font']==font]:
            neighbours=[g for g in bases if g['font']==font and g.get('seqno')==mark.get('seqno') and
                        not g['text'].isspace() and abs(g['baseline']-mark['baseline'])<g['size']]
            earlier=sorted((g for g in neighbours if g['order']<mark['order']),key=lambda g:g['order'])
            later=sorted((g for g in neighbours if g['order']>mark['order']),key=lambda g:g['order'])
            near=([earlier[-1]] if earlier else [])+([later[0]] if later else [])
            if near:
                winner=min(near,key=lambda g:abs((g['x0']+g['x1'])/2-(mark['x0']+mark['x1'])/2))
                counts['after' if winner['order']<mark['order'] else 'before']+=1
        policies[font]=counts.most_common(1)[0][0] if counts and sum(counts.values())>=3 and counts.most_common(1)[0][1]/sum(counts.values())>=.8 else 'geometry'
    stream_groups=defaultdict(list)
    for base in bases:
        if any(ud.bidirectional(c)=='AL' for c in base['text']): stream_groups[(base['font'],base.get('seqno'))].append(base)
    flow=defaultdict(Counter)
    for (font,_),members in stream_groups.items():
        ordered_members=sorted(members,key=lambda g:g['order'])
        for one,two in zip(ordered_members,ordered_members[1:]):
            distance=two['x0']-one['x0']
            if abs(one['baseline']-two['baseline'])<1 and .05<abs(distance)<2*max(one['size'],two['size']):
                flow[font]['after' if distance<0 else 'before']+=1
    for font,tally in flow.items():
        if sum(tally.values())>=3 and tally.most_common(1)[0][1]/sum(tally.values())>=.9:
            policies[font]=tally.most_common(1)[0][0]
    policies.update(settings.get('mark_order',{}))
    audit.setdefault('mark_order_calibrations',[]).append(policies)
    for mark in marks:
        candidates=[]
        mx=(mark['x0']+mark['x1'])/2
        for line in groups:
            for base in line:
                if any(ud.category(c).startswith('L') for c in base['text']) and base['x0']-.1*base['size']<=mx<=base['x1']+.1*base['size'] and base['top']-.4*base['size']<=mark['baseline']<=base['bottom']+.4*base['size']:
                    candidates.append((line,base))
        if not candidates:
            issues.append({'kind':'unattached_mark','mark':mark}); continue
        direction=policies.get(mark['font'],'geometry')
        preferred=[p for p in candidates if (p[1]['order']>mark['order'] if direction=='before' else p[1]['order']<mark['order'])] if direction!='geometry' else []
        selected=(min(preferred,key=lambda p:p[1]['order']) if direction=='before' else max(preferred,key=lambda p:p[1]['order'])) if preferred else min(candidates,key=lambda p:abs((p[1]['x0']+p[1]['x1'])/2-mx))
        base=selected[1]
        if len({id(p[0]) for p in candidates})>1:
            issues.append({'kind':'ambiguous_mark_line','mark':mark})
        chars=list(base['text']); components=[i for i,c in enumerate(chars) if not ud.combining(c)]
        if len(components)>1:
            offset=min(len(components)-1,max(0,int((base['x1']-mx)/max(base['x1']-base['x0'],.001)*len(components))))
            target=components[offset]
            issues.append({'kind':'ligature_mark_requires_visual_check','font':base['font'],'gid':base['gid'],'order':base['order']})
        else: target=0
        chars.insert(target+1,mark['text']); base['text']=ud.normalize('NFC',''.join(chars))
        audit['marks_attached']=audit.get('marks_attached',0)+1
    lines=[]
    inherited_rtl=False
    fonts_with_spaces={g['font'] for g in bases if g['text'].isspace()}
    for group in sorted(groups,key=lambda line:(line[0]['baseline'],-max(g['x1'] for g in line))):
        if all(g['text'].isspace() for g in group):
            audit['space_only_lines_removed']=audit.get('space_only_lines_removed',0)+1; continue
        ordered=_order_line(group,issues,inherited_rtl); parts=[]
        for i,g in enumerate(ordered):
            if i and g['font'] not in fonts_with_spaces:
                prev=ordered[i-1]; gap=max(g['x0']-prev['x1'],prev['x0']-g['x1'])
                if gap>=settings.get('gap_em',.18)*g['size']:
                    parts.append(' ')
                    audit['geometric_spaces']=audit.get('geometric_spaces',0)+1
            parts.append(g['text'])
        text=normalize(''.join(parts),issues,audit,settings.get('extra_letters',''))
        strong=next((ud.bidirectional(c) for c in text if ud.bidirectional(c) in ('R','AL','L')),None)
        if strong: inherited_rtl=strong!='L'
        dominant=Counter(g['font'].split('+')[-1] for g in group).most_common(1)[0][0]
        size=Counter(round(g['size'],3) for g in group).most_common(1)[0][0]
        letters=[g for g in group if any(ud.category(c).startswith('L') for c in g['text'])]
        bold_share=sum(bool(g.get('bold') or 'bold' in g['font'].lower()) for g in letters)/max(len(letters),1)
        lines.append(dict(text=text,x0=min(g['x0'] for g in group),x1=max(g['x1'] for g in group),top=min(g['top'] for g in group),bottom=max(g['bottom'] for g in group),baseline=sum(g['baseline'] for g in group)/len(group),size=size,font=dominant,bold=bold_share>=.9,glyphs=ordered))
        if any(ud.bidirectional(c) in ('EN','AN','L') for c in text):
            issues.append({'kind':'ltr_island_requires_visual_check','text':text,'baseline':lines[-1]['baseline']})
    for i in range(len(lines)-1):
        a,b=lines[i:i+2]
        a_right=max(g['x1'] for g in a['glyphs'] if g['text'].strip())
        b_left=min(g['x0'] for g in b['glyphs'] if g['text'].strip())
        if abs(a['baseline']-b['baseline'])<=min(a['size'],b['size'])*.1 and a_right<b_left:
            lines[i:i+2]=[b,a]
    return lines


def cell_text(glyphs):
    """Read a region independently of the pdfplumber and layout readers."""
    return normalize(''.join(g['text'] for g in _order_line(glyphs,[])),[],{})


def _font_maps(doc,page,audit):
    result={};canonical={}
    for item in page.get_fonts(full=True):
        xref,ext,kind,name=item[:4]
        key=name
        canonical[name]=name
        descendants=doc.xref_get_key(xref,'DescendantFonts')
        refs=re.findall(r'(\d+)\s+\d+\s+R',descendants[1]) if descendants[0]=='array' else []
        if refs:
            descendant=doc.xref_get_key(int(refs[0]),'BaseFont')
            if descendant[0]=='name': canonical[descendant[1].lstrip('/')]=name
        if key in result: continue
        try:
            blob=doc.extract_font(xref)[3]
            if not blob: raise ValueError('No embedded font program')
            font=TTFont(BytesIO(blob)); order=font.getGlyphOrder(); byname=defaultdict(list)
            for code,gname in (font.getBestCmap() or {}).items(): byname[gname].append(chr(code))
            result[key]={gid:byname.get(gname,[]) for gid,gname in enumerate(order)}
            font.close()
        except Exception as exc:
            audit.setdefault('font_cmap_unavailable',[]).append({'font':name,'xref':xref,'reason':str(exc)})
            result[key]={}
    return result,canonical


def _covered_span_evidence(doc,page,span,drawings):
    """Require a later opaque rectangular fill plus unchanged redacted render."""
    box=pymupdf.Rect(span.get('bbox',(0,0,0,0)))
    if box.is_empty or page.rotation: return None
    blockers=[d for d in drawings if d.get('seqno',-1)>span.get('seqno',0)
              and d.get('fill_opacity',0)==1 and d.get('fill') is not None
              and len(d.get('items',[]))==1 and d['items'][0][0]=='re'
              and pymupdf.Rect(d['items'][0][1]).contains(box)]
    color=span.get('color',())
    white=bool(isinstance(color,(list,tuple)) and color and all(v>=.999 for v in color))
    if not blockers and not white: return None
    clip=box+(-1,-1,1,1)
    matrix=pymupdf.Matrix(300/72,300/72)
    before=page.get_pixmap(matrix=matrix,clip=clip,alpha=False)
    with pymupdf.open() as copy:
        copy.insert_pdf(doc,from_page=page.number,to_page=page.number)
        check=copy[0]
        check.add_redact_annot(box,fill=None,cross_out=False)
        check.apply_redactions(images=0,graphics=0,text=0)
        after=check.get_pixmap(matrix=matrix,clip=clip,alpha=False)
    if (before.width,before.height,before.n)!=(after.width,after.height,after.n): return None
    differences=sum(a!=b for a,b in zip(before.samples,after.samples))
    if differences: return None
    return {'reason':'later opaque rectangle fully covers span' if blockers else 'white text has no visible contribution',
            'covering_seqno':min((d['seqno'] for d in blockers),default=None),
            'render_scale':300/72,'render_dpi':300,'render_clip':list(clip),'different_sample_bytes':differences,
            'redaction_images':0,'redaction_graphics':0,'redaction_text':0}


def read_pdf(path: Path, decisions: dict | None=None)->dict:
    old=pymupdf.TOOLS.set_subset_fontnames()
    pymupdf.TOOLS.set_subset_fontnames(True)
    try: return _read_pdf(path,decisions)
    finally: pymupdf.TOOLS.set_subset_fontnames(bool(old))


def _read_pdf(path: Path, decisions: dict | None=None)->dict:
    decisions=decisions or {}; settings=decisions.get('settings',{})
    base_decisions=decisions
    audit={'engine':'PyMuPDF get_texttrace','engine_version':pymupdf.VersionBind,'coordinate_frame':'unrotated page coordinates','duplicates_removed':0,'repairs':[],'glyph_classes':[],'hidden_spans':[],'marks_visually_checked':0,'visual_approval_claimed':False}
    issues=[]; pages=[]; audited=set()
    with pymupdf.open(path) as doc:
        if doc.needs_pass: raise ValueError('PDF requires a password')
        for number,page in enumerate(doc,1):
            overrides=base_decisions.get('settings',{}).get('pages',{}).get(str(number),base_decisions.get('settings',{}).get('pages',{}).get(number,{}))
            decisions={**base_decisions,**overrides.get('glyph_decisions',{})}
            settings={**base_decisions.get('settings',{}),**{k:v for k,v in overrides.items() if k!='glyph_decisions'}}
            if settings.get('force_ocr'):
                pages.append(dict(number=number,width=page.cropbox.width,height=page.cropbox.height,rotation=page.rotation,coordinate_frame='unrotated crop box',lines=[],forced_ocr=True))
                audit.setdefault('forced_ocr_pages',[]).append(number)
                continue
            maps,canonical=_font_maps(doc,page,audit); glyphs=[]
            drawings=page.get_drawings()
            for span_index,span in enumerate(page.get_texttrace()):
                span['render_font']=span['font'];span['font']=canonical.get(span['font'],span['font'])
                span['_span_index']=span_index
                sg=trace_glyphs(span)
                covered=_covered_span_evidence(doc,page,span,drawings) if any(g['text'].strip() for g in sg) else None
                if span.get('type')==3 or span.get('opacity',1)==0 or covered:
                    audit['hidden_spans'].append({'page':number,'seqno':span.get('seqno'),'type':span.get('type'),'opacity':span.get('opacity'),'bbox':span.get('bbox'),'text':''.join(g['text'] for g in sg),'glyphs':sg,'occlusion_evidence':covered})
                    continue
                if span.get('dir',(1,0))!=(1,0):
                    issues.append({'kind':'nonhorizontal_text','page':number,'seqno':span.get('seqno'),'direction':span.get('dir')})
                for g in sg:
                    font=g['font'].split('+')[-1]; chars=maps.get(g['font'],maps.get(font,{})).get(g['gid'],[]); key=f"{g['font']}:{g['gid']}"
                    decision=decisions.get(key,decisions.get(f"{font}:{g['gid']}",decisions.get(font,{}).get(str(g['gid'])) if isinstance(decisions.get(font),dict) else None))
                    old=g['text']; replacement=None; evidence=None
                    if decision is not None:
                        replacement=decision.get('text') if isinstance(decision,dict) else decision
                        evidence=decision.get('evidence','recorded decision') if isinstance(decision,dict) else 'recorded decision'
                    elif old==' ' and chars and ' ' not in chars and '\u00a0' not in chars:
                        candidates=[c for c in chars if _mark(c) or 0xFC5E<=ord(c)<=0xFC63 or 0xFCF2<=ord(c)<=0xFCF4 or 0xFE70<=ord(c)<=0xFE7F]
                        if candidates:
                            replacement=sorted(candidates,key=lambda c:(not _mark(c),ord(c)))[0]; evidence='embedded font cmap'
                        else: issues.append({'kind':'space_mapped_nonspace_requires_render','page':number,'font':g['font'],'gid':g['gid'],'cmap':chars,'order':g['order']})
                    elif old==' ' and not chars:
                        issues.append({'kind':'possible_joining_connector_requires_render','page':number,'font':g['font'],'gid':g['gid'],'order':g['order']})
                    if replacement is not None:
                        g['text']=replacement
                        if isinstance(decision,dict) and decision.get('draws_kashida'):
                            g['preserve_mark_kashida']=True
                        if old!=replacement: audit['repairs'].append({'page':number,'font':g['font'],'gid':g['gid'],'old':old,'new':replacement,'evidence':evidence,'order':g['order']})
                    if key not in audited:
                        audited.add(key)
                        classification='same' if old in chars else 'NFKC-equivalent' if any(ud.normalize('NFKC',old)==ud.normalize('NFKC',c) for c in chars) else 'space-mapped' if old==' ' else 'empty-cmap' if not chars else 'different'
                        audit['glyph_classes'].append({'font':g['font'],'gid':g['gid'],'text':old,'cmap':chars,'classification':classification})
                        if classification in ('different','empty-cmap'):
                            issues.append({'kind':'glyph_mapping_requires_atlas_review','page':number,'font':g['font'],'gid':g['gid'],'text':old,'cmap':chars})
                    if len(g['text'])>1 and any(ud.category(c).startswith('L') for c in g['text']) and ud.combining(g['text'][-1]):
                        issues.append({'kind':'short_ligature_requires_render','page':number,'font':g['font'],'gid':g['gid'],'text':g['text']})
                    glyphs.append(g)
            if page.rotation: issues.append({'kind':'rotated_page','page':number,'rotation':page.rotation,'coordinate_frame':'unrotated'})
            if list(page.annots() or []): issues.append({'kind':'annotations_present','page':number})
            if list(page.widgets() or []): issues.append({'kind':'form_values_present','page':number})
            start=len(issues)
            duplicate_start=len(audit.get('duplicate_locations',[]))
            kept_glyphs=deduplicate(glyphs,audit)
            for duplicate in audit.get('duplicate_locations',[])[duplicate_start:]: duplicate['page']=number
            lines=build_lines(kept_glyphs,audit,issues,settings)
            for line in lines: line['reader_engine']='second';line['logical_glyphs']=line['glyphs']
            for issue in issues[start:]: issue.setdefault('page',number)
            if not lines: issues.append({'kind':'no_visible_text_requires_ocr','page':number})
            shadow_groups=[]
            for hidden_span in [h for h in audit['hidden_spans'] if h['page']==number]:
                for glyph in hidden_span['glyphs']:
                    group=next((g for g in shadow_groups if abs(g[0]['baseline']-glyph['baseline'])<.8),None)
                    if group is None: shadow_groups.append([glyph])
                    else: group.append(glyph)
            for group in shadow_groups:
                ordered=_order_line(group,[])
                text=normalize(''.join(g['text'] for g in ordered),[],{},settings.get('extra_letters',''))
                if text:
                    lines.append(dict(text=text,x0=min(g['x0'] for g in group),x1=max(g['x1'] for g in group),
                                      top=min(g['top'] for g in group),bottom=max(g['bottom'] for g in group),
                                      baseline=group[0]['baseline'],size=group[0]['size'],font=group[0]['font'],
                                      bold=False,hidden=True,glyphs=ordered))
            lines.sort(key=lambda line:(line['baseline'],not line.get('hidden'),-line['x1']))
            for i in range(len(lines)-1):
                first,last=lines[i:i+2]
                first_right=max(g['x1'] for g in first['glyphs'] if g['text'].strip())
                last_left=min(g['x0'] for g in last['glyphs'] if g['text'].strip())
                if abs(first['baseline']-last['baseline'])<=.1*min(first['size'],last['size']) and first_right<last_left:
                    lines[i:i+2]=[last,first]
            pages.append(dict(number=number,width=page.cropbox.width,height=page.cropbox.height,rotation=page.rotation,coordinate_frame='unrotated crop box',lines=lines))
    audit['visible_lines']=sum(len(p['lines']) for p in pages)
    audit['marks_visual_check_share']=0
    audit['marks_unattached']=sum(i['kind']=='unattached_mark' for i in issues)
    audit['hidden_span_count']=len(audit['hidden_spans'])
    if audit.get('geometric_spaces') and 'gap_em' not in settings: issues.append({'kind':'word_gap_threshold_requires_calibration','gap_em':.18})
    return {'pages':pages,'audit':audit,'issues':issues}
