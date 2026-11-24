# Route C (hybrid) converter: design

Date: 2026-11-24. Status: approved by the user's Step 4 instruction ("go with route C hybrid … Do best practices as expert"). Every §9 decision in `Review-notes.md` was delegated, so each call below is marked **(my call)**.

## Intent

One general uv/Python tool that turns an Arabic book (PDF, DOCX or Markdown) into:

1. one Markdown file whose words are the book's words (verbatim), with headings, footnotes and page anchors an AI can cite;
2. one `structure.json` (schema v3, with a published JSON Schema) that indexes every page, section, paragraph block, footnote, table, OCR passage and repair, keyed to exact Markdown line ranges and hashes;
3. a `catalog.json` that lists every bundle in an output folder.

The JSON is the primary product: an AI or a program finds a passage through it, then quotes the Markdown lines it points to.

## Goals

- Fix the root causes found in the review: no structure (ERR-01, 07, 11), whole-page OCR (ERR-02), whole-book reader fallback (ERR-05), mis-mapped glyphs (ERR-04, 10, 12), unmarked OCR (ERR-03), missing printed page numbers (ERR-06), furniture in text (ERR-08), HTML-escaped text (ERR-09), CRLF (ERR-14), two schemas (ERR-15), DOCX without headings (ERR-16), no `--output` (ERR-19), positional ids (ERR-20), OCR timeout crash (ERR-22), Xpdf trap (ERR-24), no version stamp (ERR-25).
- One route for every format; one schema; LF bytes; deterministic output.
- Find and use the tools installed on this machine (Poppler, Tesseract and its models, Pandoc) automatically, with a `doctor` command that reports them.

## Non-goals

- Re-recording the strict v17 route's hand review. The v17 `pipeline.py` and its tests stay as they are.
- Translation, summarisation or spelling correction of the source.
- Perfect OCR of handwriting or heavy calligraphy: these are marked as OCR or as gaps, never silently guessed.

## Anti-goals (a failure even if it "works")

- Any text in the Markdown that came from OCR or from a learned repair without that fact being recorded (inline marker for OCR; JSON record for repairs).
- Replacing correct native text by OCR text.
- Output that differs between two runs on the same input.

## Architecture (route C)

```
input ──► detect type
  PDF ──► native readers ──► glyph repair ──► line OCR fallback ──► structure.assemble ──► model
  DOCX ─► Pandoc AST ──► heading detection ──────────────────────────────────────────────► model
  MD ───► markdown-it ───────────────────────────────────────────────────────────────────► model
model ──► render.py ──► <Title>.md (LF) + structure.json (v3) ──► validate ──► catalog.json
```

### PDF text, per page and per line

1. **Readers.** Primary reader (pdfplumber glyph reader) first. If it cannot resolve a font, only the pages that use that font fall back to the second reader (PyMuPDF texttrace). Each page records which reader produced it. (Fixes ERR-05.)
2. **Page OCR pass (one model, word boxes).** Tesseract `ara` renders each page at 300 dpi and returns word boxes. Policy **(my call)**: all pages for books up to 120 pages; above that, an even sample of 40 pages plus every page with unresolved glyphs. `--ocr all|auto|none` overrides.
3. **Glyph-map learning by OCR vote.** Native words are matched to OCR words by geometry. Where they differ and one glyph (or a placeholder glyph plus its neighbour) explains the difference, that glyph id gets a vote for the OCR reading. A glyph id is remapped only when the same reading wins at least 3 votes and 60 % of all its observations (5 votes and 75 % when the glyph already maps to a normal letter). Learned maps apply book-wide, are listed in `structure.json.repairs`, and never touch diacritics. (Fixes AXtManal س/ش/ص/ض, hamza-alef, mylotus digits, Lotus «لي».)
4. **Curated glyph profile** (`config/glyph-profiles.yaml`): known private-use glyphs, e.g. KFGQPC Basmalah U+F057 → «بسم الله الرحمن الرحيم»; icon fonts (FontAwesome) are dropped and recorded. (Fixes ERR-12.)
5. **Line OCR fallback.** A line that still holds U+FFFD, `(cid:` or private-use characters is replaced by the OCR words inside its box, and only that line is marked OCR. (Fixes ERR-02, 03.)
6. **Scanned pages** (no text layer, or invisible OCR layer over a full-page image) use OCR for the whole page, marked OCR.
7. **Agreement score.** Every OCR-checked page gets `ocr_agreement` = share of native words that OCR confirms. Page status: `verified` ≥ 0.85, `review` < 0.85, `ocr` when the text is OCR, `unchecked` when no OCR ran, `blank`.

### Structure (reuse of the v17 assembler)

`structure.assemble()` from the strict route runs on the repaired lines with no hand decisions. It already finds headings (Arabic division words, ordinals, bold/centred lines), footnotes and their reference marks, running headers/footers, page numbers, watermarks, title and cover lines, tables and paragraph joins. Its open findings go to the compact review file, not into the text.

### Printed page labels

