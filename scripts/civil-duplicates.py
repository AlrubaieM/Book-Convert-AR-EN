"""Independent diagnostics for size-switched source copies; never approves removal."""
from pathlib import Path
import json
from difflib import SequenceMatcher
from secondreader import normalize

root=Path(__file__).resolve().parents[1]
data=json.loads((root/'work/cache/civil-second.json').read_text(encoding='utf-8'))
rows=[{**line,'page':p['number'],'line':i} for p in data['pages'] for i,line in enumerate(p['lines'])]
starts=[i for i,r in enumerate(rows) if r['text'].startswith('المادة') and r['bold'] and 13<r['size']<14]
counts={'designations':len(starts),'both_sizes':0,'exact_after_join':0,'exact_after_current_normalization':0}
differences=[]
for pos,start in enumerate(starts):
    stop=starts[pos+1] if pos+1<len(starts) else len(rows)
    body=rows[start+1:stop]
    a=[r for r in body if 12<r['size']<13]
    b=[r for r in body if 10<r['size']<11]
    if not a or not b: continue
    counts['both_sizes']+=1
    first=' '.join(r['text'] for r in a);second=' '.join(r['text'] for r in b)
    counts['exact_after_join']+=first==second
    first=normalize(first,[],{});second=normalize(second,[],{})
    counts['exact_after_current_normalization']+=first==second
    if first!=second:
        delta=[{'op':tag,'a':first[i:j],'b':second[k:l]} for tag,i,j,k,l in SequenceMatcher(None,first,second,autojunk=False).get_opcodes() if tag!='equal']
        differences.append({'heading':rows[start]['text'],'page':rows[start]['page'],'line':rows[start]['line'],'differences':delta,'first':first,'second':second})
(root/'work/session/civil-copy-differences.json').write_text(json.dumps({'counts':counts,'differences':differences},ensure_ascii=False,indent=2),encoding='utf-8')
print(counts)
for difference in differences[:10]: print(difference['page'],difference['heading'],difference['differences'])
