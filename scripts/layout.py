"""Local layout evidence enrichment, independent of either reader's text engine.

Digital source lines are retained unchanged. Tables, columns and image/OCR
regions are evidence for downstream assembly, with uncertainty kept explicit.
"""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import re
import unicodedata as ud

import pdfplumber
import pymupdf
from PIL import Image

try:
    from .ocr import ocr_page
except ImportError:
    from ocr import ocr_page


def _box(item):
    return pymupdf.Rect(item['x0'],item['top'],item['x1'],item['bottom'])


def storage_order(lines):
    ascending=descending=0
    for line in lines:
        if line.get('hidden'): continue
        glyphs=sorted((g for g in line.get('glyphs',[]) if any(ud.category(c).startswith('L') and ud.bidirectional(c) in ('AL','R') for c in g['text'])),key=lambda g:g.get('order',0))
        for a,b in zip(glyphs,glyphs[1:]):
            if a.get('run',a.get('seqno'))!=b.get('run',b.get('seqno')): continue
            delta=b['x0']-a['x0']
            ascending+=delta>.05;descending+=delta<-.05
    total=ascending+descending
    return {'class':'visual' if total>=3 and ascending/total>=.7 else 'text',
            'ascending_arabic_stream_pairs':ascending,'descending_arabic_stream_pairs':descending}


def _atomic_text(glyphs):
    """Keep ligatures atomic; sort geometry with LTR islands instead of string reversal."""
    rtl=any(ud.bidirectional(c) in ('AL','R') for g in glyphs for c in g['text'])
    if not rtl:
        return ''.join(g['text'] for g in sorted(glyphs,key=lambda g:g['x0'])).strip()
    ordered=sorted(glyphs,key=lambda g:-g['x0'])
    result=[]; island=[]
    def flush():
        if island:
            result.extend(g['text'] for g in sorted(island,key=lambda g:g['x0']))
            island.clear()
    for g in ordered:
        directions={ud.bidirectional(c) for c in g['text']}
        if directions & {'L','EN','AN'} and not directions & {'AL','R'}:
            island.append(g)
        elif island and g['text'].isspace():
            island.append(g)
        else:
            flush();result.append(g['text'])
    flush()
    return ''.join(result).strip()


def region_text(glyphs,line):
    if line.get('reader_engine')=='primary':
        try: from .primaryreader import cell_text
        except ImportError: from primaryreader import cell_text
        return cell_text(glyphs)
    if line.get('reader_engine')=='second':
        try: from .secondreader import cell_text
        except ImportError: from secondreader import cell_text
        return cell_text(glyphs)
    # Only manually supplied geometry uses this advisory fallback. Native PDF
    # readers identify themselves, so their cell readings remain independent.
    return ud.normalize('NFC',re.sub(r' +',' ',_atomic_text(glyphs)))


def _cell_text(cell,lines):
    rect=pymupdf.Rect(cell)
    content=[];indices=[];missing=[]
    for index,line in enumerate(lines):
        if line.get('hidden'): continue
        if not _box(line).intersects(rect): continue
        selected=[g for g in line.get('glyphs',[]) if
                  rect.x0<=(g['x0']+g['x1'])/2<rect.x1 and
                  rect.y0<=(g['top']+g['bottom'])/2<rect.y1]
        if selected:
            text=region_text(selected,line)
            if text:
                content.append((line.get('baseline',line['bottom']),text))
                indices.append(index)
        elif rect.contains(_box(line)) and line['text'].strip():
            missing.append(index)
    return '\n'.join(t for _,t in sorted(content)),indices,missing


