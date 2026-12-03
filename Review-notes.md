# Review notes: Arabic book conversion (PDF / Word to Markdown + structure.json + index)

Date: 2026-11-24. Reviewer: Claude Code (Opus 5.5).
Scope: Steps 1-3 of the review task. No project code was changed. Step 4 (fixes) waits for your command.

> **Note (2026-12-03):** the `Reviewed-output/` folder named below was removed after the full book set was converted into `output/` (the vault). It is still in git history: `git show cdbaf56:Reviewed-output/...` or `git checkout cdbaf56 -- Reviewed-output`.

Goal used as the yardstick, in your words: *"make scripts uv python that convert Arabic pdf word books into structured single md + json for structure json is the important and only way + index. That help ai to read and cite it. Verbatims"*.

---

## 1. Verdict

**The project does not meet the goal yet.** Every route writes one Markdown file per book, and the hashes and page map check out. Five problems stand in the way:

1. **PDF books (the main case) come out as page dumps.**
   - The Markdown has no real title, no headings, no paragraphs and no footnotes.
   - `structure.json` is only a page-to-line map: `sections`, `objects` and `pdf_outline` are empty in all 5 PDF bundles.
   - There is no table of contents and no catalogue across books.
2. **Verbatim fidelity depends on the font.**
   - Words correct: 99.7% (Moral damage), 94% (Invalid), 84% (Types), 79% (Judicial).
   - The errors are silent and fall on exactly what a citation needs: numbers, dates, footnote marks, the divine name, and whole dropped lines.
   - OCR text is not marked as OCR anywhere in the Markdown.
3. **The Word (DOCX) and Markdown routes keep the wording, but their index is thin.**
   - The index (schema v1) holds heading start lines only.
   - The DOCX headings exist only because of a regex that is recorded nowhere.
4. **The strict v17 route shows the right shape, but only in one narrow case.** `pipeline.py` produces a title, a contents list, 22 headings with ids, 33 footnotes, furniture removal and ligature repair. It does this only for its one test fixture, using a hand-recorded review file, and it writes no JSON.
5. **These are code defects, not a bad run.** Re-running the current scripts (Step 3) reproduced the Step 2 Markdown and JSON byte for byte.

## 2. Goal scorecard

