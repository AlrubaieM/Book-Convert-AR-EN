"""Run actual local OCR spot checks against the supplied fixture."""
import json
from pathlib import Path
import yaml
from primaryreader import read_pdf
from spotcheck import spotcheck

root=Path(__file__).resolve().parents[1]
config=yaml.safe_load((root/'tests/fixtures/configs/Moral-damage-compensation.yaml').read_text(encoding='utf-8'))
decisions=dict(config['calibration']['glyph_decisions']);decisions['settings']={'brackets':config['calibration']['brackets']}
path=root/config['source_files'][0]['original_name']
data=read_pdf(path,decisions)
tools=json.loads((root/'work/session/preflight.json').read_text(encoding='utf-8'))
result=spotcheck(path,data,tools,root/'work/renders/sample-spot')
(root/'work/session/sample-spot.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('SPOT',result['pages'],'lines',len(result['lines']),'issues',len(result['issues']),flush=True)
