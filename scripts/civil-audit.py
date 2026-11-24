"""Development source inventory for the independent 122-page fixture."""
from pathlib import Path
import json
import sys
import yaml
from secondreader import read_pdf
from structure import assemble

root=Path(__file__).resolve().parents[1]
path=root/'work/cache/civil-second.json'
if not path.exists() or '--read' in sys.argv:
    data=read_pdf(root/'tests/fixtures/samples/Civil-transactions-law-moj-export.pdf')
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
else:
    data=json.loads(path.read_text(encoding='utf-8'))
config=yaml.safe_load((root/'tests/fixtures/configs/Civil-transactions-law.yaml').read_text(encoding='utf-8'))
result=assemble(config,data['pages'])
(root/'work/session/civil-assembly.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('COUNTS',result['counts'],flush=True)
for unit in result['units']:
    if unit['kind']=='article' and (not unit['blocks'] or '-dup' in unit['id'] or not unit['title'].startswith(('المادة','مادة'))):
        print('ARTICLE',unit['id'],unit['page'],unit['title'],'blocks',len(unit['blocks']),flush=True)
print('PARTS',[(u['title'],u.get('code'),u['size']) for u in result['units'] if u.get('code')=='part' or u.get('code')=='h' and u['size']>19],flush=True)
print('ISSUES',[(i['kind'],i['page'],i['line'],i['text'][:100]) for i in result['issues'] if 'designation' in i['kind']],flush=True)
