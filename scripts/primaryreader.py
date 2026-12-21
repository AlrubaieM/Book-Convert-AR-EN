"""pdfplumber glyph-geometry reader; never reverses a Unicode string."""
from __future__ import annotations

from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
import re
import math
import unicodedata as ud

from fontTools.ttLib import TTFont, TTLibError
import pdfplumber
import pdfplumber.page
from pdfminer.layout import LTChar
from pdfminer.pdffont import PDFCIDFont
import pymupdf

try:
    from .paintcoverage import disconnected_stroke_boxes
except ImportError:
    from paintcoverage import disconnected_stroke_boxes

DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
CONTROLS = re.compile('[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]')


def fold(text):
    result = ''
    for c in text:
        cp = ord(c)
        if (0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFC) and not (0xFDF0 <= cp <= 0xFDFC and cp != 0xFDF2):
            value = ud.normalize('NFKC', c)
            if cp in range(0xFC5E, 0xFC64) or cp in range(0xFCF2, 0xFCF5) or cp in range(0xFE70, 0xFE80):
                value = value.lstrip(' ـ')
            result += value
        else:
            result += c
    return result


def normalize(text):
    text = CONTROLS.sub('', fold(text)).translate(DIGITS).replace('ک', 'ك').replace('ھ', 'ه')
    chars=list(text)
    for i,c in enumerate(chars):
        if c!='ی': continue
        following=next((v for v in chars[i+1:] if not ud.category(v).startswith('M')),None)
        if following and ud.category(following)=='Lo' and 'ARABIC' in ud.name(following,''):
            chars[i]='ي'
    text=''.join(chars)
    text = re.sub(r'(?<=[ء-غف-ي])ـ+(?=[ء-غف-ي])', '', text)
    return ud.normalize('NFC', re.sub(r'\s+', ' ', text).strip())


def letters_key(text):
    return ''.join(c for c in normalize(text) if ud.category(c)[0] in 'LN')


def logical_glyphs(glyphs, inherited_rtl=False, tokens=False):
    """Order atomic glyphs, resolving LTR islands from Unicode bidi classes."""
    ordered = sorted(glyphs, key=lambda g: (-g['x0'], g['order']))
    has_rtl = any(ud.bidirectional(c) in ('R', 'AL') for g in ordered for c in g['text'])
    has_latin = any(ud.bidirectional(c)=='L' for g in ordered for c in g['text'])
    if not has_rtl and not (inherited_rtl and not has_latin):
        result=sorted(glyphs,key=lambda g:(g['x0'],g['order']))
        return result if tokens else ''.join(g['text'] for g in result)
    classes = []
    for g in ordered:
        strong = [ud.bidirectional(c) for c in g['text'] if ud.bidirectional(c) in ('R', 'AL', 'L', 'EN', 'AN')]
        classes.append(strong[0] if strong else 'N')
    # A neutral inside an LTR run inherits that run; edge punctuation stays outside.
    for i, cls in enumerate(classes):
        if cls != 'N':
            continue
        left = next((classes[j] for j in range(i-1,-1,-1) if classes[j] != 'N'), None)
        right = next((classes[j] for j in range(i+1,len(classes)) if classes[j] != 'N'), None)
        adjacent = 0<i<len(classes)-1 and classes[i-1] in ('EN','AN') and classes[i+1]==classes[i-1]
        if left == right == 'L' or adjacent and all(ud.bidirectional(c) in ('CS','ES','ET') for c in ordered[i]['text']):
            classes[i] = left
    out = []
    i = 0
    while i < len(ordered):
        if classes[i] in ('L', 'EN', 'AN'):
            j = i + 1
            while j < len(ordered) and classes[j] in ('L','EN','AN'):
                j += 1
            out.extend(sorted(ordered[i:j], key=lambda g: (g['x0'], g['order'])))
            i = j
        else:
            out.append(ordered[i])
            i += 1
    return out if tokens else ''.join(g['text'] for g in out)


def g_separator(value):
    return bool(value) and all(ud.bidirectional(c) in ('CS','ES','ET','WS') for c in value)


def font_token(name):
    return re.sub(r'[\s_-]','',name).casefold()


def cell_text(glyphs):
    """Read a region with this engine's own atomic ordering and normalization."""
    return normalize(logical_glyphs(glyphs))


