import sys, re
from collections import Counter, defaultdict
from pathlib import Path
from io import BytesIO
sys.path.insert(0, r'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\scripts')
import pymupdf
from fontTools.ttLib import TTFont
from primaryreader import read_pdf as rp
p = Path(sys.argv[1])
doc = pymupdf.open(p)
names = {}
for page in doc:
    for xref, ext, kind, name, *_ in page.get_fonts(full=True):
        if 'AXt' in name and xref not in names:
            data = doc.extract_font(xref)[3]
            try:
                f = TTFont(BytesIO(data)); names[name] = f.getGlyphOrder(); print(name, ext, len(names[name]), names[name][:10])
            except Exception as e: print(name, ext, 'ERR', e)
data = rp(p, {})
ctx = defaultdict(Counter)
for page in data['pages']:
    for line in page['lines']:
        gl = line['logical_glyphs']
        for i, g in enumerate(gl):
            if '\ufffd' in g['text']:
                nxt = ''.join(x['text'] for x in gl[i+1:i+2]); prv=''.join(x['text'] for x in gl[max(0,i-1):i])
                ctx[(g['font'], g['gid'])][prv+'|'+nxt] += 1
for k, c in sorted(ctx.items(), key=lambda kv: -sum(kv[1].values())):
    nm = next((v[k[1]] for n, v in names.items() if k[0] in n and k[1] < len(v)), '?')
    print(k, nm, sum(c.values()), c.most_common(6))
# sample lines with words containing FFFD
words = Counter()
for page in data['pages']:
    for line in page['lines']:
        for w in line['text'].split():
            if '\ufffd' in w: words[w]+=1
print(words.most_common(40))
