# Project Summary and Task and Goal

**Project** `Codex-Book-Convert`  
**Workspace** `C:\Users\rubaie\Projects\Codex-Book-Convert`  
**Handoff date** 2026-11-11, Asia/Riyadh

## Project goal and task

Build and operate a local, reusable UV/Python workflow that turns supplied Arabic PDFs into searchable, source-faithful Markdown. Preserve the Arabic wording, reading order, hierarchy, page references, and footnotes where the source and verification support them. Use the supplied documents as the text authority. For verbatim use, compare uncertain output against the original page images and record the correction.

The working task expanded into processing named files **one by one in the listed order**, saving the results in this project's `output/` folder, and extending the scripts when real inputs exposed a gap. A later request added DOCX conversion and packaging of existing Markdown. Use the English book title for output names, preferably a descriptive translation of the title printed inside the source. Retain the Arabic title and text in the Markdown. Keep source files, previous drafts, and review evidence when applying corrections.

## Original task prompt and later decisions

The original [Book-convert-task-ar-en.md](Book-convert-task-ar-en.md) is v17 of the Arabic PDF to single Markdown specification, revised from v16. It defines discovery and source identity, SHA-256 hashes, glyph-based extraction, Arabic and Unicode rules, source hierarchy, stable IDs, linked indexes, source footnotes, YAML front matter, and acceptance checks. It specifies independent native readers, rendered-page review, deterministic builds, mutation tests, and a guarded publish step. It also records approved normalization rules and requires uncertainty to be traceable to source evidence. The PDF is the authority for extraction. Legal interpretation, updating the law, and merging amendments are separate work.

| Decision | Original v17 specification | Later workflow requested in this thread |
| --- | --- | --- |
| Main output | One self-contained `vault/<doc_id>.md` per configured document | One English-titled Markdown per bundle in `output/<English title>/`, with `structure.json` beside it |
| Supporting files | Scans, renders, and review data under `work/` | Byte-identical source and available page images, OCR readings, and correction evidence in each bundle's `_support/` |
| Acceptance | Staged verification before publishing through `pipeline.py` | Batch conversions may be delivered as reviewable drafts. Keep page-level status and create a separate corrected copy when needed |
| Input types | Arabic PDFs | PDFs through `convert.py`, with a separate `convert-text.py` for DOCX and existing Markdown |
| Names | Hyphenated English IDs for the strict vault route | English book titles, including spaces, for the everyday bundle route. Arabic source titles remain in the document |

The user authorized delivery with documented residual errors and deferred edge cases. That decision applies to delivery of the converter and drafts. Verification still governs any claim that wording is exact. The moral-damage fixture was reviewed under delegated judgment. Its expected snapshot has no recorded user approval of the exact bytes. See the [delivery scope](work/session/delivery-scope.md) and [sample review direction](work/session/sample-review-direction.md).

## Programming languages and technology

| Technology | Role in this project |
| --- | --- |
| Python 3.12.10, UV, and PowerShell | Python implements the readers, converters, review tools, and tests. PowerShell runs the Windows workflow. UV 0.13.1 was observed in this workspace. The strict route uses the existing `.venv`. The later standalone commands declare their own dependencies using PEP 723. |
| pdfplumber 0.11.10 and pdfminer.six 20260107 | Primary PDF reading based on glyph geometry and layout. |
| PyMuPDF 1.28.2 | Independent native glyph reading, text tracing, page rendering, bookmarks, and image inspection. |
| fontTools 4.67.0, python-bidi 0.6.11, Unicode, and regex | Embedded font cmap and glyph analysis, Arabic ligatures and marks, mixed-direction text, and character checks. |
| Tesseract 5.5.3 with `ara` and `script/Arabic`, plus Pillow | Local OCR for scanned, garbled, and mixed pages, with two model readings and visual evidence. Pillow handles page and crop image work. |
| Poppler | PDF metadata, font inventory, page rasterization, and an additional text opinion in the strict workflow. The saved preflight records Poppler 26.07.0 and 26.09.0 executables. |
| Pandoc 3.9 via pypandoc-binary 1.17, DOCX/OOXML | Word-to-Markdown conversion, preserving body text and list structure on the two tested documents. Running header and footer text is recorded separately when present. Existing Markdown is copied byte for byte. |
| Markdown, HTML, JSON, and YAML | Markdown is the readable output. HTML supports mixed-direction text, emphasis, and some tables. JSON holds navigation and evidence. YAML holds document configuration and source-bound review decisions. |
| markdown-it-py 4.2.0, mdit-py-plugins 0.6.1, PyYAML 6.0.3 | Markdown parsing and round-trip checks, footnote support, and YAML configuration and review records. |
| SHA-256, unittest, and Git | Source and output identity, regression and mutation checks, and local repository history. |

