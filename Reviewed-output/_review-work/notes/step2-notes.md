# Step 2 notes — review of existing `output/` (Codex) against `input/` and the goal

Goal yardstick: ONE structured Markdown per book + structure JSON (key navigation/citation map) + index, so an AI can read and cite VERBATIM.

## Inventory and provenance (SHA-256, 2026-11-24)
| Bundle | Route | Source hash | Matches current input? |
|---|---|---|---|
| Compensation for Moral Damage under the Civil Transactions Law | convert.py (PDF) | fd3900d3… | YES (= spec fixture Moral-damage-compensation.pdf) |
| Judicial Protection for Injured Parties in Saudi Administrative Justice | convert.py | 4d574f8a… | NO — input was trimmed by user to ~24 pp (now 596b63cc…); bundle is 94 pp |
| Judicial Protection …-reviewed | apply-review.py | 4d574f8a… | NO (same stale source); 1 page visually-reviewed, 2 visually-blank |
| Types of Administrative Decisions and Criteria for Distinguishing Them | convert.py | 7132d01f… | YES |
| Invalid Administrative Decisions before the Saudi Board of Grievances | convert.py | b1ba239e… | NO input — orphan (the input the user removed) |
| Islamic Legal Maxims | convert-text.py (DOCX via Pandoc) | b09b2d62… | YES |
| Verses on Injustice | convert-text.py (MD byte copy) | b9edc9af… | YES |

Existing PDF bundles were produced by an OLDER convert.py: review.json pages lack the `invisible_scan_text` key the current code writes. Outputs record no script version/commit → provenance gap.

## Quantitative scan (scratchpad/bundle_summary.py, review_summary.py)
| Bundle | pages | statuses | sections in JSON | objects | printed labels | MD headings |
|---|---|---|---|---|---|---|
| Moral damage | 15 | 15 review-needed | 0 | 0 | 0 | 1×H1 + 15×"## صفحة PDF N" |
| Judicial (94 pp) | 94 | 94 review-needed | 0 | 0 | 0 | H1 + 94 page H2 |
| Judicial-reviewed | 94 | 91 review-needed, 1 visually-reviewed, 2 visually-blank | 0 | 0 | 0 | same |
| Types (scanned) | 38 | 38 review-needed; OCR on all 38 | 0 | 0 | 0 | H1 + 38 page H2 |
| Invalid Admin (orphan) | 68 | 68 review-needed | 0 | 0 | 68 | H1 + 68 page H2 |
| Islamic Legal Maxims (DOCX) | – | – | 41 (all level 2) | – | – | 41×H2, NO H1 |
| Verses on Injustice (MD) | – | – | 20 | – | – | 1 H1, 7 H2, 12 H3 |

