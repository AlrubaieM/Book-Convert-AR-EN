export const meta = {
  name: 'step4-route-c-verify-round2',
  description: 'Second independent check of route-C bundles on fresh pages plus re-review of the fixes',
  phases: [
    { title: 'Fidelity', detail: 'fresh sample pages vs page images' },
    { title: 'Verify', detail: 'adversarial re-check of claimed errors' },
    { title: 'Text bundles', detail: 'DOCX/MD bundles after the index fix' },
    { title: 'Code review', detail: 're-review of the fixed modules' },
  ],
}
const ROOT = 'C:\\Users\\rubaie\\Projects\\Codex-Book-Convert-Claude-Review'
const OUT = ROOT + '\\Reviewed-output\\route-c'
const SCR = 'C:\\Users\\rubaie\\AppData\\Local\\Temp\\claude\\92461084ad5cbe15\\2ed564a9-b560-43a1-9d24-44a276b3b638\\scratchpad\\step4\\verify2'
const PY = ROOT + '\\.venv\\Scripts\\python.exe'
const COMMON = `
Context: a converter turns Arabic PDF/DOCX/MD books into one Markdown file + structure.json (schema v3) for verbatim AI citation.
Bundles are under ${OUT}\\<English title>\\ ; each has <title>.md, structure.json (pages[].markdown_lines = Markdown line range of each PDF page; blocks[] with pdf_pages and markdown_lines; sections; objects), _support\\review.json.
Sources are in ${ROOT}\\input (Arabic names); match structure.json document.source.sha256 to find the source.
Use ${PY} -B with PYTHONIOENCODING=utf-8 (pymupdf installed). Scratch files only under ${SCR}\\<your-label>\\ . Do NOT modify project files.
Conventions (NOT errors): Western digits for Arabic-Indic; tatweel removed; paragraph lines joined; running headers/footers/page numbers removed; NFC; ⟦OCR⟧…⟦/OCR⟧ marks OCR-read words; ⟦?⟧ marks unreadable ink; footnotes as [^id] with "[^id]: …" definitions placed after the paragraphs of the page where the note is printed; number groups joined by / or - keep the PDF's stored order (e.g. "352/5" for printed (٥/ ٣٥٢), "77-74" for printed ٧٤-٧٧) on purpose.
Text inside ⟦OCR⟧ markers that is wrong is a known, marked OCR limitation: report it with kind "ocr-marked" so it can be counted separately.`
const PDFS = [
  { key: 'moral', folder: 'Compensation for Moral Damage under the Civil Transactions Law', pages: [3, 6, 8, 11, 14] },
  { key: 'judicial', folder: 'Judicial Protection for Injured Parties in Saudi Administrative Justice', pages: [3, 5, 10, 15, 19, 23] },
  { key: 'types', folder: 'Types of Administrative Decisions and Criteria for Distinguishing Them', pages: [2, 6, 11, 17, 24, 31, 37] },
]
const FID = { type: 'object', required: ['book', 'pages'], properties: {
  book: { type: 'string' },
  pages: { type: 'array', items: { type: 'object', required: ['pdf_page', 'words_checked', 'errors'], properties: {
    pdf_page: { type: 'integer' }, words_checked: { type: 'integer' },
    errors: { type: 'array', items: { type: 'object', required: ['md_text', 'printed_text', 'kind'], properties: {
      md_text: { type: 'string' }, printed_text: { type: 'string' },
      kind: { type: 'string', description: 'wrong-letter|missing-text|extra-text|wrong-diacritic|wrong-digit|wrong-order|furniture-left|ocr-unmarked|ocr-marked|other' }, note: { type: 'string' } } } },
    structure_issues: { type: 'array', items: { type: 'string' } } } } },
  summary: { type: 'string' } } }
const VER = { type: 'object', required: ['book', 'verdicts'], properties: { book: { type: 'string' },
  verdicts: { type: 'array', items: { type: 'object', required: ['pdf_page', 'md_text', 'real'], properties: {
    pdf_page: { type: 'integer' }, md_text: { type: 'string' }, real: { type: 'boolean' }, kind: { type: 'string' }, reason: { type: 'string' } } } },
  structure_verdicts: { type: 'array', items: { type: 'object', properties: { issue: { type: 'string' }, real: { type: 'boolean' }, reason: { type: 'string' } } } } } }
const REVIEW = { type: 'object', required: ['findings'], properties: { findings: { type: 'array', items: { type: 'object',
  required: ['file', 'line', 'severity', 'summary', 'failure_scenario'], properties: {
  file: { type: 'string' }, line: { type: 'integer' }, severity: { enum: ['high', 'medium', 'low'] }, summary: { type: 'string' }, failure_scenario: { type: 'string' }, fix: { type: 'string' } } } } } }

phase('Fidelity')
const pdfWork = pipeline(PDFS,
  b => agent(`${COMMON}
Task: fidelity audit of bundle "${b.folder}" on PDF pages ${b.pages.join(', ')}.
For each page render the source page at 200 dpi (crop when needed) and LOOK at it with Read; take its Markdown lines from structure.json pages[].markdown_lines (footnote definitions of the page follow its paragraphs). Compare word by word; report every real difference with exact quotes; count words_checked honestly. List structure issues: missed/false headings, footnote marks not linked or linked wrongly, wrong data-printed-page.`,
    { label: `fidelity:${b.key}`, phase: 'Fidelity', schema: FID }),
  (res, b) => res && agent(`${COMMON}
You are an adversarial verifier for bundle "${b.folder}". For EACH claim below, open the Markdown and grep the quoted md_text first (the claim may be stale or wrong), then render the page (200-300 dpi, crop) and look. real=true only if the current Markdown really differs from the print in the way claimed. Default real=false when unsure or when it is an allowed convention.
Claims: ${JSON.stringify(res.pages.map(p => ({ pdf_page: p.pdf_page, errors: p.errors, structure_issues: p.structure_issues || [] })))}`,
    { label: `verify:${b.key}`, phase: 'Verify', schema: VER }).then(v => ({ fidelity: res, verdicts: v })))

phase('Text bundles')
const textCheck = agent(`${COMMON}
Re-check "${OUT}\\Islamic Legal Maxims" (DOCX source) and "${OUT}\\Verses on Injustice" (MD source) after a fix to the section index. For each section in structure.json, confirm the line at heading_line is that heading, the anchor sits right above it, ids are unique, parent/child ranges nest, blocks lie in their section, generated note/TOC blocks are marked text_source "generated", and wording equals the source. Run ${PY} -B ${ROOT}\\scripts\\book.py validate on both. Report only real problems.`,
  { label: 'text-bundles', phase: 'Text bundles', schema: REVIEW })

phase('Code review')
const review = agent(`${COMMON}
Re-review these changed modules in ${ROOT}\\scripts for real bugs introduced by the latest fixes: glyphvote.py (rule candidates, letter_change, validation pruning with simulate/_score, generalised text-pair rules with gid None, apply), pdfbook.py (ocr_patch word-level OCR, ocr_only_lines, scanned/empty pages without OCR, typography_cues), render.py (per-page footnote flushing, safe_label/safe_refs, page range ends, table sources), textbook.py (index_markdown with front matter, anchors, generated ranges), bundle.py (new validation checks, swap restore), ocrwords.py (rotation mapping). Give concrete failure scenarios; you may run small experiments with ${PY}. Max 10 findings.`,
  { label: 'review:fixes', phase: 'Code review', schema: REVIEW })

const [pdf, text, code] = await Promise.all([pdfWork, textCheck, review])
return { pdf, text, code }
