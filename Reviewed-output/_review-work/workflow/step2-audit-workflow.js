export const meta = {
  name: 'step2-existing-output-review',
  description: 'Audit existing Codex output bundles for verbatim fidelity and structure.json correctness, with adversarial verification',
  phases: [
    { title: 'Fidelity', detail: 'page-image vs Markdown comparison per PDF bundle' },
    { title: 'Verify', detail: 'independent re-check of every claimed error' },
    { title: 'Text routes', detail: 'DOCX and Markdown bundles' },
    { title: 'JSON audit', detail: 'structure.json correctness and usefulness' },
  ],
}

const PROJECT = 'C:\\Users\\rubaie\\Projects\\Codex-Book-Convert-Claude-Review'
const SCRATCH = 'C:\\Users\\rubaie\\AppData\\Local\\Temp\\claude\\92461084ad5cbe15\\2ed564a9-b560-43a1-9d24-44a276b3b638\\scratchpad\\agents'
const PY = PROJECT + '\\.venv\\Scripts\\python.exe'

const PDF_BUNDLES = [
  { slug: 'moral', dir: 'Compensation for Moral Damage under the Civil Transactions Law', pages: [1, 2, 5, 11, 15],
    note: 'Digital Word export (15 pages, research paper by a lawyer). The project spec Appendix B documents this exact PDF: running header «المحامية / ربى بنت احمد الرسي» + «ترخيص رقم/ 441470» and a gold footer contact line on pages 2-15 are page furniture; 33 footnotes numbered 1-33; one ligature glyph whose text layer says «للّ» actually prints «اللَّه» (page 2); cover title is «التعويض عن الضرر المعنوي في نظام المعاملات المدنية السعودي». Check the H1 line of the Markdown too.' },
  { slug: 'judicial', dir: 'Judicial Protection for Injured Parties in Saudi Administrative Justice', pages: [1, 2, 5, 33, 60],
    note: 'Digital PDF of 94 pages (this bundle was built from the original untrimmed source in its own _support/source.pdf; review it against that copy). The primary glyph reader failed on this book (font "mylotus"), so the text came from the second reader alone; some pages were partly OCR-ed (review.json lists OCR clips). ALSO check page 4 in the sibling bundle "' + 'Judicial Protection for Injured Parties in Saudi Administrative Justice-reviewed' + '" (a human-supplied visually-reviewed transcription) against the same page image and report whether that reviewed page is faithful.' },
  { slug: 'types', dir: 'Types of Administrative Decisions and Criteria for Distinguishing Them', pages: [1, 3, 10, 20, 38],
    note: 'Scanned journal article (38 pages); every page was OCR-ed with fast Tesseract ara + script/Arabic models. Expect OCR errors; quantify them. Report whether anything in the .md itself tells a reader that the text is OCR output.' },
  { slug: 'invalid', dir: 'Invalid Administrative Decisions before the Saudi Board of Grievances', pages: [1, 6, 20, 40, 68],
    note: 'Digital PDF of 68 pages whose source no longer exists in input/ (orphan bundle). The primary glyph reader failed (font "mylotus"), so text came from the second reader alone. review.json reports ~14k possible joining-connector issues; check whether words are actually broken or joined wrongly.' },
]

const ERROR_TYPES = ['letter_error', 'missing_text', 'extra_text', 'order_error', 'digit_error', 'punctuation_error', 'diacritic_error', 'furniture_kept', 'footnote_issue', 'heading_issue', 'ocr_junk']
const COUNT_PROPS = {}
for (const t of ERROR_TYPES) COUNT_PROPS[t] = { type: 'integer' }

const FIDELITY_SCHEMA = {
  type: 'object',
  properties: {
    bundle: { type: 'string' },
    pages: { type: 'array', items: { type: 'object', properties: {
      page: { type: 'integer' },
      source_kind: { type: 'string', enum: ['text-layer', 'ocr', 'mixed', 'blank', 'unknown'] },
      printed_words_estimate: { type: 'integer' },
      error_counts: { type: 'object', properties: COUNT_PROPS },
      notes: { type: 'string' },
    }, required: ['page', 'source_kind', 'printed_words_estimate', 'error_counts', 'notes'] } },
    errors: { type: 'array', items: { type: 'object', properties: {
      page: { type: 'integer' },
      type: { type: 'string', enum: ERROR_TYPES },
      md_text: { type: 'string' },
      printed_text: { type: 'string' },
      md_line: { type: 'integer' },
      explanation: { type: 'string' },
    }, required: ['page', 'type', 'md_text', 'printed_text', 'explanation'] } },
    systemic: { type: 'array', items: { type: 'object', properties: {
      title: { type: 'string' },
      severity: { type: 'string', enum: ['critical', 'major', 'minor'] },
      evidence: { type: 'string' },
    }, required: ['title', 'severity', 'evidence'] } },
    estimated_word_accuracy_percent: { type: 'number' },
    verbatim_citation_ready: { type: 'boolean' },
    summary: { type: 'string' },
  },
  required: ['bundle', 'pages', 'errors', 'systemic', 'estimated_word_accuracy_percent', 'verbatim_citation_ready', 'summary'],
}