Java and Go were permitted if needed. The implemented converter and review workflow use Python and the native tools above. The old [technology inventory](tools-packages-programs-technologies.txt) covers three adjacent law projects and includes technologies mentioned in their files. Use this project's [saved preflight](work/session/preflight.json) and script dependency declarations to identify its own runtime. The v17 prompt names a separate Word-based law vault as read-only prior art and permits a copy of its Civil Transactions fixture. Its workspace and publication results belong to that project.

## Scripts and how to run them

Run these commands from the project root. Use a new destination when repeating a conversion.

```powershell
uv run scripts/convert.py 'C:\Books\source.pdf' --title-en 'English Book Title'
uv run scripts/apply-review.py 'output/English Book Title' --review 'C:\Books\review.yaml'
uv run scripts/convert-text.py 'C:\Books\source.docx' --title-en 'English Document Title'
uv run scripts/convert-text.py 'C:\Books\source.md' --title-en 'English Document Title'
```

- [`convert.py`](scripts/convert.py) produces the PDF bundle. It reads native text, handles layout, sends eligible pages to local OCR, records review status, and generates the Markdown and page index. `--ocr-page N` forces OCR on a selected physical PDF page.
- [`apply-review.py`](scripts/apply-review.py) checks the source PDF and draft Markdown hashes, applies page transcriptions from YAML, and rebuilds the index in a new `-reviewed` bundle. An empty reviewed page records a visually blank page. Its review format is different from the source-only `--review` option on `convert.py`.
- [`convert-text.py`](scripts/convert-text.py) handles DOCX and Markdown. Its structure index records headings by line, without inventing PDF pages for these formats.
- [`pipeline.py`](scripts/pipeline.py) implements the original strict route with `preflight`, `discover`, `configure`, `scan`, `build`, `verify`, `publish`, `report`, and `fixture`. Use the exact UV template in [README.md](README.md) for that route. The [usage guide](useme.txt) covers the everyday commands and review examples.
- Supporting code includes `primaryreader.py`, `secondreader.py`, `layout.py`, `structure.py`, `bookindex.py`, `ocr.py`, `ocrreview.py`, `verifier.py`, `provenance.py`, and `comparison.py`. `paintcoverage.py` narrows the visibility check for disconnected table-grid strokes. `scanlayer.py` directs full-page scans with entirely invisible text layers to OCR when OCR is available.

## Session history and evidence

