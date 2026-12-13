# qadeda.pdf: status (2026-12-13) — SKIPPED

The user decided to skip this book: no further work on it in any task unless the user explicitly asks.
It stays in the vault as it is now («Administrative Judiciary at the Board of Grievances - Annulment and
Compensation Jurisdiction»).

## What was done
- Cause found: a Word document printed to PDF through PScript5 and GPL Ghostscript 8.15. Every font became a
  Type 3 font (`TTE…t00`) without a Unicode map, so the text layer is a cipher (body font: 9% of glyph codes
  are real characters, and most of those are garbage such as «א» for «ا»). The page structure is fine.
- Decoded with `scripts/fontmap.py`: 578 glyph readings learned by aligning glyphs with Tesseract words on
  all 407 pages; the uncertain ones (marks, punctuation, ligatures, digits) checked on contact sheets.
  Inputs in this folder; result in `config/corrections/administrative-judiciary-fontmap.yaml`.
- 507 split-word corrections («تعا لى» → «تعالى») found with `fontmap.py splits` against the earlier
  ABBYY reading (`reference-ocr.md`).
- Result: 378 of 407 pages verified (was 0, the whole book was OCR), 109 sections (was 0), OCR agreement
  0.945, 782 footnotes; 29 short ⟦OCR⟧ passages and 34 ⟦?⟧ left.

## Known errors left
- Doubled vowel marks after a tanween («قراراًَ», about 24).
- A kasra read as «ء» in a few words (glyph 245, e.g. p. 150 «القرارا تء» for «القراراتِ»).
- Words still split before their last letters where the split crosses a line end.
- Quran passages in the footnote font (TTE23DBF18t00): harakat-rich, several letters/marks wrong
  (e.g. «اهِلله الهناسَ» for «اللَّهِ النَّاسَ»).
- Doubled letters in some headings (faux bold), e.g. «واصطلاحاا».
- A few glyph readings unconfirmed (e.g. 241 «ً» vs «ءً»).

## If it is ever taken up again
Best fix: the original Word file (.docx) or a PDF exported directly from Word: it carries the real Unicode
text and converts word for word without decoding. Otherwise review page by page against the images.