class GlyphAggregator(pdfplumber.page.PDFPageAggregatorWithMarkedContent):
    def render_string(self, *args, **kwargs):
        self.book_run = getattr(self, 'book_run', 0) + 1
        return super().render_string(*args, **kwargs)

    def render_char(self, matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate):
        advance = super().render_char(matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate)
        obj = self.cur_item._objs[-1]
        obj.book_cid = cid
        obj.book_identity = bool(getattr(font, 'cidcoding', '') == 'Adobe-Identity')
        obj.book_type0 = isinstance(font, PDFCIDFont)
        obj.book_run = self.book_run
        obj.book_group = getattr(self, 'book_group', 0)
        obj.book_size = abs(fontsize)*math.hypot(matrix[0],matrix[1])
        return advance


class GlyphInterpreter(pdfplumber.page.PDFPageInterpreter):
    def do_BT(self):
        self.device.book_group = getattr(self.device,'book_group',0)+1
        return super().do_BT()


def ltchars(obj):
    if isinstance(obj, LTChar):
        yield obj
    elif hasattr(obj, '_objs'):
        for child in obj._objs:
            yield from ltchars(child)


def coordinate_matrix(page, rendered_page):
    """Invert pdfminer's observed initial CTM, then enter MuPDF's crop frame."""
    x0,y0,x1,y1=page.page_obj.mediabox
    ctm={90:(0,-1,1,0,-y0,x1),180:(-1,0,0,-1,x1,y1),
         270:(0,1,-1,0,y1,-x0)}.get(page.rotation,(1,0,0,1,-x0,-y0))
    rotation=rendered_page.rotation
    try:
        if rotation: rendered_page.set_rotation(0)
        target=rendered_page.transformation_matrix
    finally:
        if rotation: rendered_page.set_rotation(rotation)
    return ~pymupdf.Matrix(*ctm)*target


def gsub_origins(font,cmap):
    """Trace reachable substitution inputs; reachability never selects wording."""
    order=font.getGlyphOrder()
    origins={order[gid]:{fold(c) for c in values} for gid,values in cmap.items()}
    edges=[]
    def visit(sub):
        if hasattr(sub,'ExtSubTable'): visit(sub.ExtSubTable);return
        for first,values in getattr(sub,'mapping',{}).items():
            for value in values if isinstance(values,list) else [values]: edges.append(([first],value))
        for first,values in getattr(sub,'alternates',{}).items():
            for value in values: edges.append(([first],value))
        for first,ligatures in getattr(sub,'ligatures',{}).items():
            for ligature in ligatures: edges.append(([first]+ligature.Component,ligature.LigGlyph))
        if hasattr(sub,'Substitute') and hasattr(sub,'Coverage'):
            for first,value in zip(sub.Coverage.glyphs,sub.Substitute): edges.append(([first],value))
    if 'GSUB' not in font or not font['GSUB'].table.LookupList: return {}
    for lookup in font['GSUB'].table.LookupList.Lookup:
        for sub in lookup.SubTable: visit(sub)
    from itertools import product,islice
    for _ in range(min(len(edges)+1,32)):
        changed=False
        for inputs,target in edges:
            if not all(source in origins for source in inputs): continue
            candidates={''.join(values) for values in islice(product(*(sorted(origins[source]) for source in inputs)),128)}
            # Bound pathological font graphs. Ambiguity stays a review issue.
            candidates={value for value in candidates if len(value)<=64}
            before=origins.get(target,set())
            origins[target]=set(sorted(before|candidates)[:128])
            changed|=origins[target]!=before
        if not changed: break
    targets={target for _,target in edges}
    return {order.index(name):sorted(values) for name,values in origins.items() if name in targets}


def font_maps(document,skip_pages=()):
    maps = {};cache={}
    for page in document:
        if page.number+1 in skip_pages: continue
        for xref, ext, kind, name, *_ in page.get_fonts(full=True):
            short = name.split('+')[-1]
            page_key=(page.number+1,name)
            if page_key in maps:
                first=maps[page_key]
                if first['xref']!=xref and xref not in {a['xref'] for a in first.get('alternates',[])}:
                    # two font resources share one name on this page (e.g. a Type0 and a simple
                    # «Times New Roman»): keep both and pick per glyph by font type
                    other=dict(cache[xref]) if xref in cache else _font_entry(document,xref,kind,name)
                    cache[xref]=dict(other)
                    alternates=first.get('alternates') or [dict(first)]
                    first['alternates']=alternates+[other]
                    first['ambiguous_resource']=True
                continue
            if xref not in cache: cache[xref]=_font_entry(document,xref,kind,name)
            maps[page_key]=dict(cache[xref])
    # a name used by both a Type0 and a simple font anywhere in the book: the Type0 one is «<name>#type0»
    # on every page, so its glyph readings never touch the other font
    kinds={}
    for entry in maps.values():
        for item in entry.get('alternates') or [entry]: kinds.setdefault(item['font_name'],set()).add(item['type0'])
    for entry in maps.values():
        for item in [entry]+list(entry.get('alternates') or []):
            if item['type0'] and len(kinds[item['font_name']])>1: item['identity']=item['font_name']+'#type0'
    return maps


