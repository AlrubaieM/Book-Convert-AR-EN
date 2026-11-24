export const meta = {
  name: 'step4-route-c-verify',
  description: 'Verify route-C bundles against page images, adversarially re-check errors, review new code',
  phases: [
    { title: 'Fidelity', detail: 'compare Markdown with rendered page images per PDF book' },
    { title: 'Verify', detail: 'adversarially re-check every claimed error' },
    { title: 'Text bundles', detail: 'DOCX and MD bundles vs sources' },
    { title: 'Code review', detail: 'two independent reviews of the new scripts' },
  ],
}

const ROOT = 'C:\\Users\\rubaie\\Projects\\Codex-Book-Convert-Claude-Review'
const OUT = ROOT + '\\Reviewed-output\\route-c'
const SCR = 'C:\\Users\\rubaie\\AppData\\Local\\Temp\\claude\\92461084ad5cbe15\\2ed564a9-b560-43a1-9d24-44a276b3b638\\scratchpad\\step4\\verify'
const PY = ROOT + '\\.venv\\Scripts\\python.exe'
const COMMON = `
Context: a converter turns Arabic PDF/DOCX/MD books into one Markdown file + structure.json (schema v3) for verbatim AI citation.
Bundles are under ${OUT}\\<English title>\\ ; each has <title>.md, structure.json (pages[].markdown_lines give the Markdown line range of each PDF page; sections, blocks, objects), _support\\review.json.
Source files are in ${ROOT}\\input (Arabic file names). Find a bundle's source by matching structure.json document.source.sha256 against SHA-256 of files in input.
Use ${PY} with -B and set PYTHONIOENCODING=utf-8 for any Python (pymupdf is installed). Write any scratch files only under ${SCR}\\<your-label>\\ . Do NOT modify any file in the project.
Markdown conventions: page anchors <a id="page-N" ...>; ⟦OCR⟧…⟦/OCR⟧ marks OCR text; ⟦?⟧ marks unreadable ink; [^id] footnote refs with definitions "[^id]: …" at the end of each section; normalisations allowed (do NOT count as errors): Western digits instead of Arabic-Indic, removed tatweel/kashida, joined paragraph lines, removed running headers/footers/page numbers, NFC. Digit runs around "/" keep the PDF's stored order (e.g. "352/5" for printed (٥/ ٣٥٢) is intentional, not an error).`

const PDFS = [
  { key: 'moral', folder: 'Compensation for Moral Damage under the Civil Transactions Law', pages: [1, 2, 5, 9, 13] },
  { key: 'judicial', folder: 'Judicial Protection for Injured Parties in Saudi Administrative Justice', pages: [1, 2, 4, 9, 12, 18, 21] },
  { key: 'types', folder: 'Types of Administrative Decisions and Criteria for Distinguishing Them', pages: [1, 3, 5, 9, 14, 20, 29, 36] },
]

const FID = {
  type: 'object', required: ['book', 'pages'],
  properties: {
    book: { type: 'string' },
    pages: { type: 'array', items: { type: 'object', required: ['pdf_page', 'words_checked', 'errors'], properties: {
      pdf_page: { type: 'integer' }, words_checked: { type: 'integer' },
      errors: { type: 'array', items: { type: 'object', required: ['md_text', 'printed_text', 'kind'], properties: {
        md_text: { type: 'string' }, printed_text: { type: 'string' },
        kind: { type: 'string', description: 'wrong-letter|missing-text|extra-text|wrong-diacritic|wrong-digit|wrong-order|furniture-left|ocr-unmarked|other' },
        note: { type: 'string' } } } },
      structure_issues: { type: 'array', items: { type: 'string' }, description: 'heading missed/false, footnote not linked, wrong printed page label, etc.' },
    } } },
    summary: { type: 'string' },
  },
}
const VER = {
  type: 'object', required: ['book', 'verdicts'],
  properties: { book: { type: 'string' }, verdicts: { type: 'array', items: { type: 'object', required: ['pdf_page', 'md_text', 'real'], properties: {
    pdf_page: { type: 'integer' }, md_text: { type: 'string' }, real: { type: 'boolean' }, printed_text: { type: 'string' }, kind: { type: 'string' }, reason: { type: 'string' } } } },
    structure_verdicts: { type: 'array', items: { type: 'object', properties: { issue: { type: 'string' }, real: { type: 'boolean' }, reason: { type: 'string' } } } } },
}
const REVIEW = {
  type: 'object', required: ['findings'],
  properties: { findings: { type: 'array', items: { type: 'object', required: ['file', 'line', 'severity', 'summary', 'failure_scenario'], properties: {
    file: { type: 'string' }, line: { type: 'integer' }, severity: { enum: ['high', 'medium', 'low'] }, summary: { type: 'string' }, failure_scenario: { type: 'string' }, fix: { type: 'string' } } } } },
}