Priority: PDF `/PageLabels` → folio numbers detected by the assembler → a constant offset inferred when at least 3 detected folios agree (e.g. Types: PDF + 47). `printed_label_source` records which. (Fixes ERR-06.)

### Markdown rules (my call)

- YAML front matter: title, English title, authors when known, source file name and SHA-256, page count, converter name and version, schema id, normalisations applied, and a legend of markers.
- `# <Arabic title>`; generated contents list under a heading marked as generated.
- Each section heading is preceded by `<a id="<stable id>"></a>`. Ids come from the division words (`ch2-topic1`), not from positions. (Fixes ERR-20.)
- Each PDF page start is `<a id="page-N" data-pdf-page="N" data-printed-page="L"></a>`, inline when a paragraph continues across the page break, so sentences stay whole and every word still has a page.
- Paragraphs are joined lines; no hard breaks, no `<span>`, no HTML entities. Minimal Markdown escaping only where a character would change the meaning of the Markdown.
- Footnotes are Markdown footnotes `[^id]` with their definitions at the end of their section.
- OCR passages start with `⟦OCR⟧`; unreadable ink is `⟦gap⟧`. Removed page furniture is not in the text; it is counted in the JSON.
- Normalisations **(my call, same as v17)**: NFC; bidi control characters removed; Western digits; decorative tatweel removed. Nothing else is changed. ﷺ and other honorific ligatures are kept.
- Bytes: UTF-8, LF, final newline. (Fixes ERR-14.)

### structure.json v3 (published at `schema/structure-v3.schema.json`)

Top level: `schema`, `schema_version` (3), `converter`, `document`, `markdown`, `pages`, `sections`, `blocks`, `objects`, `repairs`, `furniture`, `outline`, `quality`. Every page, section and block carries `markdown_lines` [first, last] (1-based, inclusive) and an anchor; every block carries its pages and the SHA-256 of its text, so a quoted passage can be checked. Pages also carry a `content_sha256` of their text, so a review correction can be carried to a re-cut PDF whose page text is unchanged (ERR-17).

DOCX and MD bundles use the same schema; `pages` is empty and citation is by section and block.

### DOCX

Pandoc AST (bundled `pypandoc-binary`, or a system Pandoc if found). Headings from Word heading styles; if a document has none, a paragraph that is entirely bold and short becomes a heading (recorded as `heading_source: bold-paragraph`); `--heading-pattern` stays available. Footnotes become Markdown footnotes. Title from document properties, else the first heading, else `--title-ar`.

### MD

Bytes are kept as they are (only CRLF → LF); the index is built from its headings.

### CLI (`scripts/book.py`, PEP 723, run with `uv run`)

- `doctor` — report Python packages, Poppler (refusing Xpdf), Tesseract with every installed Arabic model (and `tessdata_best` when present), Pandoc.
- `convert INPUT [-o DIR] [--title-ar] [--title-en] [--author] [--ocr auto|all|none] [--page-images/--no-page-images] [--force]` — one bundle; refuses to overwrite unless `--force` (which replaces only that bundle).
- `convert-all INPUT_DIR -o OUT_DIR` — every PDF/DOCX/MD, then the catalogue.
- `validate BUNDLE` — schema check plus line-range and hash checks.
- `catalog OUT_DIR` — rebuild `catalog.json`; marks bundles whose source hash no longer matches an input file as stale (ERR-18).

`convert.py` and `convert-text.py` become thin wrappers over the same engine so old commands keep working.

### Hygiene

- `ocr.py`: a Tesseract timeout becomes a recorded issue, not a crash (ERR-22).
- `pipeline.native()`: walk every candidate on PATH and accept only Poppler (ERR-24).
- Tests: unit tests for escaping, glyph-vote learning, line mapping, page labels, schema validation and tool discovery; a golden test on the Moral damage fixture.

## Left to the builder

Exact thresholds may be tuned against the real books, provided the change is recorded in this document.

## Changes made while building (recorded as required above)

