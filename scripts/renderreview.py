"""Produce source-bound visual evidence; rendering never approves an item."""
from collections import defaultdict
import hashlib
from pathlib import Path
import random

from PIL import Image, ImageDraw
import pymupdf


def render_evidence(path, data, output_dir, source_hash,line_samples=True):
    output_dir.mkdir(parents=True,exist_ok=True)
    document = pymupdf.open(path)
    sheets = []
    atlas = data.get('glyph_audit',[])
    for start in range(0,len(atlas),64):
        sheet = Image.new('RGB',(1200,960),'white')
        draw = ImageDraw.Draw(sheet)
        for offset,glyph in enumerate(atlas[start:start+64]):
            page = document[glyph['page']-1]
            page.set_rotation(0)
            x0,y0,x1,y1 = glyph['bbox']
            box = pymupdf.Rect(x0-3,y0-3,max(x1,x0+3)+3,y1+3)&page.rect
            if box.is_empty:
                continue
            pix = page.get_pixmap(matrix=pymupdf.Matrix(4,4),clip=box,alpha=False)
            crop = Image.frombytes('RGB',[pix.width,pix.height],pix.samples)
            crop.thumbnail((140,75))
            left = offset%8*150
            top = offset//8*120
            sheet.paste(crop,(left,top+35))
            draw.text((left+2,top+2),f"{start+offset} gid={glyph['gid']}",fill='black')
            draw.text((left+2,top+15),' '.join(f'{ord(c):04X}' for c in glyph['text']),fill='black')
            draw.text((left+2,top+25),glyph.get('font_identity',glyph.get('font',''))[:22],fill='black')
            draw.text((left+2,top+105),glyph.get('class','')[:22],fill='black')
        destination = output_dir/f'font-atlas-{start//64+1}.png'
        sheet.save(destination)
        sheets.append(str(destination))
    if not line_samples:
        pages=[]
        for page in document:
            page.set_rotation(0)
            destination=output_dir/f'source-page-{page.number+1}.png'
            page.get_pixmap(dpi=150,alpha=False).save(destination);pages.append(str(destination))
        document.close()
        return {'sheets':sheets,'pages':pages,'items':[],'seed':int(source_hash[:16],16)}
    candidates = [(p['number'],i,line) for p in data['pages'] for i,line in enumerate(p['lines'])]
    seed = int(source_hash[:16],16)
    sample = random.Random(seed).sample(candidates,min(20,len(candidates)))
    items = []
    for page_number,index,line in sample:
        page = document[page_number-1]
        rect = pymupdf.Rect(line['x0']-5,line['top']-5,line['x1']+5,line['bottom']+5)&page.rect
        if rect.is_empty:
            continue
        destination = output_dir/f'seeded-page-{page_number}-line-{index}.png'
        page.get_pixmap(dpi=300,clip=rect).save(destination)
        item_id = hashlib.sha256(f'{source_hash}:{page_number}:{index}:seeded'.encode()).hexdigest()[:16]
        items.append({'item_id':item_id,'kind':'seeded-sample','page':page_number,'line':index,
                      'observed_text':line['text'],'crop_path':str(destination),'source_sha256':[source_hash],
                      'status':'open'})
    document.close()
    return {'sheets':sheets,'items':items,'seed':seed}


def contact_sheets(items, output_dir, prefix='seeded'):
    output=[]
    for start in range(0,len(items),10):
        sheet=Image.new('RGB',(1600,1200),'white')
        draw=ImageDraw.Draw(sheet)
        for offset,item in enumerate(items[start:start+10]):
            path=Path(item['crop_path'])
            crop=Image.open(path).convert('RGB')
            crop.thumbnail((1540,100))
            top=offset*120
            draw.text((0,top),f"{start+offset} page={item.get('page','')} line={item.get('line','')}",fill='black')
            sheet.paste(crop,(55,top+15))
        path=output_dir/f'{prefix}-contact-{start//10+1}.png'
        sheet.save(path);output.append(str(path))
    return output


def render_blocks(path,pages,assembly,output_dir,source_hash,page_sources=None):
    output_dir.mkdir(parents=True,exist_ok=True)
    lookup={(p['number'],i):line for p in pages for i,line in enumerate(p['lines'])}
    blocks=list(assembly['cover'])
    for unit in assembly['units']:
        if unit.get('heading_lines'): blocks.append({'text':unit['title'],'page':unit['page'],'lines':unit['heading_lines'],'kind':'heading'})
        blocks.extend(b for b in unit['blocks'] if b.get('kind')!='vault-note')
    seed=int(source_hash[:16],16)
    selected=random.Random(seed).sample(blocks,min(20,len(blocks)))
    documents={}
    def source_page(number):
        record=(page_sources or {}).get(number,{'path':path,'source_page':number})
        key=str(record['path'])
        if key not in documents: documents[key]=pymupdf.open(record['path'])
        page=documents[key][record['source_page']-1]
        page.set_rotation(0)
        return page
    items=[]
    for index,block in enumerate(selected):
        refs=block.get('line_refs') or [{'page':block['page'],'line':i} for i in block['lines']]
        crops=[]
        for ref in refs:
            line=lookup[(ref['page'],ref['line'])]
            page=source_page(ref['page'])
            box=pymupdf.Rect(line['x0']-3,line['top']-3,line['x1']+3,line['bottom']+3)&page.rect
            pix=page.get_pixmap(dpi=300,clip=box,alpha=False)
            crop=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
            crops.append(crop)
        canvas=Image.new('RGB',(max(c.width for c in crops),sum(c.height for c in crops)+5*len(crops)),'white')
        y=0
        for crop in crops:
            canvas.paste(crop,(canvas.width-crop.width,y));y+=crop.height+5
        destination=output_dir/f'seeded-block-{index+1}.png';canvas.save(destination)
        item_id=hashlib.sha256(f'{source_hash}:{refs}:seeded-block'.encode()).hexdigest()[:16]
        items.append({'item_id':item_id,'kind':'seeded-sample','page':block['page'],'line':block['lines'][0],
                      'observed_text':block['text'],'source_lines':refs,'crop_path':str(destination),
                      'source_sha256':[source_hash],'status':'open','seed':seed})
    for document in documents.values(): document.close()
    return items


if __name__=='__main__':
    import json
    root=Path(__file__).resolve().parents[1]
    data=json.loads((root/'work/session/visual-items.json').read_text(encoding='utf-8'))
    for i,item in enumerate(data['items']): print(i,item['observed_text'])
    print(contact_sheets(data['items'],root/'work/renders/sample-review'))
