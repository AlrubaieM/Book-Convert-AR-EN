# Arabic books to citable Markdown + structure.json

**Start here: [HOW-TO-USE.md](HOW-TO-USE.md).** To plug the vault into an AI: [plug-in/PLUG-IN-GUIDE.pdf](plug-in/PLUG-IN-GUIDE.pdf) (by hand) and [plug-in/PLUG-IN-AI.md](plug-in/PLUG-IN-AI.md) (give it to the AI). Run the numbered uv scripts in `steps/` in order
(`uv run steps/0-run-all.py` runs steps 1-4 and 7 and writes `work/support/RUN-REPORT.md`).
`output/` becomes a clean vault any AI can search, read and cite, through `vault.py`, the SQLite
`vault.db`, the MCP server `vault_mcp.py`, plain files (`INDEX.md`, each book's `README.md` and
`parts/`), passages with citations (`chunks.jsonl`) or upload packs (`exports/`): see `output/AI-INSTRUCTIONS.md`, `output/CASE-ANALYSIS.md`
and `output/VAULT-GUIDE.pdf` (sources in `vault/`).

| # | Script | Does |
|---|---|---|
| 0 | `steps/0-run-all.py` | 1 → 2 → 3 → 4 → 7 + report |
| 1 | `steps/1-check-tools.py` | check the Python packages and programs (`requirements-apps.txt`: Tesseract, ABBYY FineReader, Pandoc, Poppler, Foxit); `--install-commands` prints how to install them |
| 2 | `steps/2-convert-books.py` | convert new or changed books in `input/` (PDF, DOCX, MD, an OCR scan in hOCR `.html`; a `.txt` book is renamed to `.md`) |
| 3 | `steps/3-validate-books.py` | validate bundles, list pages to look at |
| 4 | `steps/4-draft-fixes.py` | draft fixes for PDF books |
| 5 | `steps/5-check-corrections.py` | check edited correction files |
| 6 | `steps/6-apply-corrections.py` | apply corrections: 1 → 5 → 2 → 3 → 4 → 7 + report |
| 7 | `steps/7-build-vault.py` | clean vault: support files out; `START-HERE.md`, `vault.py`, `vault_mcp.py`, `vault.db`, `AGENTS.md`, `CLAUDE.md`, `index.json`, `AI-INSTRUCTIONS.md`, `CASE-ANALYSIS.md`, `VAULT-GUIDE.pdf`, `chunks.jsonl`, `llms.txt`, `INDEX.md`, each book's `README.md` + `parts/` in |
| 8 | `steps/8-add-book.py "<file>"` | add one book: convert, validate, drafts, vault update |
| 9 | `steps/9-check-search.py` | test questions for search (hit@1, hit@5, MRR); `--mcp` checks the MCP server |
| 10 | `steps/10-export-packs.py` | upload packs (Claude Projects, ChatGPT, NotebookLM, Gemini Gems) in `exports/` |
| 11 | `steps/11-copy-vault.py "<vault folder>"` | copy the vault into your law project as a clean mirror, check it, print the MCP settings |
| 12 | `steps/12-make-workspace.py "<workspace folder>"` | a ready workspace: the vault (step 11), upload packs (step 10), `START-HERE.md/.pdf` and `HOWTOUSE/` (without and with embeddings) with that folder's paths in every setting (templates: `plug-in/workspace/`); `--mcp` tests its MCP server; plugs nothing in |

OCR: scanned and text-less PDF pages are read by ABBYY FineReader when it is installed (else Tesseract);
every page with a text layer is checked against Tesseract.

The sections below describe the tools these steps run.

## Direct tool use (route C, the default since 2026-11-24)

The steps above call these tools; prefer `steps/` (they also handle `.txt` books, `config/titles-ar.yaml`
and correction files). Open PowerShell in this project folder. UV installs the Python packages on the first run.

```powershell
uv run scripts/book.py doctor
uv run scripts/book.py convert 'C:\Books\كتاب.pdf' --title-en 'My Book'
uv run scripts/book.py convert-all input -o output
```

Each book becomes `output/<English title>/` with:

