import sys, time, pickle, json
from pathlib import Path
from collections import Counter
sys.path.insert(0, r'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review\scripts')
import pymupdf
import booktools, ocrwords, glyphvote
S = Path(r"C:/Users/rubaie/AppData/Local/Temp/claude/92461084ad5cbe15/2ed564a9-b560-43a1-9d24-44a276b3b638/scratchpad/step4")
which = int(sys.argv[1]); reader = sys.argv[2]
src = sorted(Path("input").glob("*.pdf"), key=lambda p: p.stat().st_size)[which]
pk = S / f"reader-{which}-{reader}.pkl"
if pk.exists(): data = pickle.loads(pk.read_bytes())
else:
    t=time.time()
    if reader=='primary':
        from primaryreader import read_pdf
    else:
        from secondreader import read_pdf
    data = read_pdf(src, {}); pk.write_bytes(pickle.dumps(data)); print('read', round(time.time()-t,1))
settings = booktools.ocr_ready(); print(settings)
doc = pymupdf.open(src)
votes = glyphvote.GlyphVotes(); t=time.time()
ocr = {}
for page in data['pages']:
    n = page['number']
    ocr[n] = ocrwords.read_words(doc[n-1], settings, S/'ocrcache', identity=f"{src.name}:{n}")
print('ocr', round(time.time()-t,1), 's', sum(len(o['words']) for o in ocr.values()), 'words')
tot=Counter()
for page in data['pages']:
    for line in page['lines']:
        if line.get('hidden'): continue
        tot.update(votes.observe(line, ocr[page['number']]['words'], page['number']))
print('before', dict(tot), round(tot['matched']/max(tot['compared'],1),3))
rules = votes.rules()
for ident, r in sorted(rules.items(), key=lambda kv: -kv[1]['votes']):
    print(ident, '->', repr(r['text']), r['votes'], '/', r['observations'], r['examples'][:2])
after=Counter(); fixed=Counter(); still=0
v2 = glyphvote.GlyphVotes()
for page in data['pages']:
    for line in page['lines']:
        if line.get('hidden'): continue
        new, used = glyphvote.apply(line, rules)
        fixed.update(used)
        if glyphvote.unreadable(new['text']): still+=1
        after.update(v2.observe(new, ocr[page['number']]['words'], page['number']))
print('after', dict(after), round(after['matched']/max(after['compared'],1),3), 'lines still unreadable', still, 'applied', sum(fixed.values()))
mm=Counter()
for page in data['pages']:
    for line in page['lines']:
        if line.get('hidden'): continue
        new,_=glyphvote.apply(line, rules)
        for gl in glyphvote.native_words(new):
            o=glyphvote.ocr_for(glyphvote.box(gl), ocr[page['number']]['words'])
            if not o: continue
            a=glyphvote.key(''.join(g['text'] for g in gl)); b=glyphvote.key(''.join(w['text'] for w in o))
            if a!=b: mm[(a,b)]+=1
for (a,b),c in mm.most_common(60): print(c, a, '|', b)