- **Number runs around «/» keep the PDF's stored order.** Glyph positions in Judicial p18 show the stored «352/5» is exactly what an RTL renderer draws as the printed «(٥/ ٣٥٢)». Reordering would make the Markdown render differently from the page, so the verbatim stored order is kept (this reverses the review's reading of ERR-05's "reversed number pairs").
- **Learning never changes readable punctuation or digits.** OCR reads the Arabic comma as «.» or «ء» consistently enough to win a vote (Moral damage), so a readable glyph may only change letters; the one exception is a lone bracket that OCR reads as one digit in ≥ 20 places and ≥ 90 % (fonts that map digits to brackets).
- **Page agreement compares letters only** (punctuation and digits excluded), for the same reason; status `verified` needs ≥ 85 % letter agreement.
- **Footnote size ratio is learned per book** from lines that start with «(n)» in the lower half of the page (Judicial footnotes are 84 % of body size, Types 63 %); the v17 default 0.78 is used when fewer than 3 such lines exist.
- **Heading typeface cue:** a short line set in a typeface family used for < 15 % of the text, starting with a division word or ending with «:», counts as a heading even when smaller than body text (Types sets «المطلب» in 14 pt and «الفرع» in 12 pt under a 16 pt body). Bold is also read from font names containing Black/Heavy/Demi.
- **Article headings need strong typography** in this route (research papers quote «المادة …» in running text).
- **DOCX without heading styles or bold headings:** short paragraphs ending in «:» whose first word repeats at least 3 times (القاعدة الأولى: …) become headings (`heading_source: repeated-label`).
- Reader output and OCR word boxes are cached under `work/cache/` (keyed by source SHA-256 and reader code), so re-runs are fast and identical.
- **OCR replaces unreadable words, not lines** (verification round 1: whole-line OCR destroyed footnote marks and case numbers). Native words around them, with their digits and diacritics, stay.
- **Learned rules must earn their place:** after the vote thresholds, a rule is dropped if the observed words match OCR as well without it, and similarity (not only exact matches) is scored. Two proven font defects are extended to the whole font family when that does not lower the match: a stray alef after a hamza letter, and a lam-alef ligature mapped to «ل» after a hamza letter. A lone unreadable glyph is never deleted by a rule.
- **Glyph identity pools subsets** of one font (MONXOY+/MRWWOY+AXtManal share glyph ids); the glyph's mapped text is part of the identity, so a renumbered subset stays apart.
- **Footnote definitions follow the paragraphs of the page where the note is printed** (written before any paragraph that runs on to a later page), so they sit inside that page's `markdown_lines`.
- **Word-start glyph-sequence rules** in the curated profile (font-scoped, gid-free, need following letters, with an exclusion pattern): AXt «ل + أ/إ/آ + لا» → «للأ/للإ/للآ». A learned single-glyph reading also applies to the same glyph carrying diacritics, which are kept.
- **Final correction pass** (`config/corrections/*.yaml`, bound to the source SHA-256, drafted by `scripts/correct.py suggest`, each entry checked against the page image): applied after all automatic repairs, never to `⟦OCR⟧` text, every entry reported with its count in `repairs.corrections`; corrected `⟦?⟧` no longer count as gaps.
- **Multi-line titles** set in one title face on a common centre axis are joined into one heading (not on the book's title page, not label lines ending «:», not contents entries); a short centred line in a title-only face (< 5 % of glyphs) is a heading cue.
- **Contents pages** are hidden when most of their lines are entries ending in a page number, including continuation pages without the «فهرس» header (tested on the unsplit lines, since enrich splits entries from their numbers).
- **Supplied transcriptions** (`supplied` in a book's correction file) carry text that exists only as drawing; they are marked `⟦TRANSCRIBED⟧`, give page status `transcribed`, and are sized just off the body size so they never shift calibration. A supplied or user title names the document but does not drive the v17 title/cover detection.
- **Plan lists and front-matter labels are not headings:** after a «خطة البحث» line, bold division labels are plan items until a blank page, a title-face/centred/display line, a repeated plan item or 4 pages; a bold «…:» line on a page with no body text is a label. Correction files can override any heading (`headings`: role body|heading, level), and `scripts/correct.py` (init, suggest, headings, check, rebuild) drafts and re-applies these per-book files.
- **Round 3 additions:** heading-face label lines are headings regardless of the largest same-label size; run-in headings in their own colour are split from the following paragraph text (not plan items with a short title); repeated band text and its same-slot variants are furniture; Quranic glyph-code runs become ⟦?⟧ (page → review); footnote definitions never precede their reference; whole-word AXt rules («ل» → «لا», «إل» → «إلا»); find/replace corrections run after every step that rebuilds text from glyphs and may be marked `transcribed`.
- **Numbers:** a word with digits keeps its native digits when one glyph is unreadable (no OCR digits; «ه» + unreadable → «هـ»); scrambled number groups are written in printed order (glyphs left to right, the v17 convention); every bundle, including Markdown sources, uses Western digits only, enforced by `validate`. Wrapped list items join into one paragraph (structure flag `list_continuation`); a ≥ 4-size gap between neighbouring glyphs gets a space. `scripts/fix-pdf.py` runs convert → correction file → drafts → summary in one command.
- **Page status `review`** also when OCR finds far more words than the text layer (calligraphy or vector-drawn text missing), or when a scanned page could not be OCR'd (its own invisible OCR layer is kept and marked).
- **Unreadable glyphs are filled, not replaced:** OCR only supplies the unreadable glyphs of a word (constrained to the text layer's known letters); a fill given by two of the readings (page OCR with `ara` and `script/Arabic`, then the word crop with both, psm 8) is verified, one reading → `⟦OCR⟧`, none → `⟦?⟧`. Correction matching ignores kashida.
- **Paragraph spacing is learned per book** (`paragraph_gap_ratio`, 1.15-1.5); the smaller gap breaks only after a sentence end or a short line, and a full-width line ending mid-sentence runs on despite a size change (structure flag `sentence_continuation`). Correction files take `paragraphs` (break|join at a line start), drafted by `correct.py paragraphs` from `review.json → paragraph_candidates`.