## Findings so far (evidence-backed)
E1 STRUCTURE MISSING (PDF route): convert.py emits one `## صفحة PDF N` per page; book headings (تقديم، المطلب، الفرع، أولاً…) are only `<strong>` spans. structure.json `sections` = 0 and `objects` = 0 for EVERY PDF bundle → JSON is only a page→line map. No index/TOC of the book. Fails "structured MD + JSON + index".
E2 NO PARAGRAPHS: every printed line is a separate `<span dir="auto">…</span>` joined by trailing-two-space hard breaks (`"  \n"`). Sentences are split mid-phrase across lines → quoting a sentence verbatim needs line re-joining. Spec v17 §4 rule 9 + MARKDOWN EMISSION forbid both.
E3 HTML NOISE / NOT VERBATIM IN RAW TEXT: html.escape + entity escaping in page_text(): `"`→`&quot;` (Moral 19, Types 37, Judicial 14), `'`→`&#x27;`, `[`/`]`→`&#91;`/`&#93;` (Judicial 23/22), `*`→`&#42;`, `!`→`&#33;` (Types 25), `<`/`>` → `&lt;`/`&gt;`. Raw MD that an AI reads ≠ source characters. Example p2 Moral: `قال ﷺ:&quot; إنَّ عِظمَ…`.
E4 PAGE FURNITURE KEPT: running header «المحامية / ربى بنت احمد الرسي», «ترخيص رقم/ 441470» and footer contact line remain on every page as body text (Moral). Footnote texts stay as page-bottom lines; marks stay inline as «( 1)»; no Markdown footnotes (fn refs/defs = 0 everywhere).
E5 OCR TEXT NOT MARKED IN MD: Types is a scanned article; all 38 pages OCR'd with fast Tesseract. MD shows OCR output as if it were text: «للطمن» (للطعن), «بإلغاكه» (بإلغائه), «مرف» (عُرّف), «إداريء» (comma read as hamza), «الحديث 4 هذا» (في→4), «دروس # القانون» (في→#), «421اه» (1421هـ), footnote line «.هاذ11/11/تر/ا/؟1 الحكمان رقم 19لاء )1(», junk «ي-  1 لكك», «”&#x27;&#x27;». Only review.json/structure.json status says review-needed; nothing inline in MD. An AI citing the MD would quote OCR errors as verbatim.
E6 TEXT-LAYER ERROR NOT REPAIRED: Moral p2 «إِلَى الَّلِّ مِنَ» — source prints «اللَّه» (spec Appendix B: ligature glyph reads «للّ» but prints «اللَّه»). Verbatim error in output.
E7 SINGLE-READER FALLBACK: Judicial and Invalid Admin: primary reader raised "Unresolved font glyph identity … mylotus" → convert.py silently used the second reader alone; native_readers_agree = 0 of 94 / 0 of 68 pages. No independent cross-check for these books; MD/structure.json don't say so (only review.json primary_reader_error).
E8 100% REVIEW-NEEDED, REVIEW QUEUE UNUSABLE: every page of every PDF bundle is review-needed. Issue counts are noise-level: Invalid Admin 13,969 possible_joining_connector + 1,530 bracket decisions; Types 10,344 connectors + 3,702 OCR low-confidence; Judicial 1,704 connectors + 2,016 OCR low-confidence. No human can work this queue → "review-needed" carries no prioritisation. Moral damage: readers agree on 1/15 pages only (exact whole-page string equality).
E9 TITLE/METADATA: H1 = source filename stem, not printed title. Moral H1 = `# ‎التعويض\_عن\_الضرر…\_ربى` (U+200E + escaped underscores + truncated name); cover title «التعويض عن الضرر المعنوي في نظام المعاملات المدنية السعودي» is not the H1. No YAML front matter (title, author, source hash, pages) in any MD. DOCX bundle has no H1 at all.
E10 PRINTED PAGE NUMBERS: printed_label null on all pages except Invalid Admin (PDF page labels). Books are cited by printed page (ص); PDF index ≠ printed page. No detection from header/footer page numbers.
E11 CRLF LINE ENDINGS: every generated .md/.json has CRLF (Path.write_text on Windows). structure.json markdown.sha256 is over CRLF bytes; repo .gitattributes `* text=auto eol=lf` would normalise on commit → stored hash mismatch after checkout. Spec requires LF, one trailing newline.
E12 SCHEMA SPLIT: PDF structure.json schema 2 (pages, sections with line ranges, objects, outline) vs DOCX/MD schema 1 (sections = title/level/start line only; no end line, no parent, no IDs, no page notion). AI consumers need two parsers.
E13 DOCX ROUTE: Islamic Legal Maxims headings exist only because a `--heading-pattern` was supplied (41 «القاعدة …:» paragraphs promoted to H2); no H1/title; Pandoc markdown flavour; CRLF.
E14 MD ROUTE: Verses on Injustice is a byte copy (by user decision) — keeps 409 Arabic-Indic digits and 228 presentation-form chars (mostly ﷺ/﴾﴿ — allowed) → digit normalisation differs from PDF route; fine for verbatim, inconsistent for search.
E15 STALE / ORPHAN OUTPUT: Judicial bundles are from the untrimmed 94-page source; Invalid Admin has no input. Nothing in output/ detects or flags staleness vs input/.
E16 SECTION IDs (when present) are positional `p{page}-section-{n}` → not stable across re-conversion or review edits (spec wants printed-number IDs like subtopic1-sec1).

## Open checks for the deep pass (workflow)
- Measure verbatim accuracy per PDF bundle on sampled pages against page images (_support/pages/page-NNNN.png).
- Tables, columns, footnotes per bundle.
- DOCX: compare Word body text vs MD (numbering, footnotes, bold headings).

