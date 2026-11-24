"""Explicit visual corrections, bound to source bytes and observed OCR geometry."""
from copy import deepcopy
from pathlib import Path

try: from .ocr import normalize_ocr
except ImportError: from ocr import normalize_ocr


def apply_corrections(reading,page,source_sha256,corrections,review_root):
    result=deepcopy(reading)
    result['source_lines']=[deepcopy(line) for line in reading.get('lines',[]) if line['model']=='ara']
    result['manual_corrections']=[]
    for correction in corrections:
        if correction.get('page')!=page: continue
        region=correction.get('region_bbox')
        if region and any(abs(a-b)>1 for a,b in zip(region,reading['clip'])): continue
        def issue(kind):
            result['issues'].append(dict(kind=kind,page=page,bbox=correction.get('bbox'),text=correction.get('observed_text',''),status='open'))
        if correction.get('source_sha256')!=source_sha256:
            issue('ocr-correction-source-mismatch');continue
        crop=Path(review_root)/correction.get('crop','')
        value=correction.get('text')
        if correction.get('status')!='resolved' or not correction.get('outcome') or not crop.is_file() or not isinstance(value,str) or '\n' in value:
            issue('ocr-correction-missing-evidence');continue
        box=correction.get('bbox',[])
        if correction.get('action')=='insert':
            valid=len(box)==4 and box[0]<box[2] and box[1]<box[3] and all(reading['clip'][i]<=box[i]<=reading['clip'][i+2] for i in (0,1)) and box[2]<=reading['clip'][2] and box[3]<=reading['clip'][3]
            overlapping=valid and any(min(box[2],line['bbox'][2])>max(box[0],line['bbox'][0]) and min(box[3],line['bbox'][3])>max(box[1],line['bbox'][1]) for line in result['source_lines'])
            if not valid or overlapping or correction.get('observed_text')!='' or not value.strip():
                issue('ocr-insertion-geometry-mismatch');continue
            text=normalize_ocr(value)
            result['source_lines'].append(dict(model='manual',text=text,bbox=box,id='manual-'+str(page)+'-'+str(len(result['manual_corrections']))))
            result['source_lines'].sort(key=lambda line:(line['bbox'][1],-line['bbox'][0]))
            result['manual_corrections'].append(dict(page=page,bbox=box,old='',new=text,crop=str(crop),outcome=correction['outcome'],source_sha256=source_sha256))
            result['issues'].append(dict(kind='ocr-manual-insertion',page=page,bbox=box,text=text,status='open'))
            continue
        matches=[line for line in result['source_lines'] if len(box)==4 and len(line.get('bbox',[]))==4 and
                 all(abs(a-b)<=1 for a,b in zip(box,line['bbox'])) and line['text']==correction.get('observed_text')]
        if len(matches)!=1:
            issue('ocr-correction-observation-mismatch');continue
        line=matches[0]
        old=line['text'];line['text']=normalize_ocr(value);line['original_text']=old
        witness=dict(page=page,bbox=line['bbox'],old=old,new=line['text'],crop=str(crop),outcome=correction['outcome'],source_sha256=source_sha256)
        result['manual_corrections'].append(witness)
        result['issues'].append(dict(kind='ocr-manual-correction',page=page,bbox=line['bbox'],text=line['text'],status='open'))
    return result
