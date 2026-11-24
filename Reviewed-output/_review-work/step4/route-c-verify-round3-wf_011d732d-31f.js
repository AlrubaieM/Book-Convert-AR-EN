export const meta = {
  name: 'route-c-verify-round3',
  description: 'Round 3: verify all five bundles (text vs page images, headings, transcriptions) with adversarial re-checks',
  phases: [
    { title: 'Fidelity', detail: 'PDF pages vs page images' },
    { title: 'Verify', detail: 'adversarial re-check of each claim' },
    { title: 'Structure', detail: 'headings, footnotes, transcriptions, index' },
    { title: 'Text bundles', detail: 'DOCX and MD bundles vs sources' },
  ],
}
const ROOT = 'C:\\Users\\rubaie\\Projects\\Codex-Book-Convert-Claude-Review'
const OUT = ROOT + '\\Reviewed-output\\route-c'
const SCR = 'C:\\Users\\rubaie\\AppData\\Local\\Temp\\claude\\92461084ad5cbe15\\2ed564a9-b560-43a1-9d24-44a276b3b638\\scratchpad\\step4\\verify3'
const PY = ROOT + '\\.venv\\Scripts\\python.exe'
const COMMON = `
Context: a converter turns Arabic PDF/DOCX/MD books into one Markdown file + structure.json (schema v3) for verbatim AI citation.
Bundles: ${OUT}\\<English title>\\ with <title>.md, structure.json (pages[].markdown_lines = Markdown line range of each PDF page; sections; blocks with pdf_pages and markdown_lines; objects; repairs), _support\\review.json.
Sources: ${ROOT}\\input (Arabic file names); match structure.json document.source.sha256. Book-specific correction files: ${ROOT}\\config\\corrections\\*.yaml.
Use ${PY} -B with PYTHONIOENCODING=utf-8 (pymupdf installed). Scratch files only under ${SCR}\\<your-label>\\ . Do NOT modify project files.
Conventions (NOT errors): Western digits for Arabic-Indic; tatweel removed; paragraph lines joined; running headers/footers/page numbers and the book's own printed contents pages removed; NFC; ⟦OCR⟧…⟦/OCR⟧ = OCR-read words; ⟦?⟧ = unreadable ink; ⟦TRANSCRIBED⟧…⟦/TRANSCRIBED⟧ = text that is only drawn (calligraphy), transcribed from the page image, letters only (decorative diacritics not transcribed); footnotes as [^id] with "[^id]: …" definitions after the paragraphs of the page where the note is printed; number groups joined by / or - keep the PDF's stored order (e.g. "352/5" for printed (٥/ ٣٥٢)); a two- or three-line printed title joined into one heading with spaces; plan items under «خطة البحث» are plain text, not headings.
Wrong text inside ⟦OCR⟧ is a known, marked limitation: report it with kind "ocr-marked".`
const PDFS = [
  { key: 'moral', folder: 'Compensation for Moral Damage under the Civil Transactions Law', pages: [1, 2, 4, 7, 10, 12, 15] },
  { key: 'judicial', folder: 'Judicial Protection for Injured Parties in Saudi Administrative Justice', pages: [1, 2, 3, 9, 13, 14, 17, 18, 22, 24] },
  { key: 'types', folder: 'Types of Administrative Decisions and Criteria for Distinguishing Them', pages: [1, 4, 8, 12, 16, 19, 25, 30, 34, 38] },
]
const FID = { type: 'object', required: ['book', 'pages'], properties: {
  book: { type: 'string' },
  pages: { type: 'array', items: { type: 'object', required: ['pdf_page', 'words_checked', 'errors'], properties: {
    pdf_page: { type: 'integer' }, words_checked: { type: 'integer' },
    errors: { type: 'array', items: { type: 'object', required: ['md_text', 'printed_text', 'kind'], properties: {
      md_text: { type: 'string' }, printed_text: { type: 'string' },
      kind: { type: 'string', description: 'wrong-letter|missing-text|extra-text|wrong-diacritic|wrong-digit|wrong-order|furniture-left|ocr-unmarked|ocr-marked|transcription|other' }, note: { type: 'string' } } } },
    structure_issues: { type: 'array', items: { type: 'string' } } } } },
  summary: { type: 'string' } } }