def _tables(plumber_page,lines,issues,page_number,box_map=None):
    box_map=box_map or (lambda value:list(value))
    bounds=pymupdf.Rect(plumber_page.bbox)
    rejected=[]
    def keep(obj):
        kind=obj.get('object_type')
        if kind in ('curve','curve_edge'): return False
        if kind=='rect':
            box=_box(obj)
            if not bounds.contains(box) or box.width>=bounds.width*.95 and box.height>=bounds.height*.95:
                rejected.append(dict(bbox=list(box),reason='off-page or page-sized rectangle'))
                return False
        return True
    tables=[]
    for candidate in plumber_page.filter(keep).find_tables():
        original_box=pymupdf.Rect(candidate.bbox)
        box=pymupdf.Rect(box_map(candidate.bbox))
        rows=[];cells=[];source_lines=set();missing=[];merged=False
        for row in candidate.rows:
            values=[];metadata=[]
            for cell in reversed(row.cells):
                if cell is None:
                    values.append('');metadata.append(None);merged=True;continue
                transformed=box_map(cell)
                value,indices,unread=_cell_text(transformed,lines)
                values.append(value);metadata.append(dict(bbox=list(transformed),source_lines=indices,text=value))
                source_lines.update(indices);missing.extend(unread)
            rows.append(values);cells.append(metadata)
        if plumber_page.rotation:
            # Rotation exchanges grid axes. Regroup transformed cells into source rows.
            unique={tuple(round(v,3) for v in cell['bbox']):cell for row in cells for cell in row if cell}
            grouped={}
            for cell in unique.values():
                grouped.setdefault((round(cell['bbox'][1],2),round(cell['bbox'][3],2)),[]).append(cell)
            cells=[sorted(group,key=lambda c:-c['bbox'][0]) for _,group in sorted(grouped.items())]
            rows=[[cell['text'] for cell in row] for row in cells]
        if merged:
            unique={tuple(round(v,3) for v in cell['bbox']):cell for row in cells for cell in row if cell}
            xs=sorted({v for box in unique for v in (box[0],box[2])},reverse=True)
            ys=sorted({v for box in unique for v in (box[1],box[3])})
            normalized=[[None]*(len(xs)-1) for _ in range(len(ys)-1)]
            for box,cell in unique.items():
                left,top,right,bottom=box
                r=ys.index(top);c=xs.index(right)
                cell['rowspan']=ys.index(bottom)-r;cell['colspan']=xs.index(left)-c
                normalized[r][c]=cell
            cells=normalized
            rows=[[cell['text'] if cell else '' for cell in row] for row in cells]
        nonempty_rows=sum(sum(bool(c.strip()) for c in row)>=2 for row in rows)
        nonempty_columns=sum(sum(bool(row[c].strip()) for row in rows if c<len(row))>=2
                             for c in range(max((len(row) for row in rows),default=0)))
        if not bounds.contains(original_box) or nonempty_rows<2 or nonempty_columns<2:
            rejected.append(dict(bbox=list(box),reason='needs on-page 2x2 nonempty reader-glyph cells'))
            if missing:
                issues.append(dict(kind='table-cell-glyphs-missing',page=page_number,
                                   lines=sorted(set(missing)),bbox=list(box),status='open'))
            continue
        table=dict(bbox=list(box),rows=rows,cells=cells,source_lines=sorted(source_lines),
                   reading_order='rows top-to-bottom; cells right-to-left',merged_cells=merged)
        tables.append(table)
        issues.append(dict(kind='table-render-review',page=page_number,bbox=list(box),status='open'))
        if merged:
            issues.append(dict(kind='table-merged-cells-review',page=page_number,bbox=list(box),status='open'))
    return tables,rejected


def _table_coordinate_map(plumber_page,page):
    x0,y0,x1,y1=plumber_page.page_obj.mediabox
    initial={90:(0,-1,1,0,-y0,x1),180:(-1,0,0,-1,x1,y1),
             270:(0,1,-1,0,y1,-x0)}.get(plumber_page.rotation,(1,0,0,1,-x0,-y0))
    rotation=page.rotation
    try:
        if rotation: page.set_rotation(0)
        transform=~pymupdf.Matrix(*initial)*page.transformation_matrix
    finally:
        if rotation: page.set_rotation(rotation)
    def convert(box):
        a,b,c,d=box
        height=plumber_page.height+plumber_page.bbox[1]
        return list(pymupdf.Rect(a,height-d,c,height-b)*transform)
    return convert


def _segments(lines):
    segments=[]
    for index,line in enumerate(lines):
        if line.get('hidden'): continue
        glyphs=sorted(line.get('glyphs',[]),key=lambda g:g['x0'])
        if not glyphs:
            segments.append(dict(line=index,segment=0,bbox=list(_box(line))))
            continue
        groups=[[]]
        right=None
        for g in glyphs:
            if right is not None and g['x0']-right>2.5*max(g.get('size',line['size']),1): groups.append([])
            groups[-1].append(g)
            right=max(right or g['x1'],g['x1'])
        for ordinal,group in enumerate(groups):
            if not any(g['text'].strip() for g in group): continue
            segments.append(dict(line=index,segment=ordinal,bbox=[min(g['x0'] for g in group),
                min(g['top'] for g in group),max(g['x1'] for g in group),max(g['bottom'] for g in group)]))
    return segments


