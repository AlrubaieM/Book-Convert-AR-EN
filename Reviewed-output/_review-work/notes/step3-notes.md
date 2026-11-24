# Step 3 notes — running the uv scripts and tests into `Reviewed-output/`

Run environment: PowerShell 7.6.10, uv 0.13.1 (C:\Users\rubaie\.local\bin\uv.exe), Python 3.12.10 .venv (system site packages), Tesseract at C:\Program Files\Tesseract-OCR (ara + script/Arabic), 4 CPUs.
PowerShell resolves pdftotext to Poppler (C:\Program Files\Poppler…); the Bash/Git shell resolves it to Xpdf 4.06 (C:\Program Files\Git\ucrt64\bin) — the exact trap spec §3 warns about; pipeline.native() trusts shutil.which first, so running from Git Bash would fail preflight ("Not Poppler").
Scripts: scratchpad/step3-conversions.ps1 (job A), step3-tests.ps1 (job B), run_convert_text.py (wrapper: convert-text.py has no --output). Logs: step3-conversions.log, step3-tests.log.
Codex evidence protected: fixture ran with `--root Reviewed-output/_checks/strict-route-fixture-root` (a copy of tests/fixtures + work/renders) so work/fixture-results, work/staging, work/session were not overwritten. PYTHONDONTWRITEBYTECODE=1 for all runs.

## Job B — tests (finished)
- Unit tests (README/spec uv template, `-m unittest discover -s tests -v`): **Ran 127 tests in 6.5 s — OK (skipped=6)**. Skips: 4×SLOW_OCR, 2×FULL_SAMPLES. Same count as the 2026-11-11 handoff. Default suite never runs real OCR or the 122-page Civil fixture.
- Strict v17 route `pipeline.py fixture` (moral-damage sample): **A1–A12 all PASS, RESULT PASS open=0**, 185.7 s; DOC pages=15 divisions=22 articles=0 footnotes=33; mutations rejected=14.
  - Output `…/work/staging/Moral-damage-compensation.md` is byte-identical to `tests/fixtures/expected/Moral-damage-compensation.expected.md`, LF endings, 373 lines.
  - It has what the everyday route lacks: real H1 title, `## الفهرس` linked TOC, 22 headings with stable IDs (h1, subtopic1-sec1…), 33 Markdown footnotes, furniture removed, paragraphs joined, «إِلَى اللَّهِ مِنَ» repaired (everyday output says «الَّلِّ»).
  - BUT: no structure.json (v17 says MD only), and it only works because a hand-recorded review file (tests/fixtures/review/Moral-damage-compensation.yaml, thousands of agent visual outcomes) exists for this exact PDF. It is not wired to convert.py and was never run on the real input books.
- Hygiene: tests read machine state `work/session/preflight.json`; full Civil test overwrites `work/cache/civil-*-latest.json`; stale pyc files from renamed modules (primary_reader, second_reader, order_check, render_review, test_*.pyc).

## Job A — conversions (finished 10:42, all exit 0 except the two intended refusals)
| Run | Result | Time |
|---|---|---|
| `convert-text.py` direct, DOCX, title "Islamic Legal Maxims" | REFUSED "Output already exists: …\output\Islamic Legal Maxims" — no `--output` option, so a DOCX/MD can never be re-run without renaming the title or deleting output/ | 2.4 s |
| `convert.py` moral-damage → Reviewed-output | 15 pages, 15 need text review | 35.3 s |
| `convert.py` moral-damage run 2 → _checks/determinism-moral-run2 | identical (see below) | 23.9 s |
| `convert.py` judicial (trimmed, 24 pp) | 24 pages, 24 need review; primary reader failed again (font mylotus) → single-reader text | 38.7 s |
| `apply-review.py` with Codex's review (work/reports/uv-six-pdf-review-3.yaml) on new judicial draft | REFUSED "Review hashes do not match" (correct guard) | 0.8 s |
| `convert.py` types (scanned, 38 pp) | 38 pages, all OCR, all review-needed; 76 fontTools "1 extra bytes in post.stringData array" warnings printed to the console | 451.8 s |
| convert-text DOCX with heading pattern «القاعدة [^:]+:» (wrapper) | 41 × H2, no H1 | 1.0 s |
| convert-text DOCX WITHOUT pattern (wrapper, _checks/docx-no-heading-pattern) | **0 headings, sections = []** → DOCX route has no structure by default | 0.9 s |
| convert-text MD (wrapper) | byte copy | 0.7 s |

### Determinism and reproducibility
- Moral run 1 vs run 2: .md, structure.json, review.json and all 15 page PNGs byte-identical → everyday route is deterministic.
- New vs Codex output for unchanged sources: .md and structure.json byte-identical for Moral damage, Types, Islamic Legal Maxims, Verses on Injustice. Only review.json differs (current code adds `invisible_scan_text` per page → Codex outputs came from an older convert.py, unversioned).
- ⇒ Every Step 2 defect (E1–E16) is reproduced by the current scripts; it is not a one-off Codex run problem.

### Trimmed Judicial input
- New PDF (24 pp, producer Adobe PDF Library 17.0) = pages 1–24 of the old 94-page source: page text identical for all 24 pages.
- The human correction for page 4 (calligraphic basmala, «visually-reviewed», 40 chars) cannot be re-applied: reviews bind to whole-file SHA-256 of source and draft; new automatic p4 is EMPTY (0 chars). Pages 16 and 24 (visually-blank in the old review) are again "review-needed".
- ⇒ Corrections are not portable across re-cut/re-saved sources even when the page content is identical; page-level content hashes would allow safe carry-over.

### Same defects in new output (from bundle_summary on Reviewed-output)
- PDF bundles: sections=0, objects=0, outline=0, printed_labels=0; 100% review-needed; CRLF in every .md/.json; HTML entities (Types: &quot;37 &#33;25 &#x27;17; Judicial: &#91;/&#93; 6 each; Moral: &quot;19); per-line spans; Moral H1 still the escaped filename with U+200E.
- Judicial (24 pp): readers agree 0/24; OCR on pages 2, 4, 16, 24; issue noise 377 connectors, 398 glyph-map, 198 bracket items for 24 pages.
- Types: readers agree 26/38 (meaningless: text came from OCR on all 38); 10,344 connector + 3,702 OCR low-confidence items.