| Session or milestone | Result and evidence |
| --- | --- |
| 2026-11-07, tools and packages inventory | Recorded tools, languages, programs, and paths from adjacent law projects. See the [workspace inventory](tools-packages-programs-technologies.txt) and the memory rollout for the original deliverable. The current file is shorter than the size recorded in the rollout, so the historical size describes that delivery only. |
| Original v17 implementation and fixture delivery | The 15-page moral-damage fixture passed A1–A12 with zero open items, 22 divisions, 33 footnotes, and 14 rejected mutations. The historical full test run passed 124 tests with zero skips. The independent Civil Transactions fixture exercised 122 pages and 721 articles through both readers. See the [delivery report](work/reports/final-delivery-report.md), [manifest](work/reports/delivery-manifest.json), and [fixture result](work/fixture-results/result.json). |
| Everyday bundles and review workflow | Added English-named bundle output, the section/page index, the isolated `_support` directory, and additive review. The 12-page judicial apprenticeship sample exercised a 14-row table, 10 footnotes, and a flowchart. The 20-page Civil Transactions commentary excerpt exposed decorative OCR errors, hidden production text, a missing attribution, and doubled lines. See the [workflow handoff](work/session/uv-converter-handoff-2026-11-09.md). These excerpts are separate from later full input books. |
| Full Civil Transactions commentary and obligation maps | The 490-page commentary bundle includes 17 visually reviewed text pages, 64 blank pages, 19 reader-agreement pages, and 390 pages flagged for review. Its reviewed heading index covers the first 20 pages. The 34-page obligation maps bundle retains the diagrams as page images. See the [commentary report](output/Commentary%20on%20the%20Civil%20Transactions%20Law/_support/full-conversion-report.md) and [maps index](output/Maps%20of%20the%20Legal%20Sources%20of%20Obligations/structure.json). |
| Sequential PDF batches | Verified the 9-file batch with 518 pages, the 2-file administrative batch with 106 pages, and the expanded 6-file batch with 484 pages. The two administrative files recur in the expanded batch. These counts describe runs and should not be added as distinct documents. See the [nine-file report](work/reports/uv-nine-pdf-conversions.json), [two-file report](work/reports/uv-two-administrative-pdf-conversions.json), and [six-file report](work/reports/uv-six-pdf-conversions.json). |
| DOCX and existing Markdown | Converted *The Concept of Obligation in Law* and *Islamic Legal Maxims*. Checked their Word body text and list structure against the Markdown. Packaged *Verses on Injustice* byte for byte. |
| Three-book PDF batch and title correction | Converted 407, 123, and 239 pages in order and used the actual cover titles in the three bundles. The last book routed 228 pages with invisible embedded text to OCR. The first book had seven blank pages without text, and eleven pages without text in the last book showed only sparse scan marks. See the [three-book report](work/reports/uv-three-pdf-conversions-qadeda.json). |
| Current handoff verification, 2026-11-11 | The ordinary UV unit-test run executed 127 tests with 6 configured skips and no failures. This is a separate run from the historical full suite with slow OCR and full fixtures enabled. |

## Current inventory and accuracy

The current `output/` inventory contains **27 complete bundles for 23 distinct inputs**. There are 24 PDF bundles, two DOCX bundles, and one Markdown bundle. Four PDF sources have both an automatic draft and a corrections-bearing copy. The 20 distinct PDF inputs account for **2,295 source pages**. Counting both versions where present gives 3,206 PDF page entries. All 27 bundle source and Markdown checksums match their indexes. Every current input matched a bundle source hash, and every indexed PDF page image exists.

Counting one copy per PDF source, using the corrections-bearing copy where available, the current indexes record 2,186 `review-needed`, 19 `visually-reviewed`, 71 `visually-blank`, and 19 `native-readers-agree` pages. These labels describe the review evidence attached to those outputs. The verified 15-page strict fixture is a separate artifact from the later automatic bundle on the same topic.

A random audit of three short input/output pairs found that page coverage and checksums did not settle text accuracy. The Formal Notice draft had stray cover OCR, nine null characters, and joined text in legal tables. The Pleadings and Memoranda Worksheet misread words on page 5. The checked passages in the moral-damage draft were broadly readable, with only the sampled passages inspected. Complex scanned tables, footnote placement, calligraphy, damaged font maps, and mixed Arabic/Latin layout remain important review cases. Local Markdown parsing was exercised. Live GitHub navigation and Obsidian rendering remain unverified.

For the next conversion, use the project `output/` default, verify the source and Markdown hashes and page coverage, and review flagged wording against `_support/pages/` before citing it verbatim. Use `apply-review.py` for any source-checked correction and retain the automatic bundle. A strict vault publication is a separate acceptance step. The current workspace has no `vault/` publication directory.

## Memory and handoff references

- The project-scoped memory note is `extensions/ad_hoc/notes/2026-11-09-book-convert-uv-workflow.md` in the Codex memory vault. It records the default output location, the two AI-facing files, and the additive correction preference.
- The sequential conversion memory rollout is `rollout_summaries/2026-11-08T19-48-51-BW5Y-codex_book_convert_sequential_uv_pdf_batches.md`. It belongs to thread `01a1bcb4-db0d-7002-baeb-67d48ad09802` and records the batches, cover naming decision, and accuracy audit.
- The adjacent-project inventory memory rollout is `rollout_summaries/2026-11-07T14-46-22-UcUt-extract_project_tools_and_packages_list.md`. It belongs to thread `01a1b679-91e8-7b00-9262-67dfe78d487d`.
- Skills applied across the project include using-superpowers, find-skills, PDF, qalam, modern-python, and verification before completion. The workspace prompt, code, reports, and preserved sources are the primary handoff evidence for the implementation.