def _font_entry(document,xref,kind,name):
    data = document.extract_font(xref)[3]
    entry = {'xref': xref, 'kind': kind, 'font_name':name,'cmap': {}, 'names': {}, 'gsub': {}}
    descendants=document.xref_get_key(xref,'DescendantFonts')
    references=re.findall(r'(\d+)\s+\d+\s+R',descendants[1]) if descendants[0]=='array' else []
    entry['type0']=kind=='Type0' or bool(references)
    if references:
        render_name=document.xref_get_key(int(references[0]),'BaseFont')
        if render_name[0]=='name': entry['render_font_name']=render_name[1].lstrip('/')
        mapping=document.xref_get_key(int(references[0]),'CIDToGIDMap')
        if mapping==('name','/Identity') or (mapping[0]=='null' and data and document.xref_get_key(int(references[0]),'Subtype')==('name','/CIDFontType2')): entry['cid_identity']=True
        elif mapping[0]=='xref':
            blob=document.xref_stream(int(mapping[1].split()[0]))
            if len(blob)%2==0: entry['cid_to_gid']={cid:int.from_bytes(blob[cid*2:cid*2+2],'big') for cid in range(len(blob)//2)}
    if data:
        try:
            font = TTFont(BytesIO(data))
            order = font.getGlyphOrder()
            entry['names'] = dict(enumerate(order))
            cid_names={int(name[3:]):gid for gid,name in enumerate(order) if re.fullmatch(r'cid[0-9]+',name)}
            if cid_names: entry.setdefault('cid_to_gid',cid_names)
            for table in font['cmap'].tables if 'cmap' in font else []:
                if not references and table.platformID==3 and table.platEncID==0:
                    # a symbolic simple font: character code c is drawn by the glyph at U+F000+c (or c)
                    for cp,glyphname in table.cmap.items():
                        entry.setdefault('code_to_gid',{})[cp-0xF000 if cp>=0xF000 else cp]=order.index(glyphname)
                if not table.isUnicode(): continue
                for cp,glyphname in table.cmap.items():
                    values=entry['cmap'].setdefault(order.index(glyphname),[])
                    if chr(cp) not in values: values.append(chr(cp))
            entry['gsub']=gsub_origins(font,entry['cmap'])
            font.close()
        except (ValueError, KeyError, AssertionError, TTLibError):
            entry['error'] = 'Embedded font cmap could not be interpreted'
    return entry


def read_pdf(path: Path, decisions=None):
    previous=pymupdf.TOOLS.set_subset_fontnames()
    try:
        pymupdf.TOOLS.set_subset_fontnames(True)
        return _read_pdf(path,decisions)
    finally:
        pymupdf.TOOLS.set_subset_fontnames(bool(previous))


def _read_pdf(path: Path, decisions=None):
    decisions = decisions or {}
    base_decisions=decisions
    pages, issues, repairs = [], [], []
    audit = Counter()
    document = pymupdf.open(path)
    if document.needs_pass:
        document.close()
        raise ValueError('Password-protected PDF requires supplied authorized password')
    forced={int(number) for number,settings in base_decisions.get('settings',{}).get('pages',{}).items() if settings.get('force_ocr')}
    maps = font_maps(document,forced)
    distinct = {}
    original = pdfplumber.page.PDFPageAggregatorWithMarkedContent
    original_interpreter = pdfplumber.page.PDFPageInterpreter
    pdfplumber.page.PDFPageAggregatorWithMarkedContent = GlyphAggregator
    pdfplumber.page.PDFPageInterpreter = GlyphInterpreter
    try:
        with pdfplumber.open(path) as pdf:
            for pn, page in enumerate(pdf.pages, 1):
                overrides=base_decisions.get('settings',{}).get('pages',{}).get(str(pn),base_decisions.get('settings',{}).get('pages',{}).get(pn,{}))
                decisions={**base_decisions,**overrides.get('glyph_decisions',{})}
                decisions['settings']={**base_decisions.get('settings',{}),**{k:v for k,v in overrides.items() if k!='glyph_decisions'}}
                if decisions['settings'].get('force_ocr'):
                    target=document[pn-1]
                    pages.append(dict(number=pn,width=target.cropbox.width,height=target.cropbox.height,rotation=target.rotation,coordinate_frame='unrotated crop box',lines=[],forced_ocr=True))
                    audit.setdefault('forced_ocr_pages',[]).append(pn)
                    continue
                chars = list(ltchars(page.layout))
                gs = []
                strikes = {}  # (font, gid, text, size) → glyphs drawn so far: finds a double strike at any distance
                rendered_page = document[pn-1]
                transform = coordinate_matrix(page,rendered_page)
                traces = rendered_page.get_texttrace()
                trace_index=defaultdict(list)
                for span in traces:
                    for char in span['chars']:
                        if char[1]>=0:
                            trace_index[(font_token(span['font']),round(char[2][0]*10),round(char[2][1]*10))].append((span,char))
                def match_trace(font,origin,raw,advance):
                    x,y=round(origin.x*10),round(origin.y*10)
                    matches=[]
                    for dx in (-1,0,1):
                        for dy in (-1,0,1):
                            for span,char in trace_index.get((font_token(font),x+dx,y+dy),[]):
                                if abs(char[2][0]-origin.x)<.05 and abs(char[2][1]-origin.y)<.1: matches.append((span,char))
                    textual=[pair for pair in matches if chr(pair[1][0])==raw[:1] or fold(raw).startswith(fold(chr(pair[1][0])))]
                    if not textual and not raw.isprintable():
                        # a glyph the text layer gives as a control code (a kashida filler drawn at the next
                        # letter's origin) is the trace glyph without a Unicode value, not that next letter
                        textual=[pair for pair in matches if pair[1][0]==0xFFFD]
                    candidates=textual or matches
                    if len({pair[1][1] for pair in candidates})==1: return candidates[0]
                    same_advance=[pair for pair in candidates if (abs(pair[1][3][2]-pair[1][3][0])<=.05)==(abs(advance)<=.05)]
                    if len({pair[1][1] for pair in same_advance})==1: return same_advance[0]
                    return None
                paints = [(drawing, disconnected_stroke_boxes(drawing))
                          for drawing in rendered_page.get_drawings()
                          if drawing.get('fill') is not None and drawing.get('fill_opacity', 1) >= .999]
                hidden = []
                hidden_glyphs=[]
                for index, (c, lt) in enumerate(zip(page.chars, chars, strict=True)):
                    gid = lt.book_cid
                    font = c['fontname'].split('+')[-1]
                    info = maps.get((pn,c['fontname']),maps.get((pn,font),{}))
                    if not info:
                        aliases=[value for (number,name),value in maps.items() if number==pn and font_token(name)==font_token(c['fontname'])]
                        if len(aliases)==1: info=aliases[0]
                    font=info.get('font_name',c['fontname']).split('+')[-1]
                    if info.get('alternates'):
                        matching=[alt for alt in info['alternates'] if alt.get('type0')==getattr(lt,'book_type0',None)]
                        if len(matching)>1 and all((alt['cmap'],alt['names'],alt.get('cid_to_gid'))==(matching[0]['cmap'],matching[0]['names'],matching[0].get('cid_to_gid')) for alt in matching): matching=matching[:1]
                        if len(matching)==1: info=matching[0]  # same-name resources told apart by font type
                    font_identity=info.get('identity',info.get('font_name',c['fontname']))
                    if info.get('ambiguous_resource') and not any(i.get('kind')=='font-resource-ambiguity' and i.get('page')==pn and i.get('font')==font for i in issues):
                        issues.append({'kind':'font-resource-ambiguity','page':pn,'font':font,'text':'Different font resources share the same name on one page; explicit resource disambiguation is required'})
                    raw = c['text']
                    origin=pymupdf.Point(c['matrix'][4],c['matrix'][5])*transform
                    box=pymupdf.Rect(c['x0'],c['y0'],c['x1'],c['y1'])*transform
                    trace_match=match_trace(info.get('render_font_name',info.get('font_name',c['fontname'])),origin,raw,float(c['adv'])*math.hypot(c['matrix'][0],c['matrix'][1]))
                    if trace_match is not None: gid=trace_match[1][1]
                    elif gid in info.get('code_to_gid',{}): gid=info['code_to_gid'][gid]
                    elif gid in info.get('cid_to_gid',{}): gid=info['cid_to_gid'][gid]
                    elif lt.book_identity and not info.get('cid_identity'):
                        raise ValueError(f'Unresolved font glyph identity on page {pn}, font {c["fontname"]}, CID {gid}; inspect its font resource or explicitly force OCR for this page')
                    options = info.get('cmap', {}).get(gid, []) if trace_match is not None or info.get('cid_identity') or gid in info.get('cid_to_gid',{}).values() else []
                    text = raw
                    classification = ('same' if raw in options else 'NFKC-equivalent' if any(fold(raw)==fold(v) for v in options)
                                      else 'GSUB-only' if fold(raw) in info.get('gsub',{}).get(gid,[])
                                      else 'different' if options else 'empty-cmap')
                    if info.get('error'):
                        classification='unavailable-cmap'
                        if not any(i.get('font')==font and i.get('gid')==gid for i in issues):
                            issues.append({'kind':'glyph_mapping_requires_atlas_review','font':font,'font_identity':font_identity,'gid':gid,'page':pn,'text':raw,'basis':info['error']})
                    # The embedded font's own cmap, where the ToUnicode map gives another Arabic letter or a
                    # space (a broken Word export): a candidate reading only, adopted by glyphvote when the
                    # book's OCR agrees (it never changes the text by itself).
                    cmap_reading = fold(options[0]) if len(options) == 1 else ''
                    font_reading = (cmap_reading if cmap_reading and fold(raw) != cmap_reading
                                    and re.fullmatch('[ء-يـ،ﻻﻼﻵ-ﻺٱ-ۓ]+', cmap_reading)
                                    else None)
                    if raw == ' ' and options and ' ' not in options:
                        candidate = fold(options[0])
                        text = candidate if candidate and all(ud.category(t) == 'Mn' for t in candidate) else ''
                        classification = 'space-mapped'
                    elif raw == ' ' and lt.book_identity and not options and info.get('cmap') and gid not in [n for n, vals in info['cmap'].items() if ' ' in vals]:
                        text = ''
                        classification = 'connector-candidate'
                    identity_key=f'{font_identity}:{gid}'
                    key = identity_key if identity_key in decisions else f'{font}:{gid}'
                    if key in decisions:
                        decision=decisions[key]
                        text = decision.get('text',raw) if isinstance(decision,dict) else decision
                    elif classification in ('different','empty-cmap','connector-candidate'):
                        if identity_key not in distinct: issues.append({'kind':'glyph_mapping_requires_atlas_review','font':font,'font_identity':font_identity,'gid':gid,'page':pn,'text':raw,'basis':classification})
                    if text != raw:
                        repairs.append({'page':pn,'glyph':index,'font':font,'gid':gid,'old':raw,'new':text,'basis':'embedded cmap' if key not in decisions else 'recorded decision'})
                    distinct.setdefault(identity_key, {'font':font,'font_identity':font_identity,'gid':gid,'text':raw,'cmap':options,'class':classification,'page':pn,'bbox':list(box)})
                    text = fold(text)
                    decision=decisions.get(key)
                    if isinstance(decision,dict) and decision.get('draws_kashida'):
                        advance=float(c['adv'])*math.hypot(c['matrix'][0],c['matrix'][1])
                        if advance>0 and text and all(ud.category(v)=='Mn' for v in text): text='ـ'+text
                        elif advance<=0: issues.append({'kind':'mark-carrier-without-positive-advance','page':pn,'font':font,'gid':gid,'text':raw})
                    if decisions.get('settings',{}).get('brackets',{}).get(font)=='visual':
                        from bidi.mirror import MIRRORED
                        text = ''.join(MIRRORED.get(v,v) if ud.mirrored(v) else v for v in text)
                    g = {'text':text,'raw':raw,'gid':gid,'x0':box.x0, 'x1':box.x1,
                         'top':box.y0, 'bottom':box.y1,
                         'baseline':origin.y,
                         'size':lt.book_size,'font':font,'order':index,'advance':float(c['adv'])*math.hypot(c['matrix'][0],c['matrix'][1]),
                         'bold':'bold' in font.lower(),'color':c.get('non_stroking_color'),'run':lt.book_run,'group':lt.book_group,
                         'joining_forms':[ud.name(v,'') for v in options]}
                    g['tag']=c.get('tag');g['mcid']=c.get('mcid')
                    g['font_identity']=font_identity
                    if font_reading and fold(text) != font_reading and key not in decisions:
                        g['font_reading']=font_reading
                    if text.strip():
                        match = trace_match
                        if match:
                            span,ch = match
                            rect = pymupdf.Rect(ch[3])
                            covered = next((drawing for drawing, strokes in paints
                                            if drawing['seqno'] > span['seqno'] and drawing['rect'].contains(rect)
                                            and (strokes is None or rect.is_empty
                                                 or any(stroke.intersects(rect) for stroke in strokes))), None)
                            color=span.get('color',())
                            white=bool(isinstance(color,(list,tuple)) and color and all(v>=.999 for v in color))
                            if span['type']==3 or span['opacity']==0 or covered or white:
                                # Confirm actual invisibility; colour alone is insufficient.
                                clone = pymupdf.open(stream=document.tobytes(),filetype='pdf')
                                candidate = clone[pn-1]
                                clip = (rect + (-2,-2,2,2)) & rendered_page.rect
                                before = rendered_page.get_pixmap(dpi=300,clip=clip,alpha=False).samples
                                candidate.add_redact_annot(rect,fill=False)
                                candidate.apply_redactions(images=0,graphics=0,text=0)
                                after = candidate.get_pixmap(dpi=300,clip=clip,alpha=False).samples
                                clone.close()
                                if before==after:
                                    hidden.append({'page':pn,'glyph':index,'text':raw,'font':font,'gid':gid,'bbox':list(rect),'basis':'text-only redaction unchanged at 300 DPI','different_bytes':0})
                                    hidden_glyphs.append({**g,'hidden':True})
                                    continue
                    # A fake-bold line is drawn twice; on long lines the second strike comes 80+ glyphs later,
                    # so the search has no window (an overprint at the same baseline and x is never real text).
                    strike_key=(font,gid,text,round(g['size'],2))
                    duplicate=None if not (text.strip() or g.get('font_reading')) else next((h for h in strikes.get(strike_key,()) if abs(h['size']-g['size'])<0.01 and abs(h['baseline']-g['baseline'])<max(0.1,g['size']*0.03) and abs(h['x0']-g['x0']) < (abs(g['advance'])*.25 if abs(g['advance'])>.05 else .05)),None)
                    if duplicate is not None:
                        duplicate['bold']=True;duplicate['bold_cue']='double-strike'
                        audit['duplicate_glyphs'] += 1
                        audit.setdefault('duplicate_locations',[]).append({'page':pn,'font':font,'gid':gid,'glyph':index,'text':text,'bbox':list(box),'size':g['size']})
                        continue
                    if key in decisions and not text:
                        # a recorded reading of '' drops the glyph (kashida filler, running header, ornament,
                        # Quran-font word whose verse is typed in the correction file): no gap is left for OCR
                        audit['glyphs_dropped_by_decision']=audit.get('glyphs_dropped_by_decision',0)+1
                        continue
                    gs.append(g)
                    strikes.setdefault(strike_key,[]).append(g)
                rows = []
                marks = []
                for g in gs:
                    if not g['text'] and not g.get('font_reading'):
                        continue  # (a letter the ToUnicode map gave as a space stays, empty, for glyphvote)
                    if g['text'] and all(ud.category(c) == 'Mn' for c in g['text']):
                        marks.append(g)
                        continue
                    compatible = [r for r in rows if abs(r['baseline']-g['baseline']) < max(.7, .06*g['size']) and .8 < r['size']/max(g['size'],.01) < 1.25]
                    if compatible:
                        compatible[-1]['glyphs'].append(g)
                    else:
                        rows.append({'baseline':g['baseline'],'size':g['size'],'glyphs':[g]})
                # Raised footnote runs join their body line by proximity, not vertical overlap.
                for row in list(rows):
                    if not any(g['text'].strip() for g in row['glyphs']):
                        audit['space_only_lines'] += 1
                        rows.remove(row)
                        continue
                    if any(re.search('[ء-ي]', g['text']) for g in row['glyphs']):
                        continue
                    neighbours = [r for r in rows if r is not row and r['size'] > row['size']*1.25 and 0 < r['baseline']-row['baseline'] < r['size']*.8]
                    if neighbours:
                        target = min(neighbours,key=lambda r:abs(r['baseline']-row['baseline']))
                        target['glyphs'].extend(row['glyphs'])
                        rows.remove(row)
                votes={}
                for mark in marks:
                    neighbours=[g for g in gs if g['font']==mark['font'] and g['group']==mark['group']
                                and any(ud.category(c).startswith('L') for c in g['text'])
                                and abs(g['baseline']-mark['baseline'])<g['size']]
                    previous=max((g for g in neighbours if g['order']<mark['order']),key=lambda g:g['order'],default=None)
                    following=min((g for g in neighbours if g['order']>mark['order']),key=lambda g:g['order'],default=None)
                    candidates=[g for g in (previous,following) if g is not None]
                    if candidates:
                        closest=min(candidates,key=lambda g:abs((g['x0']+g['x1'])/2-mark['x0']))
                        votes.setdefault(mark['font'],Counter())['after' if closest['order']<mark['order'] else 'before']+=1
                policies={font:(counts.most_common(1)[0][0] if sum(counts.values())>=3 and counts.most_common(1)[0][1]>=.8*sum(counts.values()) else 'geometry') for font,counts in votes.items()}
                streams={}
                for g in gs:
                    if any(ud.bidirectional(c)=='AL' for c in g['text']):
                        streams.setdefault((g['font'],g['group']),[]).append(g)
                directions={}
                for (font,_),stream in streams.items():
                    for a,b in zip(stream,stream[1:]):
                        dx=b['x0']-a['x0']
                        if abs(a['baseline']-b['baseline'])<1 and .05<abs(dx)<2*max(a['size'],b['size']):
                            directions.setdefault(font,Counter())['before' if dx>0 else 'after']+=1
                for font,counts in directions.items():
                    if sum(counts.values())>=3 and counts.most_common(1)[0][1]>=.9*sum(counts.values()):
                        policies[font]=counts.most_common(1)[0][0]
                policies.update(decisions.get('settings',{}).get('mark_order',{}))
                audit.setdefault('mark_order_calibration',[]).append({'page':pn,'policies':policies,'votes':{font:dict(value) for font,value in votes.items()}})
                for mark in marks:
                    following = [g for g in gs if mark['order'] < g['order'] <= mark['order']+3 and any(ud.category(c).startswith('L') for c in g['text'])]
                    candidates = [g for g in gs if any(ud.category(c).startswith('L') for c in g['text']) and g['x0']-.4*g['size'] <= mark['x0'] <= g['x1']+.4*g['size'] and abs(g['baseline']-mark['baseline']) <= .9*g['size']]
                    mode=policies.get(mark['font'],'geometry')
                    previous=[g for g in candidates if g['order']<mark['order'] and g['font']==mark['font']]
                    target=(next((g for g in following if g in candidates),None) if mode=='before' else
                            max(previous,key=lambda g:g['order'],default=None) if mode=='after' else None)
                    if target is None and candidates:
                        target = min(candidates,key=lambda g: abs((g['x0']+g['x1'])/2-mark['x0']) + abs(g['baseline']-mark['baseline']))
                    if target:
                        plain = target['text']
                        bases = [i for i,c in enumerate(plain) if ud.category(c).startswith('L')]
                        component = min(len(bases)-1,max(0,int((target['x1']-mark['x0'])/max(target['x1']-target['x0'],.01)*len(bases))))
                        position = bases[component]+1 if len(bases)>1 else len(plain)
                        target['text'] = plain[:position]+mark['text']+plain[position:]
                        target.setdefault('attached', []).append({'order':mark['order'],'x':mark['x0'],'top':mark['top'],'text':mark['text']})
                        audit['attached_marks'] += len(mark['text'])
                    else:
                        issues.append({'type':'mark','page':pn,'observed':mark['text'],'bbox':[mark['x0'],mark['top'],mark['x1'],mark['bottom']]})
                lines = []
                inherited_rtl = False
                for row in sorted(rows,key=lambda r:r['baseline']):
                    glyphs = row['glyphs']
                    # Fonts with real space glyphs preserve even overlapping word boundaries.
                    fonts_with_spaces = {g['font'] for g in gs if g['raw']==' ' and g['text']==' '}
                    ordered = sorted(glyphs,key=lambda g:-g['x0'])
                    # Some Word text objects lead with a squeezed boundary inside a word.
                    displaced = []
                    for group in {g['group'] for g in glyphs}:
                        stream = sorted([g for g in glyphs if g['group']==group],key=lambda g:g['order'])
                        first = next((g for g in stream if g['text'].strip()),None)
                        if first is None or not any(ud.bidirectional(c)=='AL' for c in first['text']):
                            continue
                        for g in stream:
                            if g is first:
                                break
                            if g['text']==' ' and min(g['x1'],first['x1'])-max(g['x0'],first['x0'])>.15:
                                displaced.append(g)
                    stable = [g for g in glyphs if g['text']==' ' and g not in displaced]
                    for g in displaced:
                        boundary = [h for h in stable if h['x1']<=g['x1']]
                        g['x0'] = max(boundary,key=lambda h:h['x1'])['x0'] if boundary else min(h['x0'] for h in glyphs)-.001
                    expanded = []
                    for i,g in enumerate(ordered):
                        if i and g['font'] not in fonts_with_spaces and ordered[i-1]['x0']-g['x1'] > .18*row['size']:
                            expanded.append({**g,'text':' ','x0':(ordered[i-1]['x0']+g['x1'])/2,'order':g['order']-.1})
                        expanded.append(g)
                    text = normalize(logical_glyphs(expanded,inherited_rtl))
                    strong = [ud.bidirectional(c) for c in text if ud.bidirectional(c) in ('R','AL','L')]
                    if strong: inherited_rtl=strong[0]!='L'
                    if not text:
                        audit['space_only_lines'] += 1
                        continue
                    sizes = Counter(round(g['size'],2) for g in glyphs if g['text'].strip())
                    font = Counter(g['font'] for g in glyphs).most_common(1)[0][0]
                    lines.append({'text':text,'x0':min(g['x0'] for g in glyphs),'x1':max(g['x1'] for g in glyphs),
                                  'top':min(g['top'] for g in glyphs),'bottom':max(g['bottom'] for g in glyphs),
                                  'baseline':row['baseline'],'size':sizes.most_common(1)[0][0],'font':font,
                                  'bold':sum(g['bold'] for g in glyphs)/len(glyphs)>.85,'glyphs':glyphs,'logical_glyphs':logical_glyphs(expanded,inherited_rtl,True),'reader_engine':'primary'})
                shadow_rows=[]
                for glyph in sorted(hidden_glyphs,key=lambda g:g['baseline']):
                    row=next((r for r in shadow_rows if abs(r[0]['baseline']-glyph['baseline'])<.7),None)
                    if row is None: shadow_rows.append([glyph])
                    else: row.append(glyph)
                for group in shadow_rows:
                    text=normalize(logical_glyphs(group))
                    if text:
                        lines.append({'text':text,'x0':min(g['x0'] for g in group),'x1':max(g['x1'] for g in group),
                                      'top':min(g['top'] for g in group),'bottom':max(g['bottom'] for g in group),
                                      'baseline':group[0]['baseline'],'size':group[0]['size'],'font':group[0]['font'],
                                      'bold':False,'hidden':True,'glyphs':group})
                lines.sort(key=lambda line:(line['baseline'],not line.get('hidden'),-line['x1']))
                for i in range(len(lines)-1):
                    left,right=lines[i:i+2]
                    if abs(left['baseline']-right['baseline'])<=min(left['size'],right['size'])*.1 and left['x1']<right['x0']:
                        lines[i:i+2]=[right,left]
                pages.append({'number':pn,'width':float(rendered_page.cropbox.width),'height':float(rendered_page.cropbox.height),'rotation':page.rotation,'coordinate_frame':'unrotated crop box','lines':lines})
                audit['glyph_records'] += len(chars)
                audit['hidden_glyphs'] += len(hidden)
                if hidden:
                    repairs.extend({**item,'old':item['text'],'new':''} for item in hidden)
    finally:
        pdfplumber.page.PDFPageAggregatorWithMarkedContent = original
        pdfplumber.page.PDFPageInterpreter = original_interpreter
        document.close()
    return {'pages':pages,'audit':dict(audit),'glyph_audit':list(distinct.values()),'repairs':repairs,'issues':issues}