const VERDICT_SCHEMA = {
  type: 'object',
  properties: {
    bundle: { type: 'string' },
    checks: { type: 'array', items: { type: 'object', properties: {
      index: { type: 'integer' },
      verdict: { type: 'string', enum: ['confirmed', 'refuted', 'uncertain'] },
      printed_text_seen: { type: 'string' },
      note: { type: 'string' },
    }, required: ['index', 'verdict', 'note'] } },
    systemic_checks: { type: 'array', items: { type: 'object', properties: {
      title: { type: 'string' },
      verdict: { type: 'string', enum: ['confirmed', 'refuted', 'uncertain'] },
      note: { type: 'string' },
    }, required: ['title', 'verdict', 'note'] } },
  },
  required: ['bundle', 'checks', 'systemic_checks'],
}

const TOOLING = (slug) => `Tools and rules:
- The project root ${PROJECT} is READ-ONLY for you: never create, edit, move or delete anything under it.
- Write temporary files ONLY under ${SCRATCH}\\${slug} (create it).
- Python with PyMuPDF and Pillow: ${PY} (always run with -B). Example 300-dpi crop of the top third of PDF page N:
  & '${PY}' -B -c "import pymupdf; d=pymupdf.open(r'<bundle>\\_support\\source.pdf'); p=d[N-1]; r=p.rect; p.get_pixmap(dpi=300, clip=pymupdf.Rect(0, 0, r.width, r.height/3)).save(r'${SCRATCH}\\${slug}\\pN-top.png')"
  Then view the PNG with the Read tool. Use the PowerShell tool for commands (or Bash with /c/Users/... paths). Arabic paths: prefer Python with pathlib globbing over typing Arabic names.`

function fidelityPrompt(b) {
  const bundle = `${PROJECT}\\output\\${b.dir}`
  return `You are auditing ONE output bundle of an Arabic PDF->Markdown converter for VERBATIM fidelity. Project goal: one structured Markdown per book + structure.json + index so an AI can read the book and cite it verbatim.

Bundle: ${bundle}
- "${b.dir}.md": page-per-section Markdown. PDF page N appears as the line <a id="pdf-page-N"></a>, a blank line, "## صفحة PDF N", a blank line, <div dir="rtl">, then one <span dir="auto">...</span> per printed line joined by two-space hard breaks, <strong> for bold lines, HTML entities (&quot; &#91; &#x27; ...) for some characters, then </div>. Lines end with CRLF.
- structure.json: page map (pdf_page -> markdown_lines [start,end], 1-based inclusive; text_status).
- _support/source.pdf: byte-identical source copy. _support/pages/page-NNNN.png: 180-dpi page renders. _support/review.json: per-page reader issues and OCR clips.

Book-specific context: ${b.note}

Sample these PDF pages: ${b.pages.join(', ')}.

${TOOLING(b.slug)}

Method for each sampled page:
1. Extract that page's Markdown (the lines between its anchor and the next page anchor). Strip tags and unescape entities with Python (html.unescape and re.sub('<[^>]+>', '', s)) to get plain lines, but also note the raw markup an AI would see.
2. Look at the page image: the full page first, then 300-dpi crops (top/middle/bottom, and the footnote area) so letters, dots, diacritics, digits and small footnote text are legible.
3. Compare print vs Markdown line by line and word by word. NOT errors: Arabic-Indic digits written as Western digits; presentation forms folded to base letters; decorative tatweel removed; whitespace normalised. ERRORS: a changed, missing or extra letter or dot; a wrong, missing or extra word or line; wrong word or line order; reversed text; digit errors; punctuation or bracket errors; dropped or invented diacritics; OCR junk.
4. Also record structural handling with the same error types: running headers/footers/page numbers kept as body text (furniture_kept, one per kept line), footnote marks and texts not linked as footnotes (footnote_issue), headings not marked as headings (heading_issue).
Count conservatively and quote exact evidence: md_text exactly as in the Markdown (after unescaping) and printed_text as you read it from the image. If a crop is unreadable, say so rather than guess. Every claimed error will be independently re-checked against the page image; refuted claims count against you, so list only errors you actually saw (up to 25 most important ones; counts per page may be larger).
Finally give systemic findings (patterns that affect the whole bundle), an estimated word accuracy over the sampled pages, and whether the bundle is ready for verbatim AI citation.`
}