| File | What it is |
|---|---|
| `<title>.md` | The book's own words, in reading order: headings, paragraphs, footnotes (`[^id]`), tables. Every PDF page starts with `<a id="page-N" data-pdf-page="N" data-printed-page="…">`. Text read by OCR sits between `⟦OCR⟧` and `⟦/OCR⟧`; `⟦?⟧` marks ink that could not be read. |
| `structure.json` | The index (schema v3, `schema/structure-v3.schema.json`): pages (printed page number, text source, OCR agreement, status), sections, paragraph blocks with SHA-256, footnotes, tables, glyph repairs, removed page furniture, quality summary. Every entry gives its exact Markdown line range. |

Support files go outside the output folder, to `work/support/<English title>/` (for another output
folder `X`: `X-support/<English title>/`):

| File | What it is |
|---|---|
| `review.json` | What a person should check: pages with status `review` or `ocr`, open structure findings. |
| `pages/` | Page images of those pages. |

`convert-all` also writes `catalog.json`, which lists every bundle and marks bundles whose
source file is no longer in the input folder as `stale-or-orphan`.

How an AI should cite: find the passage through `structure.json` (section → blocks →
`markdown_lines`), quote those Markdown lines, and give the printed page
(`printed_pages`) or the PDF page. Quote `⟦OCR⟧` text only after checking the page image.

### What the converter does with a PDF

1. Reads the text layer with the primary reader; only pages whose fonts it cannot resolve
   fall back to the second reader.
2. Repairs mis-mapped font glyphs: curated rules in `config/glyph-profiles.yaml`, and
   readings learned for each glyph id from OCR votes across the book (see
   `structure.json` → `repairs.learned_glyphs`). Punctuation, digits and diacritics are
   never changed by learning.
3. Fills only the glyphs that are still unreadable, keeping every letter the text layer
   gives. Two OCR models (`ara`, `script/Arabic`) read the page, and when they differ the
   word's own crop is read again by both; a fill that at least two readings give (and no
   other fill as often) is taken as verified, a fill only one reading gives is marked
   `⟦OCR⟧`, and a glyph no reading fits becomes `⟦?⟧`. Words with digits keep the text
   layer's digits. Pages without a text layer are read by OCR.
4. Splits paragraphs by the book's own spacing: the gap between paragraphs is learned per
   book (`structure.json → quality.summary.typography.paragraph_gap_ratio`; 1.5 lines when the book shows
   no separate paragraph spacing). A full-width line that ends mid-sentence always runs on.
5. Finds headings, footnotes, running headers/footers, page numbers and printed folios
   with the v17 structure scanner.

Options: `--ocr auto|all|sample|none` (auto/all: every page is checked against OCR, cached in
`work/cache/ocr-words`; sample: every page up to 120 pages, otherwise 40 sampled pages plus
problem pages, for quick drafts), `--reader auto|primary|second`, `--title-ar`, `--author`,
`--page-images review|all|none`, `--force` (replace an existing bundle),
`--heading-pattern` (DOCX only). `validate BUNDLE` checks a bundle; `catalog OUTPUT_DIR`
rebuilds the catalogue. English titles for files in `input/` are in `config/titles.yaml`.

Tools are found automatically (`doctor` shows them): Poppler (an Xpdf `pdftotext` that
Git for Windows puts on PATH is skipped), Tesseract with `ara` and `script/Arabic`
(put `tessdata_best` models in `<tessdata>/best/` for better OCR), and Pandoc (system
or the bundled `pypandoc-binary`). `BOOK_TESSERACT`, `BOOK_PDFTOTEXT` and
`TESSDATA_PREFIX` override the search.

### Fixing a hard PDF in one command (`scripts/fix-pdf.py`)

```powershell
uv run scripts/fix-pdf.py 'C:\Books\كتاب.pdf' --title-en 'My Book'
```

