import sys, time
from pathlib import Path
sys.path.insert(0, r'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\scripts')
from secondreader import read_pdf as rs
src = sorted(Path("input").glob("*.pdf"), key=lambda p: p.stat().st_size)[1]
print(src.stat().st_size)
t=time.time(); d = rs(src, {}); print('sec', round(time.time()-t,1))
p = d['pages'][6]
l = p['lines'][5]
print(sorted(l.keys())); print(sorted(l['glyphs'][0].keys())); print(l['glyphs'][0])
print(repr(l['text']))
print([ (g['text'], g.get('gid')) for g in l.get('logical_glyphs', l['glyphs'])][:30])
import collections
print(collections.Counter(i['kind'] for i in d['issues']).most_common(12))
