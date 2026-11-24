import sys, re, json
from collections import Counter
from pathlib import Path
sys.path.insert(0, r'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\scripts')
import pymupdf
from primaryreader import read_pdf as rp
src = max(Path("input").glob("*.pdf"), key=lambda p: p.stat().st_size); pages=[int(x) for x in sys.argv[2].split(',')]
out = Path(sys.argv[3])
d = pymupdf.open(src); d.select([p-1 for p in pages]); d.save(out); d.close()
data = rp(out, {})
print('keys', list(data.keys()))
print('issue kinds', Counter(i['kind'] for i in data['issues']).most_common())
ga = data.get('glyph_audit', [])
print('glyph_audit', len(ga)); 
for g in ga[:3]: print({k:v for k,v in g.items() if k not in ('samples',)})
page=data['pages'][0]
l=[l for l in page['lines'] if '\ufffd' in l['text']][:2]
for line in l:
    print(repr(line['text'][:120]))
    for g in line['glyphs']:
        if '\ufffd' in g['text']: print({k:g.get(k) for k in ('text','font','gid','raw','classification','size')}); break
print(sorted(page['lines'][0].keys())); print(sorted(page['lines'][0]['glyphs'][0].keys()))
