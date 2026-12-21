# Vault readiness audit (2026-12-13) — paused, to continue

Question: is `output/` ready to be ingested and plugged in (plug-in is done by the user by hand; never by the agent)?

## Checked and OK
- `vault.py check`: OK, 27 books, hashes match. Step 3: 27 valid (incl. new page-order check). Step 6: all current.
- vault.db: 15,155 passages, 1,789 sections, 2,036 pages, 1,582 article references; FTS tables in sync; citation unique per passage.
- Uncertain passages: 0. Page status: verified 1,839, transcribed 78, unchecked 49, blank 70.
- Search check hit@5 1.00 (29 questions); MCP tools OK (`vault_sql` refuses writes); unit tests OK.
- `chunks.jsonl` 3,204 lines, all valid JSON; `index.json` 803 KB loads; `python vault.py search` works without uv.
- Scripts are PEP 723: `vault.py` no deps, `vault_mcp.py` `mcp>=2.3,<3`.
- Law-project copy identical to `output/` (58 MB), no `.mcp.json`.

## Issues found (not fixed yet)
1. **«عى» typo for «على»** still in the text: Good Faith book 169×, Court Discretion (Evidence) 75×, Judicial
   Protection 3×, Methodology 1×. Search ignores it poorly; a verbatim quote would carry it. Fix: whole-word
   correction «عى»→«على» per book (check each book's page image once that «عى» is never printed).
2. **Lone «ال» / «إل» / «عل» words** (Criminal 41 «ال», 4 «إل»; others 1–8): likely broken words; needs a look per book.
3. **Junk tiny passages**: 170 passages of 1–2 characters (e.g. «ه», «ع», «ا» in Foundations; «ط», «ب», «ز» in Maps;
   «ى» in Methodology p.110/112) — OCR remnants on verified pages. 95 passages are a lone «•»; 7 are `<!-- -->`.
   Fix: regex page-scoped deletions, or drop text-free passages when building vault.db.
4. **A local path leaked into the vault**: `Criminal Dangerousness…/structure.json` has a correction basis
   mentioning `C:/Users/rubaie/AppData/Local/Temp/...` (crops folder). Fix: reword that basis in the Criminal
   correction file and reconvert that book.
5. **Personal contact data in book text** (author's phone «966508909385», «Alrubaahmad», e-mails such as
   m@qadha.org.sa): printed in the books, so verbatim is right; mention it if the vault is shared publicly.
6. **205 passages without a PDF page** (Markdown/Word books, e.g. Concept of Obligation): expected for non-PDF
   sources; citation uses lines only. One leftover repository note quote «> ملاحظة المستودع…» is indexed as a passage.
7. **126 article references with no law resolved** (law_resolved empty): the AI should treat them as unknown law.
8. **266 passages with no section** (mostly Summary of Arrest… 85): front matter before the first heading.
9. Repeated labels («الشرح:» 160×, «سلطة المحكمة التقديرية في هذه المادة:» 125×) are separate passages: harmless,
   but they add noise to search results.

## Next steps when resumed
- Fix 1–4 with correction files (uv scripts), reconvert affected books one at a time, rebuild vault and packs.
- Decide on 3 (delete per page vs. filter in vault.db build) and 5 (keep, as printed).
- Re-run all checks, update the law-project copy (step 11 + guides), PR and merge on request.

## 2026-12-15: issues 1, 2 and 4 fixed
- 1: «عى»→«على» (244), «وعى»→«وعلى» (7), «فعى»→«فعلى» (4) in Good Faith and Court Discretion (Evidence): the
  font's «لى» ligature glyph is mapped to «ى» alone (checked on the page images, p.2 and p.12). The earlier counts for
  Judicial Protection and Methodology no longer show up. Fixes in `config/corrections/*-wordfix.yaml`.
- 2: only 3 real fragments were left: Commentary p.431 «دعوى ال ت عويض»→«دعوى التعويض», Court Discretion (Civil) cover
  p.1 stray «ال» deleted, Criminal p.44 «إل>ى»→«إلى». Each checked on its page image.
- 4: the local path is gone from the Criminal correction basis; step 3 now marks a bundle with a local path as invalid.
- New reusable uv script `scripts/wordfix.py` (scan, add). Step 5 now flags an empty list key («corrections:» with no
  entries): the Guide book's audit file had one, so the Guide could not be reconverted; fixed («corrections: []»).
- Checks: step 3 27 valid; vault check OK 27 books; uncertain 0 of 15,154; hit@5 1.00; MCP OK; 225 tests OK.

## Found 2026-12-15 — fixed the same day (see below)
- **Transcribed pages lose lines.** Some `replace_page` transcriptions are not fully in the book text: Criminal p.181
  (14 of 20 table-of-contents lines missing), Principles of Legal Science p.5 (all 4 lines missing), State of
  Legislation p.63 (7 of 7), and 1-4 lines on about 10 more pages (Guide pp.11-14, Court Discretion (Civil) p.9,
  Statutory Presumptions pp.22 and 58, Formal Notice p.1, Judicial Protection p.2, Criminal p.169). Some of the small
  ones may be false alarms from the comparison. The cause is in how the converter places those lines; to be found.

## 2026-12-15: transcribed pages fixed (converter change, all 27 books reconverted)
- Cause 1 (structure.py): a lone decorative «ا» on Principles p.22 matched the title, so pp.1-22 became the cover and
  the text of pp.3-21 was cited as p.22. A title line now needs 4+ letters and must be on a front page.
- Cause 2 (textfix.apply_supplied): long typed pages ran below the page; lines now fit inside it.
- Cause 3 (pdfbook.hide_contents_pages): a typed statistics table (State pp.59, 63) was hidden as a table of contents;
  a typed page is hidden only under «فهرس»/«المحتويات». Criminal p.181 (the printed contents) is now hidden in full.
- Step 3 now refuses text under another page's anchor (footnotes excepted) and typed pages without text.
- Letters vs. the previous vault: Good Faith +175 and Evidence +80 (the added «ل»), State +450 (tables kept),
  Criminal -216 (its contents page), Court Discretion (Civil) -2 (stray «ال»); Guide lines merged into fewer passages.
- Remaining "missing" typed lines are only Markdown escaping (\*, \_) and verse numbers inside Quran quotes.
- Checks: 27 valid; vault OK 27 books; 15,101 passages, 0 uncertain; hit@5 1.00; MCP OK; 228 tests OK.

## 2026-12-15: issue 3 fixed
- `vault.py` builds passages only from blocks with at least 3 letters or digits (`has_words`; markers, footnote
  marks and comments left out). 203 passages dropped (95 «•», stray letters and digits, 7 `<!-- -->`, a few lone
  «(1)»); they stay in each book's Markdown. Headings are untouched. DB schema 3 → 4, so every book was rewritten.
- vault.db 15,101 → 14,898 passages, 0 uncertain, 0 word-less; packs rebuilt; hit@5 1.00; MCP OK; tests OK.
- Still open by choice: 5 (contact data, kept as printed), 6, 7, 8, 9.

## 2026-12-22: status

Every item above is closed or settled by the user: «ز» headings removed; the held book added from its
hOCR scan (all its pages `ocr`, so its citations are UNCERTAIN); label passages joined; unnamed-law
article references left as they are. 31 books, vault OK.