function verifyPrompt(b, review) {
  const bundle = `${PROJECT}\\output\\${b.dir}`
  const claims = (review.errors || []).map((e, i) => ({ index: i, page: e.page, type: e.type, md_text: e.md_text, claimed_printed_text: e.printed_text, explanation: e.explanation }))
  const systemic = (review.systemic || []).map(s => ({ title: s.title, severity: s.severity, evidence: s.evidence }))
  return `Independently VERIFY claims made by another reviewer about an Arabic PDF->Markdown bundle. Be skeptical: your job is to catch false claims.

Bundle: ${bundle} (Markdown "${b.dir}.md", source copy _support/source.pdf, page renders _support/pages/page-NNNN.png). The Markdown wraps each printed line in <span dir="auto"> and uses HTML entities; unescape before comparing. Allowed (not errors): Western digits for Arabic-Indic digits, folded presentation forms, removed decorative tatweel, normalised spaces.

${TOOLING(b.slug + '-verify')}

For EACH claim below: find md_text in the Markdown page section (confirm it is really there), then render the matching region of the PDF page at 300 dpi or more and read what is printed YOURSELF (do not trust claimed_printed_text). Verdict "confirmed" only if the Markdown really differs from the print as claimed (or the structural claim really holds); "refuted" if the Markdown matches the print or the claim is wrong; "uncertain" if the print is unreadable. Put what you read in printed_text_seen.

Claims (JSON): ${JSON.stringify(claims)}

Also verify each systemic claim (confirmed/refuted/uncertain with a one-line reason): ${JSON.stringify(systemic)}`
}

const TEXT_SCHEMA = {
  type: 'object',
  properties: {
    docx: { type: 'object', properties: {
      paragraphs_in_docx: { type: 'integer' },
      paragraphs_matched_exactly: { type: 'integer' },
      mismatches: { type: 'array', items: { type: 'object', properties: { docx_text: { type: 'string' }, md_text: { type: 'string' }, note: { type: 'string' } }, required: ['docx_text', 'md_text', 'note'] } },
      structure_json_ok: { type: 'boolean' },
      notes: { type: 'string' },
    }, required: ['paragraphs_in_docx', 'paragraphs_matched_exactly', 'mismatches', 'structure_json_ok', 'notes'] },
    md: { type: 'object', properties: {
      byte_identical_to_source: { type: 'boolean' },
      structure_json_ok: { type: 'boolean' },
      notes: { type: 'string' },
    }, required: ['byte_identical_to_source', 'structure_json_ok', 'notes'] },
    findings: { type: 'array', items: { type: 'object', properties: {
      bundle: { type: 'string' }, title: { type: 'string' }, severity: { type: 'string', enum: ['critical', 'major', 'minor'] }, evidence: { type: 'string' },
    }, required: ['bundle', 'title', 'severity', 'evidence'] } },
    summary: { type: 'string' },
  },
  required: ['docx', 'md', 'findings', 'summary'],
}

const TEXT_PROMPT = `Audit the two non-PDF bundles of an Arabic book converter (goal: one structured Markdown per book + structure.json + index so an AI can read and cite verbatim).

1. ${PROJECT}\\output\\Islamic Legal Maxims\\ : "Islamic Legal Maxims.md" was produced by Pandoc from _support/source.docx (Word), with a regex that promoted 41 «القاعدة …:» paragraphs to "##" headings; structure.json lists sections (title, level, markdown_line); _support/review.json records running headers/footers.
   - Extract the Word body text yourself with the Python standard library (zipfile + xml.etree on word/document.xml: paragraphs = w:p, text = w:t, also w:numPr numbering, w:b bold, word/footnotes.xml, word/endnotes.xml, headers/footers). Compare every Word paragraph with the Markdown (after removing Markdown syntax) and report every mismatch: missing/extra/changed text, list numbering lost or changed, bold or heading levels, footnotes, character normalisation (digits, presentation forms, tatweel, Pandoc backslash escapes).
   - Check structure.json: every markdown_line points at the right heading line; title text equals the heading; hash matches the .md bytes; what is missing for AI citation (no end lines, no parents, no IDs, no title/H1).
2. ${PROJECT}\\output\\Verses on Injustice\\ : "Verses on Injustice.md" should be a byte-for-byte copy of _support/source.md. Verify byte identity, then check structure.json (sections title/level/line) against the actual headings, and note how this Markdown's own structure (headings, Quran verse and hadith formatting, references) serves verbatim citation. Note any characters an AI might mis-cite (Arabic-Indic digits, presentation forms such as ﷺ ﴿ ﴾, tatweel).
Also compare both bundles' structure.json schema (schema_version 1) with the PDF route's schema_version 2 (pages, sections with [start,end] line ranges and parent_id, objects, pdf_outline) and say what an AI consumer loses.

${TOOLING('text-routes')}`