def _columns(lines,width,height):
    segments=_segments(lines)
    candidates=[]
    # A recurrent empty gutter is stronger evidence than the order of stored lines.
    for step in range(20,81):
        center=width*step/100
        left=[s for s in segments if s['bbox'][2]<center-width*.025]
        right=[s for s in segments if s['bbox'][0]>center+width*.025]
        crossing=[s for s in segments if s['bbox'][0]<center<s['bbox'][2]]
        if len(left)>=3 and len(right)>=3 and len(crossing)<=max(2,len(segments)*.15):
            gap=min(s['bbox'][0] for s in right)-max(s['bbox'][2] for s in left)
            candidates.append((gap,center,left,right,crossing))
    if not candidates:
        return [],[]
    gap,center,left,right,crossing=max(candidates,key=lambda c:c[0])
    columns=[]
    for number,group in enumerate((right,left)):
        ordered=sorted(group,key=lambda s:(s['bbox'][1],-s['bbox'][0]))
        columns.append(dict(column=number,bbox=[min(s['bbox'][0] for s in group),min(s['bbox'][1] for s in group),
                        max(s['bbox'][2] for s in group),max(s['bbox'][3] for s in group)],
                        source_order=ordered,line_indices=sorted({s['line'] for s in group})))
    return columns,crossing


def _ocr_lines(reading):
    result=[]
    for line in reading.get('source_lines',reading.get('lines',[])):
        if line['model'] not in ('ara','manual'): continue
        x0,y0,x1,y1=line['bbox']
        result.append(dict(text=line['text'],x0=x0,x1=x1,top=y0,bottom=y1,baseline=y1,
                           size=max(y1-y0,1),font='OCR',bold=False,glyphs=[],source='ocr',
                           ocr_line=line.get('id'),ocr_render=reading['render']))
    return result


def _split_columns(lines,columns):
    """Split only lines with separate, gutter-supported column segments."""
    membership={}
    for column in columns:
        for segment in column['source_order']: membership.setdefault(segment['line'],[]).append(segment['bbox'])
    result=[]
    for index,line in enumerate(lines):
        boxes=membership.get(index,[])
        if len(boxes)<2:
            result.append(line);continue
        selected=[]
        for box in sorted(boxes,key=lambda b:-b[0]):
            glyphs=[g for g in line.get('glyphs',[]) if box[0]-.01<=(g['x0']+g['x1'])/2<=box[2]+.01]
            text=region_text(glyphs,line)
            if text:
                ordered=[g for g in line.get('logical_glyphs',line.get('glyphs',[])) if g in glyphs]
                selected.append({**line,'text':text,'glyphs':glyphs,'logical_glyphs':ordered,'x0':box[0],'x1':box[2],
                                 'original_line':index,'source_segment':box})
        if len(selected)>=2: result.extend(selected)
        else: result.append(line)
    return result


def _read_region(page,destination,tools,clip=None,*,psm=6):
    reading=ocr_page(page,destination,tools,clip=clip,psm=psm)
    if reading['blank']:
        with Image.open(reading['render']) as image:
            histogram=image.convert('L').histogram()
        faint=sum(histogram[:254])
        if faint:
            reading['blank']=False
            reading['ink_fraction']=faint/sum(histogram)
            reading['issues'].append(dict(kind='faint-ink-requires-review',page=page.number+1,
                                          render=reading['render'],status='open',
                                          observed='Nonwhite pixels were below the OCR ink threshold; no readable text was established'))
    return reading


