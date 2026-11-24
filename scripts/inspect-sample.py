"""Bounded development inventory; never used by the parser."""
import json
from pathlib import Path
from primaryreader import read_pdf
import pymupdf
import yaml

root = Path(__file__).resolve().parents[1]
path = next(root.glob('*.pdf'))
config_path=root/'tests/fixtures/configs/Moral-damage-compensation.yaml'
config=yaml.safe_load(config_path.read_text(encoding='utf-8')) if config_path.exists() else {}
decisions=dict(config.get('calibration',{}).get('glyph_decisions',{}))
decisions['settings']={k:v for k,v in config.get('calibration',{}).items() if k in ('brackets','gap_em','extra_letters')}
data = read_pdf(path,decisions)
destination = root / 'work/session/primary-sample.json'
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
print(data['audit'], 'distinct',len(data['glyph_audit']), 'repairs',len(data['repairs']))
for p in data['pages']:
    print('PAGE',p['number'])
    for i,line in enumerate(p['lines']):
        print(i,round(line['baseline'],1),line['size'],line['bold'],line['text'])
doc = pymupdf.open(path)
out = root/'work/renders'
out.mkdir(parents=True,exist_ok=True)
for n in range(len(doc)):
    doc[n].get_pixmap(dpi=150).save(out/f'sample-page-{n+1}.png')