## Deep pass results (workflow wf_ed1cd324-663: 10 agents, 843 tool calls; every systemic claim re-checked by an independent verifier)
Sampled pages compared with 300-1500 dpi renders. 25 sampled errors per PDF bundle were sent to verification: 100/100 confirmed, 0 refuted.

| Bundle | Sampled pages | Word accuracy | Ready to cite | Worst confirmed defects |
|---|---|---|---|---|
| Moral damage | 1, 2, 5, 11, 15 (~920 words) | ~99.7% | No | Allah ligature «الَّلِّ» on p2; cover handles in swapped order; 42 furniture lines; 33 unlinked footnotes; no headings; H1 is the filename |
| Judicial (old 94-page bundle) | 1, 2, 5, 33, 60, plus reviewed p4 | ~79% (p1 4%, p2 20%, p5 97%, p33 77%, p60 96%) | No | whole-page OCR on p2 and 30 odd pages 33-93 (one U+FFFD in the header font): no harakat, commas read as », heading lines lost; cover/basmala missing; second reader invents tanween (لًا ×42, الًا ×24, doubled ×16); number pairs reversed ((276/2) for ٢/ ٢٧٦); furniture; no footnotes |
| Types | 1, 3, 10, 20, 38 (~1,061 words) | ~84% | No | NOT a scan (InDesign + iLovePDF, embedded fonts, no images), yet whole-page OCR on all 38 pages; ~40 of 796 lines dropped with no gap marker; «في» ligature → 4/#/2# (1 of 207 kept); 0 of 478 commas; 0 of 458 harakat; wrong footnote/case/page numbers (ص323 for ص٤٢٧); wrong footer year; printed page = PDF page + 47, not recorded |
| Invalid (orphan) | 1, 6, 20, 40, 68 | ~94.2% | No | digits 1 and 2 become «(» (1237 «(» vs 154 «)»): every year, date and case number containing 1 or 2 is wrong; footnote markers «(((»; letters dropped at Lotus ligatures (يلي→يي ×13, المترتبة→المرتبة); fused footer; doubled tanween |

Text routes:
- DOCX: 82/82 Word paragraphs identical once paragraph-edge spaces are trimmed (70 lost leading/trailing spaces, unrecorded). 1,853 code points and 24 harakat kept in source order. Headings exist only because of the unrecorded regex. No H1. Not NFC (5 shadda-before-vowel clusters). CRLF.
- MD: byte-identical to input. Index 20/20 correct, but 12 duplicate H3 titles have no ids or parents, and 138 verse/hadith items with 141 reference links are not indexed.

structure.json audit (7 bundles):
- Integrity passes 7/7: hashes, page counts, contiguous line ranges, unique anchors, no user paths.
- As a citation map it covers pages only. sections, objects and pdf_outline are empty in 5/5 PDF bundles, although the books show 6-32 headings and 24-164 footnote markers.
- printed_label is null wherever the print has folios: Types (PDF + 47) and Judicial (folio = PDF page). Only Invalid has labels (/PageLabels 497-564).
- 215/215 automatic pages are review-needed. Provenance (OCR, fallback reader) is only in review.json files of 0.24-6.2 MB each (15.9 MB total, 52-92% issue_details).
- No title, author, journal or date metadata. No ids below page level. Line numbers shift after review edits (+6 after p4 in -reviewed).
- -reviewed bundle: its corrections are verified correct, but _support/review.json still lists p4, p16 and p24 as review-needed, the review YAML is not in the bundle, and there is no reviewer or date.
- No cross-bundle catalogue.

Root causes I confirmed in code after the workflow:
- layout.py:329-344: if any U+FFFD, "(cid:" or PUA character occurs anywhere on a page, ALL native lines are replaced by full-page Tesseract OCR (`data['lines']=_ocr_lines(reading)`). For Types, forced_ocr = 0 and invisible_scan_text = 0, so scanlayer did not call it a scan; the garbled-glyph rule alone did it.
- Invalid digits: PyMuPDF get_text on p68 shows the digits 1 and 2 present but stored out of order («1هـ427», «2م.006»). convert.py's reader turned them into «(». Footnote markers are already «(((» in the PDF text layer.
- convert.py:142 takes printed labels only from page.get_label() or a review YAML.
- CORRECTION to E5: Types is born-digital with broken glyph maps, not a scan.
