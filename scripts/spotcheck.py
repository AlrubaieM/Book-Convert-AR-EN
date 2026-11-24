"""Independent local OCR sampling; discrepancies are review items, never repairs."""
from difflib import SequenceMatcher
from pathlib import Path
import unicodedata as ud
import hashlib
import json

import pymupdf

try:
    from . import ocr
    from .primaryreader import normalize
except ImportError:
    import ocr
    from primaryreader import normalize


THRESHOLD = .90


def loose_key(text: str) -> str:
    """Comparison only: tolerate OCR letter variants while retaining every digit."""
    text = normalize(ocr.normalize_ocr(text)).translate(str.maketrans('أإآٱؤئىة', 'ااااوييه'))
    return ''.join(c for c in text if ud.category(c)[0] in 'LN')


def select_pages(reader_data: dict) -> tuple[list[int], dict]:
    """Greedy set cover over fonts and (font, glyph id) ligatures, then fill to two."""
    gsub = {(g.get('font_identity',g['font']), g['gid']) for g in reader_data.get('glyph_audit', [])
            if str(g.get('class', '')).lower() in ('gsub','gsub-only') and sum(ud.category(c).startswith('L') for c in normalize(g.get('text','')))>1}
    features = {}
    for page in reader_data['pages']:
        found = set()
        for line in page['lines']:
            if line.get('hidden'): continue
            if not line['text'].strip():
                continue
            if line.get('font') and not line.get('glyphs'):
                found.add(('font', line['font']))
            for glyph in line.get('glyphs', []):
                font = glyph.get('font_identity',glyph.get('font', line.get('font', 'unknown')))
                found.add(('font', font))
                text = glyph.get('raw', glyph.get('text', ''))
                letters = max(sum(ud.category(c).startswith('L') for c in normalize(text)),sum(ud.category(c).startswith('L') for c in normalize(glyph.get('text',''))))
                key = (font, glyph.get('gid'))
                if glyph.get('gid') is not None and (letters > 1 or key in gsub):
                    found.add(('ligature', f'{font}:{glyph["gid"]}'))
        if any(line['text'].strip() for line in page['lines']):
            features[page['number']] = found
    all_features = set().union(*features.values()) if features else set()
    uncovered, selected = set(all_features), []
    while uncovered:
        candidates = [n for n in features if n not in selected]
        best = min(candidates, key=lambda n: (-len(features[n] & uncovered), n))
        selected.append(best)
        uncovered -= features[best]
    for number in sorted(features):
        if len(selected) >= min(2, len(features)):
            break
        if number not in selected:
            selected.append(number)
    covered = set().union(*(features[n] for n in selected)) if selected else set()
    coverage = {}
    for kind, plural in (('font', 'fonts'), ('ligature', 'ligatures')):
        coverage[f'all_{plural}'] = sorted(value for k, value in all_features if k == kind)
        coverage[f'covered_{plural}'] = sorted(value for k, value in covered if k == kind)
        coverage[f'missing_{plural}'] = sorted(value for k, value in all_features - covered if k == kind)
    coverage['selection_method'] = 'greedy font and distinct ligature coverage; minimum two text pages'
    return sorted(selected), coverage


def compare_line(source: dict, recognized: dict) -> dict:
    """Match by vertical geometry first, avoiding a repeated neighbouring line."""
    target = loose_key(source['text'])
    scores, texts = {}, {}
    top, bottom = source.get('top'), source.get('bottom')
    for model in ocr.MODELS:
        candidates = [line for line in recognized.get('lines', []) if line.get('model') == model]
        if top is not None and bottom is not None:
            candidates = [line for line in candidates if not line.get('bbox') or
                          min(bottom, line['bbox'][3]) - max(top, line['bbox'][1])
                          >= .25 * min(max(bottom - top, .01),
                                        max(line['bbox'][3] - line['bbox'][1], .01))]
        options = [line['text'] for line in candidates]
        # OCR can split one printed line into several horizontally separated blocks.
        if len(candidates) > 1 and all(line.get('bbox') for line in candidates):
            for reverse in (False, True):
                options.append(' '.join(line['text'] for line in sorted(
                    candidates, key=lambda line: line['bbox'][0], reverse=reverse)))
        def score(text):
            key = loose_key(text)
            return SequenceMatcher(None, target, key, autojunk=False).ratio() if target or key else 1.
        best = max(options, key=score, default='')
        texts[model] = best
        scores[model] = score(best) if options else 0.
    similarity = min(scores.values())
    return {'text': source['text'], 'similarity': similarity, 'ocr_text': texts,
            'model_similarities': scores, 'below_threshold': similarity < THRESHOLD}


def spotcheck(path: Path, reader_data: dict, preflight: dict, output_dir: Path, cache_dir: Path | None=None) -> dict:
    """Run both installed Arabic models at 300 DPI on selected document text pages.

    An optional raw-OCR cache is bound to PDF bytes, model bytes, engine and OCR code.
    Line matching always runs again against the supplied fresh reader geometry.
    """
    pages, coverage = select_pages(reader_data)
    result = {'pages': pages, 'font_coverage': coverage, 'lines': [], 'issues': [],
              'ocr_diagnostics': [], 'models': list(ocr.MODELS), 'threshold': THRESHOLD, 'dpi': 300}
    by_number = {page['number']: page for page in reader_data['pages']}
    identity=None
    if cache_dir is not None:
        with Path(path).open('rb') as stream: source_hash=hashlib.file_digest(stream,'sha256').hexdigest()
        models={}
        for name,model in preflight['models'].items():
            with Path(model['path']).open('rb') as stream: models[name]=hashlib.file_digest(stream,'sha256').hexdigest()
        identity={'source':source_hash,'models':models,'engine':preflight['tools']['tesseract']['version'],
                  'ocr_code':hashlib.sha256(Path(ocr.__file__).read_bytes()).hexdigest(),'dpi':300}
        Path(cache_dir).mkdir(parents=True,exist_ok=True)
    with pymupdf.open(path) as document:
        for number in pages:
            cache=None;recognized=None
            if identity is not None:
                key=hashlib.sha256(json.dumps([identity,number],sort_keys=True).encode()).hexdigest()
                cache=Path(cache_dir)/f'{key}.json'
                if cache.exists():
                    saved=json.loads(cache.read_text(encoding='utf-8'))
                    if saved.get('identity')==identity and saved.get('page')==number: recognized=saved['reading']
            if recognized is None:
                recognized=ocr.ocr_page(document[number-1],Path(output_dir)/f'page-{number:04d}',preflight)
                if cache is not None:
                    cache.write_text(json.dumps({'identity':identity,'page':number,'reading':recognized},ensure_ascii=False),encoding='utf-8')
            if recognized.get('dpi') != 300:
                raise RuntimeError('OCR spot check requires a 300 DPI render')
            if set(recognized.get('readers', {})) != set(ocr.MODELS):
                raise RuntimeError('OCR spot check requires both installed Arabic models')
            # OCR is a comparison here; only source-line mismatches are review gates.
            # Sensitive-token gates still apply in full OCR/mixed-page extraction.
            result['ocr_diagnostics'].extend(recognized.get('issues', []))
            for index, source in enumerate(by_number[number]['lines']):
                if source.get('hidden'): continue
                if not source['text'].strip():
                    continue
                item = {'page': number, 'line': index, **compare_line(source, recognized)}
                result['lines'].append(item)
                if item['below_threshold']:
                    result['issues'].append({'kind': 'ocr-spotcheck-low-similarity',
                                             **item, 'status': 'open',
                                             'render': recognized.get('render')})
    return result