It converts the book, finds or creates its correction file in `config/corrections/`, writes
draft text, heading and paragraph fixes to `work\support\My Book\`, and lists the pages to look at.
Check the drafts against the page images, copy the right entries into the correction file, and
run the same command again to rebuild with them. The steps it runs are also available one by
one in `scripts/correct.py`:

### Fixing a hard PDF step by step (`scripts/correct.py`)

Some PDFs keep a few mistakes that no automatic rule can safely fix: a letter missing from the
text layer, `⟦?⟧` inside a printed word, a bold plan item taken for a heading, a calligraphic
title page with no text. Each book gets one correction file in `config/corrections/`, bound to
the PDF's SHA-256 and applied by `book.py` on every conversion, after all automatic repairs
(never to whole OCR lines; an `⟦OCR⟧` word is replaced by naming it with its markers). Kashida
does not matter when matching (`بالرفض` finds `بالرفـــض`). `correct.py` drafts it; you check
every entry against the page image.

```powershell
uv run scripts/correct.py init 'output\My Book'
```
```powershell
uv run scripts/correct.py suggest 'output\My Book'
```
```powershell
uv run scripts/correct.py headings 'output\My Book'
```
```powershell
uv run scripts/correct.py paragraphs 'output\My Book'
```
```powershell
uv run scripts/correct.py check 'config\corrections\my-book.yaml' --pdf 'C:\Books\كتاب.pdf'
```
```powershell
uv run scripts/correct.py rebuild 'output\My Book'
```

- `init` creates the correction file; `suggest`, `headings` and `paragraphs` write drafts to the book's
  support folder `work/support/<title>/` (entries marked `review: true`); copy the checked entries into the correction file.
- The file holds `corrections` (`page`, `find`, `replace`; `transcribed: true` marks a
  replacement read from the page image, e.g. a verse in a Quranic glyph font), `headings`
  (`page`, `text` = the start of the line, `role: body | heading`, optional `level: 2-6`), `paragraphs` (`page`, `text` = the start of the line, `action: break`
  when a new paragraph starts there or `join` when the line runs on from the one above; the
  draft lists lines where spacing and punctuation disagree), `supplied` (text that is only drawn,
  transcribed from the page image: `page`, `lines`, `basis`, and `replace_page: true` or
  `before: <text on the page>`, emitted between `⟦TRANSCRIBED⟧ … ⟦/TRANSCRIBED⟧`), `glyphs`
  (`font` without its subset tag, `gid`, `text`, `basis`: the reading of one font glyph that the
  text layer maps wrongly or not at all, such as a ligature given only its last letter or an
  unmapped shadda+tanween mark; checked on marked page crops; given to the PDF reader and applied
  to every occurrence), `title_ar` and `authors`. Examples:
  `config/corrections/types-of-administrative-decisions.yaml`, `config/corrections/judicial-protection.yaml`,
  `config/corrections/effect-of-breach-of-good-faith-in-the-contract-negotiation.yaml` (glyphs).
- `rebuild` finds the source PDF by its SHA-256 (in `input/`, or `--input DIR`) and converts it
  again into the same bundle. Everything applied is listed in `structure.json → repairs`.

Font-wide defects belong in `config/glyph-profiles.yaml` instead (single glyphs, or word-start
glyph sequences such as the AXt «ل + إ + لا» → «للإ» rule).

`convert.py` and `convert-text.py` now run this converter too; add `--legacy` (or
`--review` / `--ocr-page` for PDFs) to get the old page-dump converter described below.
The strict v17 route (`pipeline.py`) is unchanged.

Tests: `uv run --no-project --python .venv\Scripts\python.exe -m unittest discover -s tests`
(set `SLOW_OCR=1` for the full Moral damage golden test).

---

# Legacy page-dump converter (schema v2)


## Convert a local PDF in one command (legacy)

Open PowerShell in this project folder. Give the converter a PDF and its English
title. UV installs the declared Python dependencies on the first run.

```powershell
uv run scripts/convert.py 'C:\Books\my-book.pdf' --title-en 'My Book' --legacy
```

The legacy converter creates `work/legacy/My Book/` in the project folder, with `My Book.md` and `structure.json`
at the top level. `_support\` holds the original PDF copy, page images, and `review.json` for
manual verification. The index records each page's text review status.
Use `--output` to choose a different new folder. The converter refuses an
existing output directory, and any folder inside `output/`: that folder is the AI vault and holds
only route C bundles (no `_support` folders). If the PDF already has an English filename, the
converter uses that filename as the title when you omit `--title-en`.

The two native readers work without Tesseract. For image-only and mixed pages,
install Tesseract locally with both `ara` and `script/Arabic` language data. If
necessary, set `BOOK_TESSERACT` to the executable and `TESSDATA_PREFIX` to its
language-data directory. OCR runs locally. The default OCR layout is automatic.
Use `--ocr-psm 6` for uniform text blocks or `--ocr-psm 11` for sparse text.
If a page's digital text reads incorrectly, use `--ocr-page 7` to OCR PDF
page 7 even though it has a text layer. Repeat the option for other pages.
Pages flagged for review should be compared with their images before relying
on exact wording. Reader agreement alone cannot detect faulty PDF character maps.

To rebuild the judicial apprenticeship sample with the transcriptions checked
against its page images:

```powershell
$pdf = Get-ChildItem -LiteralPath samples -Filter '*.pdf' |
    Where-Object Name -Like 'أسس الملازمة القضائية*'
