import sys, re, json, time
from collections import Counter
from pathlib import Path
sys.path.insert(0, r'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\scripts')
import pymupdf
from primaryreader import read_pdf as rp
from secondreader import read_pdf as rs
BAD = re.compile(r'\ufffd|\(cid:|[\ue000-\uf8ff]')
path = Path(sys.argv[1])
doc = pymupdf.open(path)
print(path.name, len(doc))
fonts = Counter()
for p in doc:
    for f in p.get_fonts(full=True): fonts[f[3]] += 1
print('fonts', fonts.most_common(20))
t=time.time()
skip=set(); data=None
while True:
    try:
        data = rp(path, {'settings': {'pages': {n: {'force_ocr': True} for n in skip}}}); break
    except ValueError as e:
        m = re.search(r'page (\d+), font (\S+?),', str(e)); print('ERR', str(e)[:120])
        font = m[2]; pn=int(m[1])
        add={p.number+1 for p in doc if any(font.split('+')[-1] in f[3] for f in p.get_fonts(full=True))} or {pn}
        if add<=skip: add={pn}
        skip|=add
print('primary skipped pages', sorted(skip), round(time.time()-t,1),'s')
sec = rs(path, {})
for label, d in (('primary', data), ('second', sec)):
    bad = Counter(); lines=0; badlines=0
    for page in d['pages']:
        for l in page['lines']:
            if l.get('hidden'): continue
            lines+=1
            hits = BAD.findall(l['text'])
            if hits:
                badlines+=1
                for h in hits: bad[(l.get('font','?').split('+')[-1], hex(ord(h[0])) if len(h)==1 else h)] += 1
    print(label, 'lines', lines, 'badlines', badlines, bad.most_common(15))