const JSON_SCHEMA = {
  type: 'object',
  properties: {
    bundles: { type: 'array', items: { type: 'object', properties: {
      bundle: { type: 'string' },
      checks: { type: 'array', items: { type: 'object', properties: { name: { type: 'string' }, passed: { type: 'boolean' }, detail: { type: 'string' } }, required: ['name', 'passed', 'detail'] } },
    }, required: ['bundle', 'checks'] } },
    findings: { type: 'array', items: { type: 'object', properties: {
      title: { type: 'string' }, severity: { type: 'string', enum: ['critical', 'major', 'minor'] }, evidence: { type: 'string' },
    }, required: ['title', 'severity', 'evidence'] } },
    usefulness_for_ai_citation: { type: 'string' },
  },
  required: ['bundles', 'findings', 'usefulness_for_ai_citation'],
}

const JSON_PROMPT = `Audit every structure.json in ${PROJECT}\\output\\ (7 bundles) for correctness and for usefulness as the navigation/citation map an AI uses to cite a book verbatim. The user says the JSON structure file is the most important artifact.

Write one Python checker under your scratch folder and run it. For each bundle check at least:
- markdown.sha256 equals SHA-256 of the .md bytes; also report the line-ending style of every .md/.json (CRLF vs LF) and whether the hash would still match after the repository's .gitattributes ("* text=auto eol=lf") normalises line endings.
- PDF bundles (schema_version 2): pages are 1..N contiguous and N equals the PDF page count of _support/source.pdf (open it with PyMuPDF); each pages[].markdown_lines [start,end] is 1-based inclusive, contiguous and non-overlapping, starts exactly at the line '<a id="pdf-page-N"></a>', and the ranges cover the whole file after the H1; every "target" anchor (URL-encoded filename + #pdf-page-N) exists exactly once in the Markdown; text_status values agree with _support/review.json page statuses; printed_label coverage; sections/objects/pdf_outline counts (are they empty, and is that correct given the book visibly has chapters, headings and footnotes?); for the "-reviewed" bundle, agreement with _support/corrections.json and that _support/automatic-draft.md hashes to corrections.json draft_markdown_sha256.
- schema_version 1 bundles (DOCX/MD): sections[].markdown_line points at the heading line and title matches; source.sha256 equals the _support/source.* bytes.
- Any absolute machine paths or user names leaking into .md or .json files (search for "C:\\\\" and "Users"); size of review.json files.
- Staleness: compare each bundle's source SHA-256 with the files currently in ${PROJECT}\\input\\ and report which bundles no longer match any input.
Then judge usefulness: what an AI can and cannot do with this JSON (find a page, find a chapter/heading, map PDF page to printed page number, find footnotes/tables, know which text is unverified/OCR, cite with stable IDs), and what is missing compared with a good citation map.

${TOOLING('json-audit')}`

phase('Fidelity')
const [pdfResults, textResult, jsonResult] = await parallel([
  () => pipeline(
    PDF_BUNDLES,
    b => agent(fidelityPrompt(b), { label: 'fidelity:' + b.slug, phase: 'Fidelity', schema: FIDELITY_SCHEMA }),
    (review, b) => review ? agent(verifyPrompt(b, review), { label: 'verify:' + b.slug, phase: 'Verify', schema: VERDICT_SCHEMA })
      .then(v => ({ bundle: b.slug, review, verdicts: v })) : null,
  ),
  () => agent(TEXT_PROMPT, { label: 'text-routes', phase: 'Text routes', schema: TEXT_SCHEMA }),
  () => agent(JSON_PROMPT, { label: 'json-audit', phase: 'JSON audit', schema: JSON_SCHEMA }),
])

const fidelity = (pdfResults || []).filter(Boolean).map(r => {
  const checks = (r.verdicts && r.verdicts.checks) || []
  const byIndex = {}
  for (const c of checks) byIndex[c.index] = c
  const errors = (r.review.errors || []).map((e, i) => ({ ...e, verdict: byIndex[i] ? byIndex[i].verdict : 'unchecked', seen: byIndex[i] ? (byIndex[i].printed_text_seen || '') : '', verify_note: byIndex[i] ? byIndex[i].note : '' }))
  return {
    bundle: r.bundle,
    accuracy: r.review.estimated_word_accuracy_percent,
    ready: r.review.verbatim_citation_ready,
    summary: r.review.summary,
    pages: r.review.pages,
    confirmed: errors.filter(e => e.verdict === 'confirmed'),
    refuted: errors.filter(e => e.verdict === 'refuted'),
    uncertain: errors.filter(e => e.verdict !== 'confirmed' && e.verdict !== 'refuted'),
    systemic: r.review.systemic,
    systemic_checks: (r.verdicts && r.verdicts.systemic_checks) || [],
  }
})
log('fidelity bundles reviewed: ' + fidelity.length)
return { fidelity, text: textResult, json: jsonResult }