def enrich(path: Path, reader_data: dict, tools: dict | None, output_dir: Path,ocr_corrections=None,review_root=None,*,skip_ocr_pages=(),ocr_psm=6) -> dict:
    """Attach layout evidence locally, preserving all original digital lines.

    Rotated pages are rendered for OCR in an unrotated coordinate frame. Table
    coordinates on rotated or shifted boxes remain review-only, not guessed.
    """
    result=deepcopy(reader_data)
    result.setdefault('issues',[])
    output_dir=Path(output_dir)
    output_dir.mkdir(parents=True,exist_ok=True)
    from hashlib import sha256
    source_hash=sha256(Path(path).read_bytes()).hexdigest()
    try: from .ocrreview import apply_corrections
    except ImportError: from ocrreview import apply_corrections
    def corrected(reading,ordinal):
        return apply_corrections(reading,ordinal,source_hash,ocr_corrections or [],review_root or Path.cwd())
    with pymupdf.open(path) as document, pdfplumber.open(path) as plumber:
        if document.needs_pass: raise ValueError('PDF requires a password')
        page_data={p['number']:p for p in result.get('pages',[])}
        if len(page_data)!=len(result.get('pages',[])): raise ValueError('Duplicate reader page numbers')
        if any(number<1 or number>len(document) for number in page_data): raise ValueError('Reader page number outside source document')
        inventories=[p.get_image_info(hashes=True,xrefs=True) for p in document]
        repeated=Counter()
        for images in inventories:
            repeated.update(set((i['digest'].hex(),round(i['bbox'][2]-i['bbox'][0]),round(i['bbox'][3]-i['bbox'][1]),
                                 tuple(round(v,1) for v in i['bbox'])) for i in images))
        output=[]
        for ordinal,page in enumerate(document,1):
            data=page_data.get(ordinal,dict(number=ordinal,width=page.cropbox.width,height=page.cropbox.height,lines=[]))
            if ordinal not in page_data:
                result['issues'].append(dict(kind='reader-page-missing',page=ordinal,status='open'))
            issues=result['issues']
            rotation=page.rotation
            shifted=abs(page.cropbox.x0)>.01 or abs(page.cropbox.y0)>.01 or abs(page.mediabox.x0)>.01 or abs(page.mediabox.y0)>.01
            data['layout_coordinate_frame']='unrotated source page; reader glyph coordinates retained'
            data['source_rotation']=rotation
            aligned=data.get('coordinate_frame')=='unrotated crop box'
            proposed_columns,_=_columns(data['lines'],page.cropbox.width,page.cropbox.height)
            if proposed_columns:
                data['unsplit_lines']=deepcopy(data['lines'])
                data['lines']=_split_columns(data['lines'],proposed_columns)
            if (rotation or shifted) and not aligned:
                issues.append(dict(kind='page-coordinate-review',page=ordinal,rotation=rotation,
                                   mediabox=list(page.mediabox),cropbox=list(page.cropbox),status='open'))
            if (rotation or shifted) and not aligned:
                data['tables']=[];data['rejected_tables']=[]
                issues.append(dict(kind='table-coordinate-review',page=ordinal,
                                   observed='Table extraction deferred until reader/table coordinate alignment is recorded',status='open'))
            else:
                data['tables'],data['rejected_tables']=_tables(plumber.pages[ordinal-1],data['lines'],issues,ordinal,_table_coordinate_map(plumber.pages[ordinal-1],page))
            data['columns'],data['column_spanning_segments']=_columns(data['lines'],page.cropbox.width,page.cropbox.height)
            if data['columns']:
                issues.append(dict(kind='column-order-review',page=ordinal,columns=len(data['columns']),status='open'))
            data['image_regions']=[];data['ocr']=[]
            plain=' '.join(line['text'] for line in data['lines'] if not line.get('hidden'))
            garbled=bool(re.search(r'\ufffd|\(cid:|[\ue000-\uf8ff]',plain))
            missing=not plain.strip()
            use_ocr=tools is not None and ordinal not in skip_ocr_pages
            if rotation: page.set_rotation(0)
            try:
                if (missing or garbled) and use_ocr:
                    reading=corrected(_read_region(page,output_dir/f'page-{ordinal:04d}'/'full',tools,psm=ocr_psm),ordinal)
                    data['ocr'].append(reading);issues.extend(reading['issues'])
                    data['ink_fraction']=reading['ink_fraction']
                    if reading['blank']:
                        data['class']='blank'
                        if garbled: issues.append(dict(kind='blank-render-with-text-layer',page=ordinal,status='open'))
                    else:
                        data['class']='garbled' if garbled else 'image'
                        data['original_lines']=data['lines']
                        data['lines']=_ocr_lines(reading)
                        issues.append(dict(kind='ocr-source-not-exact',page=ordinal,status='open'))
                        if not data['lines']: issues.append(dict(kind='visible-ink-without-readable-text',page=ordinal,status='open'))
                else:
                    data['storage_order']=storage_order(data['lines'])
                    data['class']=data['storage_order']['class']
                    if missing or garbled:
                        data['class']='garbled' if garbled else 'image'
                        if ordinal not in skip_ocr_pages:
                            issues.append(dict(kind='ocr-unavailable',page=ordinal,status='open'))
                log=page.get_bboxlog()
                traces=page.get_texttrace()
                for index,image in enumerate(inventories[ordinal-1]):
                    box=pymupdf.Rect(image['bbox'])
                    identity=(image['digest'].hex(),round(box.width),round(box.height),tuple(round(v,1) for v in box))
                    full=box.get_area()>=page.rect.get_area()*.8
                    image_seq=next((i for i,(kind,bbox,*_) in enumerate(log) if kind=='fill-image'
                                    and all(abs(a-b)<.2 for a,b in zip(bbox,box))),None)
                    visible_text=[s for s in traces if s.get('type')!=3 and s.get('opacity',1)>0 and pymupdf.Rect(s['bbox']).intersects(box)]
                    background=bool(visible_text and image_seq is not None and all(image_seq<s['seqno'] for s in visible_text))
                    band=(box.y1<page.rect.height*.12 or box.y0>page.rect.height*.88) and not full
                    cover=ordinal in reader_data.get('cover_pages',[])
                    repeated_background=full and repeated[identity]>=3 and background
                    decoration=repeated_background or (not full and (background or band or cover))
                    region=dict(bbox=list(box),digest=image['digest'].hex(),xref=image.get('xref',0),
                                repeated_pages=repeated[identity],role='decoration' if decoration else 'unresolved',
                                evidence='cover decoration' if cover and not full else 'repeated page background' if repeated_background else 'painted before overlapping visible text' if background and decoration else 'furniture band' if band else 'content requires review')
                    if decoration:
                        region['part']='cover decoration' if cover else 'watermarks' if background else 'running headers' if box.y1<page.rect.height*.5 else 'running footers'
                    data['image_regions'].append(region)
                    if decoration or missing or garbled or ordinal in skip_ocr_pages: continue
                    if not use_ocr:
                        issues.append(dict(kind='image-text-unchecked',page=ordinal,bbox=list(box),status='open'))
                        continue
                    reading=corrected(_read_region(page,output_dir/f'page-{ordinal:04d}'/f'image-{index:03d}',tools,clip=box,psm=ocr_psm),ordinal)
                    region['ocr_index']=len(data['ocr']);data['ocr'].append(reading);issues.extend(reading['issues'])
                    if reading['blank']:
                        region['role']='blank-image'
                    elif reading['text'].strip():
                        region['role']='ocr-candidate';data['class']='mixed'
                        region['lines']=_ocr_lines(reading)
                        additions=[line for line in region['lines'] if not any(
                            not native.get('hidden') and native['text'].strip() and _box(native).intersects(_box(line))
                            for native in data['lines'])]
                        data['lines'].extend({**line,'image_region':index} for line in additions)
                        if len(additions)==len(region['lines']):
                            region['role']='ocr-source'
                        else:
                            issues.append(dict(kind='mixed-image-overlap-review',page=ordinal,bbox=list(box),status='open'))
                        issues.append(dict(kind='mixed-image-text-review',page=ordinal,bbox=list(box),status='open'))
                    else:
                        region['role']='figure-or-unread-text'
                        issues.append(dict(kind='image-content-review',page=ordinal,bbox=list(box),status='open'))
            finally:
                if rotation: page.set_rotation(rotation)
            if data['class']=='mixed':
                prior=list(data['lines'])
                data['lines'].sort(key=lambda line:(line['baseline'],-line['x0']))
                positions={id(line):n for n,line in enumerate(data['lines'])}
                remap=lambda indices:[positions[id(prior[n])] for n in indices]
                for table in data.get('tables',[]):
                    table['source_lines']=remap(table['source_lines'])
                    for row in table['cells']:
                        for cell in row:
                            if cell: cell['source_lines']=remap(cell['source_lines'])
                data['columns'],data['column_spanning_segments']=_columns(data['lines'],page.cropbox.width,page.cropbox.height)
            data['ocr_marks_removed']=sum(r.get('normalization_counts',{}).get('marks_removed',0) for r in data['ocr'])
            data['ocr_digits_folded']=sum(r.get('normalization_counts',{}).get('digits_folded',0) for r in data['ocr'])
            output.append(data)
        result['pages']=output
    result['layout_enriched']=True
    return result