const VER = { type: 'object', required: ['book', 'verdicts'], properties: { book: { type: 'string' },
  verdicts: { type: 'array', items: { type: 'object', required: ['pdf_page', 'md_text', 'real'], properties: {
    pdf_page: { type: 'integer' }, md_text: { type: 'string' }, real: { type: 'boolean' }, kind: { type: 'string' }, printed_text: { type: 'string' }, reason: { type: 'string' } } } },
  structure_verdicts: { type: 'array', items: { type: 'object', properties: { issue: { type: 'string' }, real: { type: 'boolean' }, reason: { type: 'string' } } } } } }
const STRUCT = { type: 'object', required: ['book', 'findings'], properties: { book: { type: 'string' },
  sections_checked: { type: 'integer' },
  findings: { type: 'array', items: { type: 'object', required: ['kind', 'detail', 'real'], properties: {
    kind: { type: 'string', description: 'false-heading|missed-heading|wrong-level|footnote-link|page-label|transcription|index|other' },
    pdf_page: { type: 'integer' }, detail: { type: 'string' }, real: { type: 'boolean', description: 'true only after you looked at the page image yourself' } } } },
  summary: { type: 'string' } } }

phase('Fidelity')
const pdfWork = pipeline(PDFS,
  b => agent(`${COMMON}
Task: fidelity audit of bundle "${b.folder}" on PDF pages ${b.pages.join(', ')}.
For each page render the source page at 200 dpi (crop when needed) and LOOK at it with Read; take its Markdown lines from structure.json pages[].markdown_lines (footnote definitions follow the page's paragraphs). Compare word by word; report every real difference with exact quotes; count words_checked honestly. For ⟦TRANSCRIBED⟧ lines check the letters against the image (kind "transcription" if wrong). List structure issues on those pages: false or missed headings, footnote marks not linked or linked wrongly, wrong data-printed-page.`,
    { label: `fidelity:${b.key}`, phase: 'Fidelity', schema: FID }),
  (res, b) => res && agent(`${COMMON}
You are an adversarial verifier for bundle "${b.folder}". For EACH claim below, grep the quoted md_text in the current Markdown first (the claim may be wrong), then render the page (200-300 dpi, crop) and look. real=true only if the Markdown really differs from the print as claimed. Default real=false when unsure or when it is an allowed convention.
Claims: ${JSON.stringify(res.pages.map(p => ({ pdf_page: p.pdf_page, errors: p.errors, structure_issues: p.structure_issues || [] })))}`,
    { label: `verify:${b.key}`, phase: 'Verify', schema: VER }).then(v => ({ fidelity: res, verdicts: v })))

phase('Structure')
const structWork = parallel(PDFS.map(b => () => agent(`${COMMON}
Task: whole-book structure audit of bundle "${b.folder}". Go through EVERY section in structure.json (title, level, parent, pdf_pages) and decide, by rendering the relevant pages (150 dpi is enough; crop titles), whether each is a real printed heading at a sensible level, and whether printed headings are missing. Also check: every footnote object links to the right note (sample 8), printed page labels on 5 pages, and any ⟦TRANSCRIBED⟧ text against the image. Report only findings you confirmed by looking at the page (real=true), plus doubtful ones with real=false. Run ${PY} -B ${ROOT}\\scripts\\book.py validate "<bundle>".`,
  { label: `structure:${b.key}`, phase: 'Structure', schema: STRUCT })))

phase('Text bundles')
const textCheck = agent(`${COMMON}
Re-check "${OUT}\\Islamic Legal Maxims" (DOCX source) and "${OUT}\\Verses on Injustice" (MD source): wording equals the source (DOCX via python zipfile/xml or the input file; MD byte-identical except CRLF→LF), every section in structure.json is a real heading at the right line with its anchor above, ids unique, nesting sane, generated blocks marked "generated". Run ${PY} -B ${ROOT}\\scripts\\book.py validate on both. Report confirmed problems only.`,
  { label: 'text-bundles', phase: 'Text bundles', schema: STRUCT })

const [pdf, structure, text] = await Promise.all([pdfWork, structWork, textCheck])
return { pdf, structure, text }