| Goal element | PDF route `convert.py` | DOCX route `convert-text.py` | MD route `convert-text.py` | Strict v17 route `pipeline.py` |
|---|---|---|---|---|
| One Markdown file per book | Pass | Pass | Pass | Pass |
| Verbatim text | **Partial**: 79-99.7% of words correct, silent errors | Pass on wording; paragraph-edge spaces dropped | Pass (byte copy) | Pass, fixture only |
| Structure in the Markdown (title, headings, paragraphs, footnotes) | **Fail** | Partial: regex headings, no title | Pass (the source's own) | Pass, fixture only |
| `structure.json` as a citation map | **Partial**: pages only | Partial: heading start lines only | Partial: heading start lines only | **Fail**: no JSON |
| Index (contents list / catalogue) | **Fail** | Fail | Pass (the source's own contents list) | Partial: contents list, no catalogue |
| Cite by printed page | **Fail** for 2 of 3 books that print page numbers | n/a | n/a | Not shown |
| Uncertain or OCR text marked for an AI | **Fail** | n/a | n/a | Resolved by its review file (fixture only) |
| Reproducible, hash-bound | Partial: deterministic, but CRLF bytes | Partial: regex unrecorded, CRLF | Pass | Pass (LF) |

## 3. What was reviewed and how

**Inputs.** `input/` holds 5 files:
- 3 PDFs:
  - Moral damage, `fd3900d3…`
  - Types, `7132d01f…`
  - Judicial, trimmed by you to 24 pages, `596b63cc…`
- 1 DOCX: Islamic Legal Maxims, `b09b2d62…`
- 1 MD: Verses on Injustice, `b9edc9af…`

**Step 2: review of the existing `output/` (7 Codex bundles).**
- A quantitative scan with scratch scripts.
- A deep audit workflow (10 agents) that compared sampled pages with page renders at 300-1500 dpi and audited every `structure.json`.
- For each PDF bundle, an independent verifier re-read the print itself and tried to refute every claim. Results: 100 of 100 sampled errors confirmed; 33 of 34 systemic claims confirmed (one came back without a verdict); none refuted.
- The DOCX/MD audit and the JSON audit were single-agent passes. Their main facts match my own Step 2 scan: empty sections, CRLF, and the split schemas.

**Step 3: fresh runs into `Reviewed-output/`.**
- Ran the uv scripts on every input.
- Ran the 127 unit tests.
- Ran the strict-route fixture in a copied root, so Codex's evidence was not touched.
- Ran a determinism re-run and two refusal checks.

**Code review.** A high-effort pass over the 8 everyday-route scripts.

All working files are in [Reviewed-output/_review-work/](Reviewed-output/_review-work/); section 11 lists them.

## 4. Verbatim fidelity (deep audit, sampled pages against the print)

| Bundle | Pages checked | Words correct | Ready to cite | Main confirmed defects |
|---|---|---|---|---|
| Moral damage (15 pp, text layer) | 1, 2, 5, 11, 15 (~920 words) | **~99.7%** | No | Allah ligature «الَّلِّ» for «اللَّهِ» (p2); cover handles in swapped order; 42 header/footer lines; 33 unlinked footnotes; no headings; H1 = filename |
| Judicial (old 94-pp bundle; pp 1-24 = your trimmed input) | 1, 2, 5, 33, 60 + reviewed p4 | **~79%** (p1 4%, p2 20%, p5 97%, p33 77%, p60 96%) | No | whole-page OCR on p2 and 30 odd pages; cover, imprint and basmala missing; invented tanween; reversed number pairs; furniture; no footnotes |
| Types (38 pp) | 1, 3, 10, 20, 38 (~1,061 words) | **~84%** | No | whole-page OCR on all 38 pages of a born-digital PDF; ~40 of 796 lines dropped with no marker; «في» lost; no commas; no harakat; wrong citation numbers |
| Invalid (68 pp, orphan) | 1, 6, 20, 40, 68 | **~94%** | No | digits 1 and 2 turned into «(»; footnote marks «(((»; letters dropped at ligatures; fused footer |
| Islamic Legal Maxims (DOCX) | all 82 paragraphs | 100% of wording | Partly | 70 paragraphs lost edge spaces; headings from an unrecorded regex; no title |
| Verses on Injustice (MD) | whole file | 100% (byte copy) | Partly | index lacks ids; 138 verse/hadith items not indexed |

Where the native reader works (Moral damage), character fidelity is excellent: every kasra, shadda, tanween, digit and ﷺ matched the print. The large losses come from three pipeline decisions:
- the OCR replacement rule (ERR-02);
- the whole-book reader fallback (ERR-05);
- the second reader's handling of the mylotus font (ERR-04).

The fonts themselves are not what loses the text.

## 5. Errors

Each entry gives the evidence and its trace to the raw notes:
- `E#`: Step 2 note.
- `CR#`: code-review finding.
- `S3`: Step 3 note.
- `WF`: workflow audit.

Links open the code.

### Critical: blocks the goal

**ERR-01. The PDF route writes no document structure.** (E1, CR2, WF)
- **Where:**
  - [convert.py:85-107](scripts/convert.py:85) wraps every printed line in its own `<span>`; bold becomes `<strong>`.
  - [convert.py:174](scripts/convert.py:174) writes the H1 from the filename.
  - [convert.py:201](scripts/convert.py:201) writes one generated `## صفحة PDF N` per page.
  - [bookindex.py:48](scripts/bookindex.py:48) skips generated headings, so `sections` stays empty.
  - Footnote objects would need `pN-note` anchors that convert.py never writes.
- **Evidence:** 5 of 5 PDF bundles have `sections` 0, `objects` 0 and `pdf_outline` 0. The books visibly carry 6-32 headings and 24-164 footnote markers, and spec Appendix B lists 22 divisions for Moral damage.
- **Impact:** fails "structured MD + JSON + index". An AI can cite a PDF page, never a chapter, section or footnote.

**ERR-02. One bad glyph turns the whole page into OCR.** (E5, WF)
- **Where:** [layout.py:329-344](scripts/layout.py:329). If U+FFFD, `(cid:` or a private-use character appears anywhere on the page, *all* native lines are replaced by full-page Tesseract output.
- **Evidence, Judicial:** OCR replaced p2 and 30 odd pages from 33 to 93, triggered only by the decorative running-header font.
- **Evidence, Types:** OCR replaced all 38 pages, although the PDF is born-digital: InDesign plus iLovePDF, embedded fonts, no page images. `forced_ocr` and `invisible_scan_text` are 0, so the garbled-glyph rule alone did it.
- **Result in Types:**
  - 0 of 458 harakat kept.
  - 0 of 478 commas kept; they became «ء», «.» or «؛».
  - «في» kept once out of 207; it became `4`, `#` or `2#`.
  - About 40 of 796 printed lines dropped.
  - Wrong citation numbers, e.g. «ص323» for ص٤٢٧, «ص04» for ص٥٩.
- **Result on the Judicial OCR pages:**
  - All harakat lost.
  - «،» read as «»» (162 «»» against 8 «« »).
  - p91 shrinks from 1017 to 771 characters.
- **Impact:** native text that was nearly right is discarded. This drives the 84% and 79% scores.

**ERR-03. OCR text, dropped lines and fallback text are not marked in the Markdown.** (E5, CR5)
- **Where:** [layout.py:344](scripts/layout.py:344) swaps the lines silently. [convert.py:185-186](scripts/convert.py:185) records status only in the sidecar files.
- **Evidence:** the Types `.md` never says "OCR" and has no gap markers, although `review.json` holds 104 open "unread ink band" issues. `structure.json` says `review-needed` with no reason.
- **Impact:** an AI quoting the `.md` presents OCR errors as verbatim source text, e.g. «للطمن», «بإلغاكه», «الحديث 4 هذا», «إداريء».

**ERR-04. Numbers are corrupted in the mylotus font (Invalid).** (WF, my check)
- **Where:** the second reader, [secondreader.py](scripts/secondreader.py), as used by `convert.py`.
- **Evidence:**
  - 1237 «(» against 154 «)».
  - p68 prints ط٢، ١٤٢٧هـ - ٢٠٠٦م; the Markdown has «ط(، 7(4(هـ - 006(م».
  - p40 prints ٢٤/ ٦/ ٢٠٢٣م; the Markdown has «4(/3/6(0(م».
  - All 14 numbers on p68 are wrong.
  - The PDF text layer *does* hold the digits. PyMuPDF `get_text` shows «1هـ427» and «2م.006», stored out of order, so the converter loses information the file has.
  - Footnote marks (١) and (٢) become identical «(((» (160 runs).
- **Impact:** years, dates, case numbers and page references, the core of a legal citation, are wrong with no warning.

**ERR-05. One unresolved glyph drops the primary reader for the whole book, silently.** (E7, CR4, WF)
- **Where:** [convert.py:158-166](scripts/convert.py:158).
- **Evidence, the trigger:** Invalid failed on "page 6, font mylotus, CID 77". After that, every page of Invalid and Judicial came from the second reader alone: readers agree on 0 of 68 and 0 of 94 pages. Neither the `.md` nor `structure.json` says so.
- **Evidence, the second reader's own defects:**
  - Invented tanween: «لًا» 42 times, «الًا…» 24 times, doubled fathatan 16 times in Judicial, «أولًًا» 3 times in Invalid.
  - Number pairs reversed: «(276/2)» for ٢/ ٢٧٦, «(440-439)» for ٤٣٩-٤٤٠.
  - Letters dropped at Lotus ligatures: «كما يي» 13 times for «كما يلي», «المرتبة» for «المترتبة», «يشرط» for «يشترط».
- **Impact:** silent word changes inside quotable legal text, with no cross-check.

**ERR-06. Printed page numbers are not captured.** (E10, WF)
- **Where:** [convert.py:142](scripts/convert.py:142) takes labels only from PDF `/PageLabels` or a review file.
- **Evidence:**
  - Types: null on 38 of 38 pages, although each prints PDF page + 47 (p1 prints 48).
  - Judicial: null on 94 of 94 pages, although the folio equals the PDF page.
  - Only Invalid has labels (497-564).
  - Moral damage prints no folios, so null is correct there.
- **Impact:** an AI cites "page 1" where the book says page 48.

**ERR-07. Footnotes are not modelled.** (E4, WF)
- **Evidence:**
  - No bundle contains a single `[^`.
  - Moral damage: 33 notes appear as bold body lines with «( n)» marks.
  - Judicial: marks are plain or destroyed («”"»).
  - Types: marks became quote junk; note bodies are reversed («)1(»).
  - Invalid: every mark is «(((».
  - `objects` is `[]` in every bundle.
- **Impact:** a reader cannot tell which source supports which statement, and «المرجع السابق» cannot be resolved.

### Major

**ERR-08. Page furniture sits inside the quotable text.** (E4, WF)
- **Evidence:**
  - Moral damage: 42 lines, i.e. the header «المحامية / ربى بنت احمد الرسي» and «ترخيص رقم/ 441470» plus the contact footer, on 14 pages.
  - Invalid: about 3 lines per page, with the footer fused («محكمةالعدد»).
  - Judicial: page numbers; the «فهرس الموضوعات» tab on 88 pages; garbled headers («تاعو وملس سرهف»); 22 «][» ornaments.
  - Types: the footer with a wrong year (e.g. «281اه»).
- **Impact:** a sentence that crosses a page break picks up footer, header and footnotes in the middle. Example: Moral damage line 166 continues at line 181.

**ERR-09. The raw Markdown is HTML-escaped, line-broken text.** (E2, E3, CR1)
- **Where:**
  - [convert.py:92](scripts/convert.py:92) applies `html.escape` and numeric entities to `\ ` * _ ~ ! [ ]`.
  - [convert.py:94](scripts/convert.py:94) adds `<strong>`.
  - Lines are joined with two-space hard breaks.
- **Evidence:**
  - Entities: `&quot;` 19 times in Moral damage; `&quot;` 37, `&#33;` 25 and `&#x27;` 17 times in Types; `&#91;` 23 and `&#93;` 22 times in Judicial.
  - 318 `<span>` lines in Moral damage.
  - Sentences split mid-phrase.
  - Quran and hadith bold dropped.
- **Impact:** the bytes an AI reads are not the source characters, and exact phrase search fails across lines.

**ERR-10. A known Allah-ligature defect is detected but not repaired.** (E6, WF)
- **Evidence:** Moral damage p2 line 36 reads «إِلَى الَّلِّ مِنَ»; the hadith prints «إِلَى اللَّهِ مِنَ». `review.json` flags this exact glyph («للّ»). The strict route's fixture output has the correct «اللَّهِ».
- **Impact:** a corrupted divine name inside a hadith quotation.

**ERR-11. Title and metadata are wrong or missing.** (E9, CR6, WF)
- **Where:** [convert.py:174](scripts/convert.py:174) sets H1 = escaped filename. The DOCX route writes no H1. `structure.json` has no metadata keys.
- **Evidence:**
  - The Moral damage H1 is `# ‎التعويض\_عن\_…\_المحامية\_ربى`: an invisible U+200E, escaped underscores and a wrong ending. The printed title is «التعويض عن الضرر المعنوي في نظام المعاملات المدنية السعودي».
  - The DOCX Markdown never contains its Arabic title.
  - No bundle records title, author, journal, issue, date or converter version.
- **Impact:** an AI cannot name the work it is quoting.

**ERR-12. Front matter and calligraphy are lost.** (WF)
- **Evidence:** Judicial p1 holds only «105». p2 is OCR junk. p4, the basmala, is empty, because its glyph is a private-use character (KFGQPCBasmalah U+F057). Only the human review restored p4.

**ERR-13. The review queue is noise and the status cannot rank pages.** (E8, WF)
- **Where:** [convert.py:185-186](scripts/convert.py:185).
- **Evidence:**
  - 215 of 215 automatic pages are `review-needed`. In Moral damage the readers "agree" on only 1 page, because the test is exact whole-page string equality.
  - Invalid carries 13,969 joining-connector flags, all false positives on the sampled pages, while its real digit and ligature defects have no dedicated flag.
  - `review.json` is 0.24-6.2 MB per book, 15.9 MB in total.
- **Impact:** no person can work this queue, and "review-needed" carries no priority.

**ERR-14. CRLF line endings tie the hashes to Windows bytes.** (E11, CR3)
- **Where:**
  - [convert.py:206](scripts/convert.py:206) and [convert-text.py:113](scripts/convert-text.py:113) use `write_text` in text mode.
  - Pandoc runs with its default native line endings ([convert-text.py:53-54](scripts/convert-text.py:53)).
- **Evidence:** 6 of 7 `.md` files and every `.json` are CRLF.
- **Why it matters for the repo:**
  - `.gitattributes` says `* text=auto eol=lf`.
  - `Reviewed-output/` is not git-ignored; only `/output/` is.
  - Committing would therefore normalise the files and break every `markdown.sha256`.

**ERR-15. Two incompatible index schemas, and no published schema.** (E12, WF)
- **The v1 index (DOCX/MD):** each section has `{title, level, markdown_line}`.
- **The v2 index (PDF):** each section has `{id, parent_id, target, markdown_lines, pdf_page_range}`.
- **Other differences:**
  - The source key is `source` in v1 and `source_pdf` in v2.
  - Neither has a `$schema` link or a defined status vocabulary.

**ERR-16. DOCX structure depends on an unrecorded manual regex.** (E13, CR9, S3)
- **Where:** [convert-text.py:48-52](scripts/convert-text.py:48).
  - The level is hard-coded to 2.
  - Only paragraphs made purely of text and spaces are tested, so a bold label is skipped silently.
- **Evidence:** with «القاعدة [^:]+:» the run gives 41 H2. Without it, it gives 0 headings and `sections: []`. The pattern is stored nowhere: not in the bundle, `review.json` or `useme.txt`.
- **Impact:** the documented command cannot reproduce the bundle.

**ERR-17. Human corrections are lost when the source file changes.** (S3)
- **Where:** `apply-review.py` binds the whole-file SHA-256 of both the source and the draft.
- **Evidence:** your trimmed Judicial PDF has the same text as old pages 1-24, yet:
  - the page-4 basmala correction is refused ("Review hashes do not match");
  - new p4 is empty again;
  - p16 and p24 are back to review-needed.
- **Impact:** the guard is correct, but every re-save or trim throws away review work. There is no safe carry-over.

**ERR-18. Stale and orphan bundles go undetected, and there is no catalogue.** (E15, WF)
- **Evidence:** 3 of 7 bundles in `output/` no longer match `input/`:
  - Both Judicial bundles come from the old 94-page source.
  - Invalid matches no input at all.
- **The catalogue gap:** nothing maps Arabic title ↔ folder ↔ source hash ↔ route ↔ converter version.
- **Impact:** an AI can cite stale text, and the "index" part of the goal across books is missing.

**ERR-19. `convert-text.py` can only write to `output/<title>`.** (CR8, S3)
- **Where:** [convert-text.py:82-84](scripts/convert-text.py:82). There is no `--output`, unlike `convert.py`.
- **Evidence:** in Step 3 the direct run refused with "Output already exists", so the DOCX and MD were run through a wrapper.

### Minor

**ERR-20. Ids are positional and line numbers shift.** (E16, WF)
- v2 ids look like `p{page}-section-{n}` ([bookindex.py:87](scripts/bookindex.py:87)).
- In the `-reviewed` bundle, every line after p4 moved by +6.
- v1 has no ids at all, and Verses repeats «الآيات» and «الأحاديث» 6 times each.

**ERR-21. Text normalisation differs by route.** (E14, WF)
- The PDF route turns digits into Western digits.
- The MD route is a byte copy that keeps 409 Arabic-Indic digits, 80 ﷺ and ornate brackets.
- The DOCX output is not NFC: 5 clusters store shadda before the vowel.
- No index declares which normalisation it uses.

**ERR-22. An OCR timeout crashes the whole book.** (CR7)
- [ocr.py:150](scripts/ocr.py:150) calls `subprocess.run(timeout=180)`, but `TimeoutExpired` is never caught.

**ERR-23. Test gaps and test hygiene.** (CR10, S3)
- **Missing tests:** none for `convert.py`, `convert-text.py` or `apply-review.py`.
- **Thin tests:** [testbookindex.py](tests/testbookindex.py) uses synthetic headings only. The default suite skips real OCR and the full Civil sample.
- **Test side effects:**
  - Tests read machine state from `work/session/preflight.json`.
  - The full Civil test overwrites `work/cache/civil-*-latest.json`.
- **Leftovers:** stale `.pyc` files from renamed modules.

**ERR-24. Wrong `pdftotext` from Git Bash.** (S3)
- From Git Bash, `pdftotext` resolves to Xpdf 4.06 instead of Poppler.
- [pipeline.py:165](scripts/pipeline.py:165) trusts `shutil.which` first, so preflight fails with "Not Poppler".
- PowerShell resolves Poppler correctly.

**ERR-25. No converter version in the outputs.** (E-provenance)
- The existing bundles were made by an older `convert.py`: they lack the `invisible_scan_text` key.
- Nothing in a bundle records which version produced it.

**ERR-26. The strict v17 route is not connected.** (S3)
- `pipeline.py` passes A1-A12 on its fixture, but it needs a hand-recorded review file per book.
- It writes no JSON.
- There is no strict-route output for the real input books.

**ERR-27. Smaller items:**
- Moral damage p1 cover handles are in swapped order.
- Judicial contents-page entries are split from their page numbers.
- [scanlayer.py](scripts/scanlayer.py) skips rotated pages.
- Types prints 76 fontTools warnings.
- `python-bidi` is pinned but unused on the everyday route.
- The `-reviewed` bundle's `review.json` contradicts its own corrections and lacks the review file, reviewer and date.

## 6. Step 2 compared with Step 3

| Item | Step 2: existing `output/` (Codex) | Step 3: `Reviewed-output/` (run today) | What it means |
|---|---|---|---|
| Moral damage `.md` + `structure.json` | defects ERR-01 to ERR-14 | **byte-identical** | the defects come from the current code |
| Types `.md` + `structure.json` | OCR text, ~84% | **byte-identical**; 451.8 s run | same |
| Islamic Legal Maxims | 41 H2 via the regex | identical with the regex; **0 headings without it** | structure depends on a manual pattern |
| Verses on Injustice | byte copy | byte copy | unchanged |
| Judicial | 94-page bundle + `-reviewed` (p4 fixed) | new 24-page bundle; text identical to old pp 1-24; **p4 correction lost** | corrections are not portable |
| Invalid | orphan 68-page bundle | not re-run (no input) | stale/orphan output |
| `review.json` | older layout (no `invisible_scan_text`) | new key present | outputs carry no version stamp |
| Determinism | n/a | run 1 = run 2 byte for byte (md, json, PNGs) | good |
| Unit tests | Codex reported 127 OK | 127 run, OK, 6 skipped (OCR, full samples), 6.5 s | the everyday route is untested |
| Strict fixture | Codex reported pass | A1-A12 PASS, open 0, 185.7 s; output = expected file, LF | strict route proven only on its fixture |
| Guards | n/a | stale review refused; DOCX re-run refused | guards work; the DOCX refusal also blocks re-runs |

## 7. What works and should be kept

- **Deterministic output and SHA-256 binding.** Every bundle passes its hash, page-count, line-range and anchor checks (7 of 7).
- **Character fidelity of the native reader** when fonts map correctly: 99.7% on Moral damage, including full vocalisation.
- **Page anchors and line ranges** in `structure.json`: exact in every bundle.
- **The DOCX wording** (100%) and the **MD byte copy**.
- **The strict route's components**, all proven by the fixture: structure engine, footnotes, furniture removal, ligature repair and LF output.
- **The refusal guards** in `apply-review.py` and in the output-exists checks.
- **The `-reviewed` p4 basmala correction**, verified faithful.

## 8. Recommendations (in priority order)

These are recommendations only. Section 9 holds the choices that only you can make. Nothing gets built until you approve a design in Step 4.

### P0: define the contract first (structure.json v3 + Markdown rules)

`structure.json` is "the important and only way", so write its schema before touching code. Ship it as a JSON Schema file and give every route the same shape:
- **`document`:**
  - Arabic and English title, author, journal/publisher, issue and dates.
  - Source file name, SHA-256, kind (pdf/docx/md) and page count.
  - Converter name, version/commit and settings: heading rules, OCR model, book profile.
  - Normalisation: Unicode form, digits, line endings.
- **`pages`:**
  - PDF page and printed label, with the label's source (PageLabels / detected folio / offset).
  - Anchor and line range.
  - **Text source** (native primary / native secondary / OCR / human) and confidence.
  - A ranked status, an issue summary, and a content hash of the page's normalised text.
- **`sections` (a tree):**
  - Stable id, title, level, kind (باب/فصل/مبحث/مطلب/فرع/item/intro/conclusion/contents/references) and parent.
  - Anchor and line range, plus PDF and printed page ranges.
  - How it was detected (style / pattern / outline / manual).
- **`objects`:** footnotes (marker line ↔ note line), tables, and Quran/hadith references (the Verses file already has 141 consistent links).
- **`furniture`:** the header, footer and folio lines removed from the text, kept here so nothing is silently lost.
- **`gaps`:** unreadable or missing regions, matched by visible markers in the Markdown.
- **Catalogue:** a top-level catalogue file for the output folder, listing every bundle with its title, source hash, route and converter version, and whether it is stale against `input/`.

Markdown rules to fix in the same contract:
- **Title and paths:**
  - H1 = the printed title.
  - The contents list is generated from `sections`.
- **Body text:**
  - Real Markdown headings with explicit anchors.
  - Paragraphs joined across lines and page breaks.
  - `[^n]` footnotes.
  - No HTML entities in body text: escape only what would break Markdown, at line start.
- **Page boundaries:** page anchors that do not break paragraphs.
- **Uncertain text:** visible OCR and gap markers.
- **Encoding:** LF, UTF-8, and one documented normalisation.

### P1: text fidelity (the "verbatim" part)

1. **Replace OCR per line or region, not per page** (ERR-02). Keep native lines and send only the garbled lines or regions to OCR. Cross-check OCR against the native text instead of replacing it.
2. **Per-font glyph repair** (ERR-02, ERR-04, ERR-05, ERR-10):
   - Build remap rules for the broken fonts: Types «يف» → «في» and «اإل» → «الإ»; mylotus digits; Lotus «يلي» and «تر».
   - Fix the tanween the second reader invents (لا → «لًا»).
   - Reorder number pairs and ranges into reading order.
   - Port the strict route's Allah-ligature repair.
   - Store these rules in a small per-book "profile" that the bundle records.
3. **No book-wide reader fallback** (ERR-05). Decide per page, record which reader produced each page, and never fall back silently.
4. **Mark uncertainty in the Markdown itself** (ERR-03). OCR passages, dropped-line gaps and front matter in images all get a visible marker, plus a matching `pages[].text_source` / `gaps[]` entry.
5. **Better OCR where OCR is truly needed.** Use the Tesseract `tessdata_best` Arabic models instead of the fast ones. Map known calligraphy glyphs: the basmala U+F057 maps to its text. Otherwise mark a gap (ERR-12).
6. **Golden tests from the confirmed errors.**
   - Moral damage p2: the ligature.
   - Invalid p68: digits.
   - Types p20: dropped lines.
   - Judicial p60: tanween and number pairs.
   - Use the strict route's expected Markdown as a structural golden.

### P2: structure, from the print

1. **Headings.**
   - Detect them from layout (bold, larger size, centring, short line) plus the Arabic heading words and numbering (المطلب الأول، الفرع، أولاً…).
   - Seed and check them against the book's own printed contents page (فهرس الموضوعات) when there is one.
   - Reuse the strict route's division logic where it fits.
2. **Footnotes.** Find markers (superscript or small font) and note bodies (below the rule, smaller font), then link them as `[^n]` and as `objects`.
3. **Furniture.** Lines repeated in the top and bottom bands across 3 or more pages are furniture. `layout.py` already has band logic for images. Move them to `furniture`.
4. **Printed page labels.** Use `/PageLabels`, otherwise the folio detected in the header or footer, otherwise a verified constant offset (Types: +47). Always record which source was used (ERR-06).
5. **DOCX.** Use Word heading styles and outline levels when present. Otherwise use a recorded heading rule (pattern + level) saved in the bundle. Add `--output` (ERR-16, ERR-19).
6. **Stable ids.** Derive them from printed numbering or the title, not from page position (ERR-20).

### P3: review workflow

1. **Page-level content hashes**, so corrections carry over to a re-cut or re-saved source when the page text is unchanged (ERR-17).
2. **A ranked status vocabulary** that people can actually work through. Example values: `verified`, `auto-high`, `auto-low`, `ocr`, `blank`, `needs-review` with reasons. Drop flag families proven to be noise, such as the 13,969 joining-connector flags (ERR-13).
3. **A compact `review.json`.** No indentation; the summary goes in `structure.json` and details in the sidecar.
4. **Self-contained `-reviewed` bundles.** Include the review file, reviewer and date, and update `review.json` to match.

### P4: engineering hygiene

- **LF output everywhere:** `newline="\n"` and Pandoc `--eol=lf` (ERR-14).
- **Catch OCR timeouts** and record them as page issues (ERR-22).
- **Stamp outputs:** converter version and commit plus dependency-lock hash in every bundle (ERR-25).
- **Detect stale and orphan bundles** via the catalogue (ERR-18). Old bundles are archived or deleted only with your OK.
- **Tests:**
  - Add route tests for `convert.py`, `convert-text.py` and `apply-review.py`.
  - Add a JSON-Schema validation test.
  - Make tests independent of machine state (ERR-23).
  - Remove stale `.pyc` files.
- **Find Poppler by checking `pdftotext -v`, not by PATH order** (ERR-24).
- **modern-python lens, weighed against the spec.** The spec requires PEP 723 scripts run as `uv run --no-project --no-sync` with `unittest`, so keep that. Lower-risk improvements:
  - `uv lock --script` per script, for locked, reproducible dependencies.
  - `uvx ruff check` and `uvx ty check` as optional checks, with no `pyproject.toml` needed.
  - A move to `pyproject.toml` + pytest only if you want it.

### Architecture options for Step 4

| Option | What it means | For | Against |
|---|---|---|---|
| A. Fix `convert.py` in place | add structure, footnotes and furniture heuristics to the everyday route | simplest CLI; quick wins (LF, escaping, OCR rule) | duplicates logic the strict route already has; heuristics alone get no review |
| B. Generalise the strict v17 route | make `pipeline.py` work without a hand-recorded review file and add JSON output | proven Markdown shape (A1-A12); ids, footnotes, contents list | heaviest code path; today it depends on thousands of recorded visual outcomes per book |
| **C. Hybrid (my recommendation)** | one native-first engine: per-region OCR, glyph repair, and the strict route's structure, footnote and furniture components; a small recorded per-book profile; a ranked review queue; structure.json v3 from all routes | keeps what works in both routes; reproducible; reviews stay small | needs the v3 contract agreed first; a medium-size refactor |

## 9. Decisions needed from you before Step 4 (most important first)

1. **Route:** A, B or C (section 8)? I recommend C.
2. **OCR in the deliverable:** may OCR text ship if it is clearly marked, or must every OCR page be human-checked before a bundle counts as finished?
3. **Normalisation:** keep the source's digits (Arabic-Indic, as printed) or convert to Western digits as spec v17 says? Keep ﷺ and ornate brackets as single characters? Is NFC OK?
4. **Citation pages:** cite by printed page, PDF page or both? Should page markers be visible («ص ٤٨») or invisible anchors?
5. **Furniture:** drop it from the text and keep it only in the JSON, or keep it in an appendix?
6. **Human review:** will you (or an agent with page images) review the flagged pages per book, or must it be fully automatic with only a ranked list?
7. **MD route:** keep it as a byte copy, or bring it under the same Markdown rules and v3 index?
8. **Old outputs:** archive or delete the stale Judicial bundles and the orphan Invalid bundle? Nothing will be removed without your explicit OK.
9. **Spec conflict:** v17 says "Markdown only", but your goal makes JSON essential. My memory notes record that your goal wins; please confirm.
10. **Tooling:** stay with PEP 723 scripts + `unittest` (the spec), or add `pyproject.toml`, `uv.lock`, ruff and ty?

## 10. Skills used

| Skill | Use |
|---|---|
| using-superpowers | applied: skills checked before each step |
| find-skills | searched for Arabic PDF / RTL / structured-extraction skills; nothing strong found (`arabic-pdf`: 1 install; `arabic-rtl-fixer`: 118); the local `qalam` skill is the best independent check for Step 4 |
| brainstorming | applied to frame the open decisions (section 9); its rule "no building before an approved design" matches your stop before Step 4 |
| modern-python | used as a lens for P4, weighed against the spec's uv + PEP 723 + unittest rules |
| code-review (high) | 10 findings on the everyday-route scripts (CR1-CR10, all pre-existing) |
| workflow-authoring | deep Step 2 audit: 10 agents with adversarial verification |
| writing-plans | deferred: it comes after you approve a design in Step 4 |
| /goal | not an installed skill; the goal text above is used as the yardstick |
| data:write-query | not applicable: no SQL or data warehouse in this project |
| better-auth-best-practices | not applicable: no authentication in this project |

## 11. Artifacts

- **New bundles:** [Reviewed-output/](Reviewed-output/) holds Moral damage, Judicial (24 pp), Types, Islamic Legal Maxims and Verses on Injustice.
- **Checks in [Reviewed-output/_checks/](Reviewed-output/_checks/):**
  - `determinism-moral-run2`: the second run, byte-identical.
  - `docx-no-heading-pattern`: 0 headings without the regex.
  - `strict-route-fixture-root`: the strict v17 fixture run in a copied root.
- **Working files in [Reviewed-output/_review-work/](Reviewed-output/_review-work/):**
  - `notes/`: Step 2 and Step 3 notes.
  - `scripts/`: the PowerShell and Python helpers used.
  - `logs/`: the conversion and test logs.
  - `workflow/`: the deep-audit result and the agents' reports and check scripts. Page crops were left out.
- **Untouched:**
  - Codex's `output/`, `work/` and `tests/fixtures/`.
  - All `scripts/`.
  - `input/`.

---

## 12. Step 4: route C (hybrid) implemented, 2026-11-24

You chose route C and delegated the §9 decisions. Design, decisions and changes made while building: [docs/superpowers/specs/2026-11-24-route-c-hybrid-design.md](docs/superpowers/specs/2026-11-24-route-c-hybrid-design.md). Nothing is committed.

### What was built

- **One command for every format:** `uv run scripts/book.py doctor | convert | convert-all | validate | catalog` ([book.py](scripts/book.py)). `convert.py` and `convert-text.py` now call it; `--legacy` keeps the old converters. The strict v17 `pipeline.py` is unchanged apart from its tool search.
- **Tool discovery** ([booktools.py](scripts/booktools.py)): every `pdftotext` on PATH and in the usual folders is checked, and only Poppler is accepted. The Xpdf copy from Git is skipped (fixes ERR-24). Tesseract and its models (`best/` preferred) and Pandoc (system, or the bundled `pypandoc-binary`) are found too.
- **PDF engine** ([pdfbook.py](scripts/pdfbook.py)):
  - Reader fallback is per page and per font, never for the whole book (ERR-05).
  - One OCR word pass per page, cached ([ocrwords.py](scripts/ocrwords.py)).
  - **Glyph readings are learned from OCR votes** ([glyphvote.py](scripts/glyphvote.py)). Every rule must improve the match on the observed words, or it is dropped. Readable punctuation, digits and diacritics are never changed. Every rule and its use count is listed in `structure.json → repairs`.
  - Curated rules live in [config/glyph-profiles.yaml](config/glyph-profiles.yaml): the Allah ligature, the basmala glyph, icon fonts and ornament fonts.
  - Impossible diacritics are removed or moved, and each change is logged ([textfix.py](scripts/textfix.py)).
  - Only unreadable *words* are replaced by OCR, each marked `⟦OCR⟧…⟦/OCR⟧`, or by `⟦?⟧` when OCR found nothing there (ERR-02, ERR-03).
  - Headings, footnotes, furniture and printed folios come from the v17 scanner. Its footnote size ratio and heading typeface cue are learned from each book (ERR-01, 06, 07, 08).
- **Markdown and index** ([render.py](scripts/render.py), [textbook.py](scripts/textbook.py), [bundle.py](scripts/bundle.py)):
  - The Markdown has the source title, a contents list and section anchors.
  - Every page has an inline `<a id="page-N" data-printed-page="…">` anchor.
  - Footnote definitions follow their page's paragraphs.
  - No HTML entities or `<span>`s; LF line endings (ERR-09, 11, 14).
- **structure.json schema v3** for PDF, DOCX and MD ([schema/structure-v3.schema.json](schema/structure-v3.schema.json), ERR-15):
  - pages: printed label and its source, text source, OCR agreement, status, `content_sha256`;
  - sections: stable ids, parent, pages and lines;
  - blocks: each paragraph and footnote with its pages, lines and SHA-256;
  - also objects, repairs, removed furniture and a quality summary.
  - `validate` checks the schema, the hashes, every line range, heading lines, anchors and nesting.
  - `catalog.json` marks stale bundles (ERR-18).
- **DOCX:** headings come from Word styles, bold short paragraphs, or repeated labels such as «القاعدة …:», without a hand regex (ERR-16). `--output` and `--force` exist for every format (ERR-19).
- **Hygiene:**
  - an OCR timeout no longer crashes a book (ERR-22);
  - `structure.json` is byte-identical across reruns (checked twice);
  - 20 new unit tests plus a golden test on the Moral damage sample (`SLOW_OCR=1`); all 146 tests pass.

### Results on your inputs (`Reviewed-output/route-c/`)

| Book | Sections | Footnotes | Printed page labels | OCR letter agreement | Pages verified / review |
|---|---|---|---|---|---|
| Moral damage (15 pp) | 22 | 33 | none printed | 91.6 % | 14 / 1 |
| Judicial, trimmed (24 pp) | 33 | 21 | 20 (folio = PDF page) | 93.6 % | 17 / 4 (+2 blank, 1 unchecked) |
| Types (38 pp) | 13 | 44 | 38 (PDF page + 47) | 89.9 % | 28 / 10 |
| Islamic Legal Maxims (DOCX) | 41 | – | – | – | – |
| Verses on Injustice (MD, bytes kept) | 20 | – | – | – | – |

Before Step 4, the PDF bundles had 0 sections, 0 footnotes and no printed labels. Moral damage now has the same 22 divisions and 33 footnotes as the hand-reviewed v17 fixture, without any hand review. Types is no longer read by OCR: 4,003 glyph repairs come from 49 learned rules; only 49 unreadable words became marked OCR and 9 became `⟦?⟧`.

### Independent verification (two workflow rounds, page images vs Markdown, every claim re-checked by a second agent)

- **Round 1** (20 pages): 49 of 67 claimed text errors were confirmed. All were fixed:
  - comma → «.» learning;
  - whole-line OCR;
  - lam/alef rule interactions;
  - DOCX index off by one;
  - scanned pages emptied when OCR is missing;
  - rotated pages;
  - overlapping page ranges;
  - footnote ids.
- **Round 2** (18 fresh pages, 3,823 words):
  - **Moral damage:** 0 errors.
  - **Judicial:** 1 diacritic (fixed since); 3 omissions of calligraphic or vector art (title page, signature) and the printed contents page, which v17 policy removes.
  - **Types:** 21 errors. 5 sit inside marked `⟦OCR⟧` spans. Of the other 16, 7 are now fixed: «آخر» ×2, «آيل», «مبدآن», «أولاً» ×3. Still open: the «لإلا/لألا» class ×5, «قبولً», «فاعتب», «الستجابة», «رف⟦?⟧ضه».

### Known limits (honest list)

- **Types:** fixed in a follow-up (see "Follow-up" below). OCR inside `⟦OCR⟧` can still be wrong, especially numbers in footnotes; it is always marked.
- **Calligraphic or vector-drawn text** (title pages, signatures) is not in the text layer. Its page gets status `review` when OCR sees much more ink-text than the text layer has.
- **Structure:**
  - Some two-line titles are split (heading + plain line).
  - A few run-in labels and plan items are mis-levelled.
  - Some paragraph breaks are merged or split at line ends.
  - Headings and blocks are still exact and citable.
- **Number groups around «/» and «-»** keep the PDF's stored order (for example «352/5» for printed «(٥/ ٣٥٢)»). This displays exactly as printed in a right-to-left view and is explained in the Markdown legend.
- **OCR models:** only the fast Tesseract models are installed. Putting `tessdata_best` `ara` and `script/Arabic` in `<tessdata>/best/` would improve the OCR-marked text, and `doctor` reports this.

### Working files

- Step 4 notes, probe scripts and both workflow results: `Reviewed-output/_review-work/step4/`.
- The determinism check: `Reviewed-output/_checks/route-c-determinism/`.
- Caches: `work/cache/readers/` and `work/cache/ocr-words/`, both git-ignored.

### Follow-up: remaining Types errors fixed

- **«لإلادارة», «لألافراد» and the same pattern (17 words in total):**
  - **Cause:** AXt fonts draw «للإدارة» as ل + hamza letter + a «لا» glyph.
  - **Fix:** a word-start glyph-sequence rule in [config/glyph-profiles.yaml](config/glyph-profiles.yaml) turns ل + أ/إ/آ + «لا» into «للأ/للإ/للآ».
  - **Safety:** it applies only in AXt fonts and only when letters follow. The real «إلا» (24 in Types) has no leading ل and is untouched; «لألاء» is excluded.
- **«قبولً» → «قبولاً»:** a learned glyph reading now also applies to the same glyph carrying a diacritic, and the diacritic is kept.
- **Final correction pass, for mistakes no rule can fix (a letter missing from the text layer, ink the converter could not read):**
  - **Draft:** `uv run scripts/correct.py suggest <bundle>` lists suspicious words with their pages and writes a draft file.
  - **Book file:** each entry is checked against the page image and saved in [config/corrections/](config/corrections/), bound to the PDF's SHA-256.
  - **Applied last:** `book.py` applies it after every automatic repair, never to OCR-marked text, and reports each entry in `repairs.corrections`.
  - **Types:** 13 verified corrections, among them «فاعتبر», «الاستجابة», «الاستقالة», «رفضه», «القضية», «الشكل».
- **Result for Types:** `correct.py suggest` finds nothing left. 37 of 38 pages are now `verified` (was 28). 150 tests pass and the rerun is byte-identical.

### Follow-up: Judicial split headings and missing title page fixed

- **Split titles:** a title printed on two or three centred lines in the same title typeface is now one heading, joined with a space as paragraph lines are:
  - «المطلب الأول الحماية القضائية»;
  - «المطلب الثاني تعريف الضرر»;
  - «المطلب الثالث تعريف الدعوى الإدارية والتعويض ودعوى التعويض»;
  - «التمهيد (المفاهيم الأساسية) تعريف الحماية القضائية للمتضرر في القضاء الإداري السعودي».

  These lines are not joined:
  - label lines ending in «:»;
  - contents entries;
  - lines on the book's own title page.
- **Section titles in a title-only typeface:** a short centred line in that face is now a heading («مقدمة الجمعية»).
- **Printed contents pages without the «فهرس» header:** pages 6–8 continue the contents list. Any page made mostly of entries ending in a page number is now dropped like the first contents page; `structure.json` is the index. This removed 16 false headings that were already in the earlier version.
- **Missing title page:**
  - **Why:** the cover, title page, colophon and the centre's signature are drawn (calligraphy and artwork). Pages 1 and 3 had only «105» in the text layer, and OCR reads them as noise.
  - **Fix:** they are transcribed from the page images in [config/corrections/judicial-protection.yaml](config/corrections/judicial-protection.yaml) (`supplied`, bound to the PDF's SHA-256), together with the Arabic title and author.
  - **Output:** they appear between `⟦TRANSCRIBED⟧ … ⟦/TRANSCRIBED⟧`. Pages 1 and 3 have status `transcribed`, and every entry is listed in `repairs.transcriptions`.
  - **Title:** the H1 is now «الحماية القضائية للمتضرر في القضاء الإداري السعودي» (`title_source: correction-file`), and `document.authors` is «أنس بن عايد الجمعة».
- **Engine fix found on the way:**
  - A supplied or user-given title no longer drives the v17 cover detection. It had matched the part title on page 17 and moved pages 1–17 into the cover.
  - Supplied lines no longer shift the body-text calibration.
- **Checks:** Moral damage and Types are unchanged. All 5 bundles validate, the rerun is byte-identical, and 153 tests pass (3 new).
- **Still open in Judicial at that point (fixed in the next follow-up):**
  - «للنشر والتوزيع وطلبات النسخ:» on the colophon is a heading.
  - Two plan items under «خطة البحث» on pages 13–14 («الفصل الأول…», «الفصل الثاني…») are headings, because they are bold division labels.

### Follow-up: remaining Judicial false headings fixed, reusable fix tool

- **Plan lists:** after a «خطة البحث:» line, bold division labels and «الخاتمة:» are plan items, not headings.
  - **Where the plan ends:** at a blank page, a title-face, centred or display-size line, a repeat of a plan item, or after 4 pages.
  - **Judicial:** «الفصل الأول…», «الفصل الثاني…» and «الخاتمة:» on pages 13–15 are no longer headings.
  - **Moral damage:** its plan (and the real, centred headings after it) is unchanged.
- **Front-matter labels:** a bold line ending in «:» on a page with no body text is a label, not a section («للنشر والتوزيع وطلبات النسخ:» on the colophon).
- **Heading overrides in correction files:** `headings: [{page, text, role: body | heading, level}]`. Judicial uses one to keep the part title «التمهيد…» at level 2. Applied overrides are listed in `repairs.heading_overrides`.
- **`scripts/correct.py` is now the reusable uv tool for this type of PDF:**
  - `init` creates a book's correction file;
  - `suggest` drafts text corrections;
  - `headings` drafts heading overrides;
  - `check` validates the file against its PDF;
  - `rebuild` re-converts the bundle from its source, found by SHA-256.
  - On the previous Judicial bundle, `headings` flags all 9 false headings: 7 from the contents pages and 2 plan items. It flags none on the current bundles.
- **Result:**
  - **Judicial:** 16 sections, all real headings.
  - **Moral damage and Types:** unchanged.
  - **Checks:** all bundles validate, the rerun is byte-identical, and 155 tests pass.

### Verification round 3 (all five books) and fixes

The workflow re-checked every claimed error against the page images with a second agent (10 agents in total).

**Page text.** 27 PDF pages, 4,281 words compared word by word:

| Book | Words | Confirmed text issues | Of those, inside marked ⟦OCR⟧ text |
|---|---|---|---|
| Moral damage | 1,180 | 1 (a space before «:» that is in the PDF's text layer; kept verbatim) | 0 |
| Judicial | 606 | 3 | 0 |
| Types | 2,495 | 14 | 5 |

**Whole-book structure audits** (every section against the page images) also found:
- **Judicial:** heading levels under «التمهيد», a Quran verse stored as glyph codes, and a page tab left in the text.
- **Types:** 10 missed «الفرع …» headings, and 2 headings that swallowed the body text after them.
- **Moral damage:** one footnote definition placed before its reference.
- **DOCX/MD:** the bundles were clean.

**Fixed generically (engine):**
- **Heading-face lines in a smaller size.** A short label line in a heading typeface is a heading even when it is smaller than the largest line with the same label. Types gains «الفرع الأول: مراحل إصدار القرار الإداري», «الفرع الثاني: القرار الضمني» and the rest (13 → 22 sections).
- **Run-in headings.** A heading printed in its own colour at the start of a paragraph line is split from the text after it («الفرع الثالث: إيقاف تنفيذ القرار الإداري:» | «إن الأصل …»). Plan items with a short title are not split.
- **Repeated navigation text.** Text repeated in the top or bottom band of many pages (the «فهرس الموضوعات» tab), and variants in the same slot, are page furniture.
- **Quranic glyph codes.** Glyph codes from Quranic fonts («﴿ۆ ۆ ۈ…﴾») become `⟦?⟧`, so the page goes to `review` instead of `verified`.
- **Footnote order.** A footnote definition never comes before the paragraph that holds its reference.
- **Tatweel.** A stretched abbreviation kashida («بـــ») keeps a single tatweel.
- **Whole-word AXt rules.** The free-standing «ل» → «لا» and «إل» → «إلا» (a one-letter word «ل» and the word «إل» do not exist).
- **Correction ordering.** Corrections now run after every step that rebuilds a line from its glyphs, so they can no longer be lost.

**Fixed per book (correction files, each entry checked against the page image):**
- **Types:**
  - «أولً:» → «أولاً:» ×9;
  - «العتراف», «الدارة», «ألن المادة», «إحدثه», «إلغاؤوه» ×2, «إل أنه»;
  - «⟦OCR⟧الخامسس:⟦/OCR⟧» → «الخامس:».
- **Judicial:**
  - An-Nisa 4:58 transcribed from the page image (marked ⟦TRANSCRIBED⟧).
  - Heading levels: التمهيد 2 › المطالب 3 › أولًا/ثانيًا/ثالثًا 4 › «القضاء الإداري اصطلاحًا» 5.
  - Correction files gained `transcribed: true` for find/replace text read from the image, and heading overrides now match the start of a line.

**Results:**
- **Types:** none of those wrong words remain, 22 sections, 37 of 38 pages verified.
- **Judicial:** the verse is present and marked; the tab and extra tatweels are gone.
- **Moral damage:** only footnote definitions moved after their references; the text is unchanged.
- **Checks:** all bundles validate, the rerun is byte-identical, and 157 tests pass.

**Still open:**
- OCR text inside ⟦OCR⟧ in Types footnotes (case numbers and dates); it is always marked.
- Number groups such as «10/1415/2هـ» keep the PDF's stored order.
- A few paragraph boundaries are merged or split at line ends.
- The colophon's contact columns are joined into one line («m@qadha.org.sa/qadha_ksa»).

### Follow-up: the remaining open issues fixed

- **Numbers inside OCR text (Types footnotes):**
  - **Cause:** the text layer had the right digits. Only the kashida of the Hijri «هـ» was an unreadable glyph, yet the whole word was sent to OCR.
  - **Fix:** a word with two or more digits now keeps its native digits; an unreadable glyph right after «ه» becomes «ـ», and any other becomes `⟦?⟧`.
  - **Result:** 14 dates and case numbers are now correct («1397هـ-1399هـ», «730/ت/1411/1هـ», «1427/1/26هـ», «1430هـ» …). OCR-inserted words in Types dropped from 49 to 35.
- **Number groups in scrambled order:**
  - **Cause:** some AXt lines store a group in an order that is neither the printed one nor its reverse («10/1415/2» for a group printed «1415/2/10»).
  - **Fix:** a run of digits and / . - : without spaces that starts and ends with a digit is now written in printed order. That is the glyphs left to right, which a right-to-left view displays exactly as printed, the convention of the hand-reviewed v17 sample («44/1470», «(77/3)»).
  - **Result:** groups already in printed order are unchanged, so Moral damage and Judicial do not change. Types: 23 groups corrected.
- **Western digits only, everywhere:**
  - The Markdown-source book now converts its 409 Arabic-Indic digits too («[النساء: 40]»); `quality.summary.digits_folded_to_western` reports the count.
  - Footnote `source_mark` values are Western.
  - `validate` now rejects any bundle whose Markdown still holds an Arabic-Indic digit.
- **Paragraph breaks at list items:** a wrapped list item («- المطلب الثالث: … ودعوى» / «التعويض.», «1. …» items) is now one paragraph. Judicial's plan items and Types' recommendations (previously split at every printed line) are fixed.
- **Columns read as one line:** a space now goes where neighbouring glyphs are 4 or more type sizes apart («m@qadha.org.sa /qadha_ksa»).
- **`scripts/fix-pdf.py`:** one uv command for a hard PDF.
  - Converts it, finds or creates its correction file by SHA-256, and drafts text and heading fixes.
  - Lists the pages to look at.
  - Running it again after you copy the checked entries rebuilds with them.
- **Checks:** all bundles validate, and 159 tests pass.

**Still not handled automatically:**
- A few paragraph boundaries that are not list items, e.g. three printed paragraphs merged on Types p8. They are rare and need a book-specific look.
- OCR text for words whose text layer is unreadable and that hold no digits (always marked ⟦OCR⟧).

### Follow-up: paragraph breaks and OCR words without digits

- **Unreadable words without digits:**
  - **Before:** OCR supplied the whole word, so OCR mistakes reached the text («سايعا», «الخامسس»), and every such word was marked ⟦OCR⟧ (35 in Types).
  - **Fix:** the readable letters of the text layer are now kept, and OCR only fills the unreadable glyph (a «ص»-shaped bowl after it counts as that letter). Two models (`ara`, `script/Arabic`) read the page; when they differ, the word's own crop is read again by both. A fill that at least two readings give, with no other fill given as often, is verified and needs no marker; a fill only one reading gives stays ⟦OCR⟧; a glyph no reading fits becomes ⟦?⟧.
  - **Result (Types):** 44 such words; 37 verified automatically, 7 checked on the page image and added to the correction file. No ⟦OCR⟧ word is left in Types (35 before). Five correction entries became unnecessary and were removed.
  - Corrections now ignore kashida when matching («بالرفض» finds «بالرفـــض»).
- **Paragraph breaks:**
  - **Cause:** v17 starts a paragraph only after a gap of 1.5 lines, but many books space paragraphs 1.2-1.4 lines apart (Types: 19.2 pt inside a paragraph, 25 pt between paragraphs).
  - **Fix:** each book's paragraph gap is learned from its own line spacing (Types 1.15, Judicial 1.16, Moral 1.18 lines; 1.5 when no separate paragraph spacing shows). The smaller gap breaks only where the line above ends a sentence or stops short. A full-width line that ends mid-sentence always runs on, also when a run-in label in a larger font changes the line's measured size.
  - **Result:** Types p8 now has its three printed paragraphs; Types 188 → 196 paragraphs, Judicial 106 → 108, Moral unchanged; no new paragraph ends mid-sentence, and two old false breaks after run-in labels (Types pp. 15, 30) are joined.
  - **Book-specific fixes:** a correction file can now hold `paragraphs` entries (`page`, `text` = line start, `action: break|join`). `correct.py paragraphs BUNDLE` drafts them from the converter's own boundary doubts (`_support/review.json → paragraph_candidates`) and from paragraphs that stop mid-sentence; `fix-pdf.py` writes this draft too, and `check` validates the entries.
- **Checks:** all bundles validate, output is unchanged between two runs (except timings), and 166 tests pass.

**Still not handled automatically:** a paragraph that starts on a full-width line after a sentence end with normal line spacing (Types p17 «من أمثلة القرار الإيجابي المستمر …»). The print gives no signal; `correct.py paragraphs` lists such lines for a book-specific decision.

### Follow-up: numbered run scripts and HOW-TO-USE.md

- `steps/` holds the uv scripts, numbered in the order they run: `0-run-all.py` (runs 1-4 and writes `output/RUN-REPORT.md`), `1-check-tools.py`, `2-convert-books.py`, `3-validate-books.py`, `4-draft-fixes.py`, `5-check-corrections.py`, `6-apply-corrections.py`. They only orchestrate `scripts/book.py` and `scripts/correct.py`.
- Step 2 converts only new or changed books (converter code, glyph profiles, or the book's correction files changed); a book keeps its first title; a title already used by another book is refused.
- An independent review (3 lenses, adversarially verified) confirmed 21 issues; all are fixed (old-schema bundles skipped instead of crashing, catalog keeps `input/`, duplicate bundles, correction changes detected by content, errors from every tool call reported, docs corrected).
- `HOW-TO-USE.md` explains setup, the steps, how to read the output and markers, and the fix loop.
