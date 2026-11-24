"""Scope already-read evidence to configured pages; no text reading occurs here."""
from copy import deepcopy


def scoped(data,first,last,offset,source_file):
    result=dict(data)
    selected=data['pages'][first-1:last]
    locations={}
    for page in selected:
        for line in page['lines']:
            for glyph in line.get('glyphs',[]):
                key=(glyph.get('font_identity',glyph.get('font','')),glyph.get('gid'))
                locations.setdefault(key,(page['number'],glyph))
    def records(values,representatives=False):
        output=[]
        for original in values:
            item=deepcopy(original)
            page=item.get('page')
            key=(item.get('font_identity',item.get('font','')),item.get('gid'))
            if page is not None and not first<=page<=last:
                if not representatives or key not in locations: continue
                page,glyph=locations[key]
                item['bbox']=[glyph['x0'],glyph['top'],glyph['x1'],glyph['bottom']]
            if page is not None:
                item['source_page']=page;item['page']=page+offset
            item['source_file']=source_file
            output.append(item)
        return output
    for key in ('issues','repairs','glyph_audit'):
        if key=='issues':
            result[key]=[]
            for item in data.get(key,[]): result[key].extend(records([item],item.get('font') is not None and item.get('gid') is not None))
        else: result[key]=records(data.get(key,[]),key=='glyph_audit')
    result['audit']=deepcopy(data.get('audit',{}))
    for key,value in list(result['audit'].items()):
        if isinstance(value,list) and all(isinstance(v,dict) for v in value): result['audit'][key]=records(value)
    duplicates=result['audit'].get('duplicate_locations')
    if duplicates is not None:
        for key in ('duplicates_removed','duplicate_glyphs'):
            if key in result['audit']: result['audit'][key]=len(duplicates)
    result['audit']['source_scope']={'source_file':source_file,'pages':[first,last]}
    return result