uv run scripts/convert.py $pdf.FullName --output 'work/legacy/judicial-rerun' `
    --title-en 'Foundations of Judicial Apprenticeship in Criminal Courts' `
    --review 'samples/judicial-apprenticeship-review.yaml'
```

For your own corrections, use that YAML as a format example. Set `sha256` to
the hash in your bundle's `structure.json` under `source_pdf.sha256` and put the complete corrected Markdown
for each reviewed page under `pages`, keyed by its 1-based PDF page number.
Rebuild into a fresh directory. The script checks the hash and labels supplied
transcriptions in the report. The sample's first three contents links lead to
sections present in the supplied 12 pages. The other entries retain their
printed page numbers and wording.

`structure.json` includes the section index, PDF page anchors, inclusive
1-based Markdown line ranges, tables and linked notes, plus PDF bookmarks
where present. Sections follow the explicit Markdown headings. If the
conversion has no explicit headings or PDF bookmarks, the page index still
works. Printed labels come from the PDF or the review file's optional
`page_labels` mapping. Compare the stored Markdown SHA-256 with the file's
current hash before using line ranges after manual edits.

To keep an automatic bundle as evidence and apply a separate page review, run:

```powershell
uv run scripts/apply-review.py 'work/legacy/My Book' --review 'C:\Books\review.yaml'
```

This review format binds both `source_sha256` and `markdown_sha256` to the draft.
Under `pages`, provide full reviewed Markdown by 1-based PDF page number. An
empty string records a page checked as visually blank. The output goes to a new
folder outside `output/` (by default `work/legacy/My Book-reviewed/`), keeps the draft Markdown and machine review under `_support`, and
rebuilds the navigation index. The Civil Transactions commentary sample includes
an example review at `samples/civil-transactions-commentary-review.yaml`.

## Configure and verify a vault document

A local, review-driven Python workflow implementing `Book-convert-task-ar-en.md`.
Each configured document produces one self-contained Markdown file. The supplied
research paper is a test fixture, not a production document or a parser template.

## Run with UV

Run these PowerShell commands from this project directory. They use the existing
Python 3.12 environment and prohibit managed Python downloads:

```powershell
function book-python {
    & "$env:USERPROFILE\.local\bin\uv.exe" run --no-project --no-managed-python --no-python-downloads --no-sync --python .venv\Scripts\python.exe @args
}
book-python scripts/pipeline.py preflight
book-python scripts/pipeline.py discover --source 'C:\path\to\supplied-folder'
```

Preflight records actual package, Poppler, Tesseract and model versions in
`work/session/preflight.json`. It requires Python packages `pdfplumber`,
`pdfminer.six`, `PyMuPDF`, `python-bidi`, `fonttools`, `PyYAML`, `markdown-it-py`
and `mdit-py-plugins`; Poppler's `pdftotext`, `pdftoppm`, `pdfinfo`, `pdffonts`;
and installed Tesseract models `ara` and `script/Arabic`. It installs nothing.
Set `BOOK_PDFTOTEXT`, `BOOK_PDFTOPPM`, `BOOK_PDFINFO`, `BOOK_PDFFONTS`,
`BOOK_TESSERACT` or `TESSDATA_PREFIX` when tool discovery needs explicit paths.

## Configure a document

Inspect the discovery inventory and source title before proposing an identity:

```powershell
book-python scripts/pipeline.py configure --source 'C:\path\source.pdf' --doc Example-document --title-ar 'عنوان المصدر' --title-en 'Source title' --doc-type research
book-python scripts/pipeline.py scan --doc Example-document
book-python scripts/pipeline.py build --doc Example-document
book-python scripts/pipeline.py verify --doc Example-document
book-python scripts/pipeline.py publish --doc Example-document
```

`configure` copies source bytes to `input/<doc_id>/` and records SHA-256 in
`config/documents/<doc_id>.yaml`. Original filenames are preserved. Configuration
supports ordered `source_files` with `role: part` or `role: compare`, and inclusive
`pages: [first, last]` ranges. Comparison sources produce difference notes and
never supply wording to the main text. Arabic titles remain source text;
English identities are proposals marked in the configuration.

`build` executes two builds with an empty cache before the second. Staging is
`work/staging/<doc_id>.md`; existing vault files are untouched. `verify` rereads
the source through separate pdfplumber and PyMuPDF readers and parses Markdown
independently. `publish` verifies again, preserves any previous vault file under
`work/recovery/`, then replaces `vault/<doc_id>.md` only after all gates pass.
Re-ingestion records unit and word differences in `work/reports/`.

`--all` processes configured documents individually and continues after a blocked
document. With no configurations it prints `no document configured` and exits 0.

## Review evidence

Internal scans, source line provenance, font audits, renders, OCR readings,
review queues and reports stay under `work/`. Visual decisions belong in
`work/review/<doc_id>.yaml`, bound to source hashes, stable item IDs, actual
observed text, outcomes and source crops. Source-bound paragraph choices and
per-font glyph/bracket decisions are recorded separately from extracted text.
Changed source bytes invalidate prior review decisions. Rendering a crop does
not approve it.

Scanning now generates font atlases and source-page images automatically. Builds
also produce complete block crops and `work/review/<doc_id>-candidates.json`.
These are review candidates, not approvals.

For an unusable text layer, `calibration.pages` can explicitly set
`force_ocr: true` on selected file pages. Source-specific calibration belongs
under `calibration.sources`, keyed by the original filename. Visually verified
OCR fixes use `ocr_corrections`: each record supplies the file SHA-256, page,
line bounding box, exact observed OCR text, corrected `text`, inspected `crop`,
`outcome`, and `status: resolved`. An `action: insert` can restore a line both
models omitted, with an empty observed string and a non-overlapping source box.
Original model readings remain available; corrections still require review.

Digital PDFs use atomic glyph ordering, embedded-font evidence, Arabic mark
placement and paragraph-context bidi checks. Image-only, damaged-text and mixed
pages use local dual-model OCR. Tables, columns, rotations, hidden text,
non-numeric footnotes and deep heading trees have dedicated handling. Ambiguous
layout, uncertain OCR, unmapped glyphs and missing visual outcomes remain review
items. A finite regression suite does not establish correct extraction for every
possible Arabic PDF. No unresolved wording is silently accepted.

## Tests

```powershell
book-python python -m unittest discover -s tests
book-python scripts/pipeline.py fixture
$env:SLOW_OCR = '1'
$env:FULL_SAMPLES = '1'
book-python python -m unittest discover -s tests
```

The sample fixture uses a temporary project, normal stages, byte-checked source
copies and recorded visual outcomes. Its preview stays under `work/staging/`;
it is not published to `vault/`. The independent 122-page Civil Transactions Law
fixture tests article numbering, hierarchy, duplicate bodies and double strikes.
Fixture PDFs are ignored by Git. The sample becomes a golden expected Markdown
only after the user's review, as required by the task prompt.

## Remaining edge cases

The user requested delivery with minor issues left for testing on additional
PDFs. Complex scanned tables, footnotes in merged HTML tables or title-page
material, and unusual annotation or back-matter boundaries need further corpus
testing. Treat failures or open review items as document-specific work; the
current tests do not prove that every possible Arabic PDF converts correctly.

Markdown is checked using markdown-it with tables and footnotes. Live GitHub link
navigation and Obsidian rendering require separate checks. Obsidian may render
Markdown within an HTML RTL wrapper differently; retain the specified wrapper
and verify the target renderer before relying on its presentation.