phase('Fidelity')
const pdfWork = pipeline(PDFS,
  b => agent(`${COMMON}
Task: fidelity audit of the bundle "${b.folder}" on PDF pages ${b.pages.join(', ')}.
For each page: render it from the source PDF at 200 dpi with pymupdf to PNG (crop halves if small text is hard to read) and LOOK at the image with your Read tool; take that page's Markdown lines from structure.json pages[pdf_page].markdown_lines (also look a few lines around: footnote definitions for the page may sit at the end of the section, possibly on later lines; find them by their [^id]).
Compare word by word what is PRINTED with what the Markdown says. Report every real difference (letters, hamza, missing/extra words, wrong digits, diacritics added/lost, text order, page furniture left in the text, OCR text not marked). Count words_checked honestly. Also list structure issues on those pages: headings missed or wrong, footnote marks not linked to the right note, printed page label (data-printed-page) wrong.
Be precise and quote exact strings.`, { label: `fidelity:${b.key}`, phase: 'Fidelity', schema: FID }),
  (res, b) => res && agent(`${COMMON}
You are an adversarial verifier. Another agent claims these differences between the Markdown of bundle "${b.folder}" and the printed PDF pages. For EACH claim, render the page (pymupdf, 200-300 dpi, crop to the relevant area) and look at it yourself; decide real=true only if the printed page really differs from the Markdown text quoted. Default to real=false when the claim is about an allowed normalisation or when you cannot confirm it.
Claims (JSON): ${JSON.stringify(res.pages.map(p => ({ pdf_page: p.pdf_page, errors: p.errors, structure_issues: p.structure_issues || [] })))}`,
    { label: `verify:${b.key}`, phase: 'Verify', schema: VER }).then(v => ({ fidelity: res, verdicts: v })))

phase('Text bundles')
const textCheck = agent(`${COMMON}
Task: check the two non-PDF bundles: "${OUT}\\Islamic Legal Maxims" (from a DOCX) and "${OUT}\\Verses on Injustice" (from an MD file). Read the sources (convert the DOCX to text with python zipfile/xml if needed; the MD source should be byte-identical except CRLF→LF).
Report: any wording lost/changed vs source; whether headings in structure.json sections are right and complete (DOCX headings were inferred from repeated «القاعدة …:» labels); whether blocks/markdown_lines/sha256 make sense; anything that would stop an AI from citing a passage. Run: ${PY} -B ${ROOT}\\scripts\\book.py validate "<bundle>" for both.`,
  { label: 'text-bundles', phase: 'Text bundles', schema: REVIEW })

phase('Code review')
const files = 'scripts/book.py, scripts/pdfbook.py, scripts/render.py, scripts/glyphvote.py, scripts/textfix.py, scripts/bundle.py, scripts/textbook.py, scripts/booktools.py, scripts/ocrwords.py, scripts/mdtext.py, plus the small edits in scripts/structure.py (articles_require_strong, footnote_size_ratio, heading_font_cue), scripts/ocr.py (timeout), scripts/pipeline.py (native), scripts/convert.py and scripts/convert-text.py (main wrappers)'
const reviews = parallel([
  () => agent(`${COMMON}
Code review (correctness lens) of the NEW route-C code in ${ROOT}: ${files}. Design doc: ${ROOT}\\docs\\superpowers\\specs\\2026-11-24-route-c-hybrid-design.md.
Find real bugs: wrong conditions, crashes on edge cases (empty pages, rotated pages, encrypted, single-page, no OCR installed, no headings, footnotes across pages), wrong markdown_lines/page ranges, non-determinism, hash mismatches, data loss (text dropped silently), Windows path issues. For each finding give a concrete failure scenario. Read code, you may run small python experiments. Max 12 findings, most severe first.`, { label: 'review:correctness', phase: 'Code review', schema: REVIEW }),
  () => agent(`${COMMON}
Code review (generality/verbatim-fidelity lens) of the NEW route-C code in ${ROOT}: ${files}. Design doc: ${ROOT}\\docs\\superpowers\\specs\\2026-11-24-route-c-hybrid-design.md.
Focus: could the glyph-vote learning (scripts/glyphvote.py) or textfix.fix_marks change correct source text in OTHER Arabic books (false repairs)? Are thresholds safe? Are OCR replacements always marked? Can escaping in mdtext.py alter text or break Markdown? Is anything silently dropped? Does the JSON let an AI cite page/section exactly? Max 12 findings with concrete failure scenarios.`, { label: 'review:fidelity', phase: 'Code review', schema: REVIEW }),
])

const [pdfResults, text, codeReviews] = await Promise.all([pdfWork, textCheck, reviews])
return { pdf: pdfResults, text, code: codeReviews }
