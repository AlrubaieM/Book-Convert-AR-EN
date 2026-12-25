# How to use

This project turns Arabic books (PDF, Word `.docx`, Markdown, plain text `.txt`, or an OCR scan in hOCR `.html`) into one Markdown file plus a
`structure.json` index per book, so an AI can read the book and quote it word for word with
page citations.

You run it with the numbered uv scripts in `steps/`, in order. `0-run-all.py` runs steps 1 to 4
and 7 for you and writes a report.

The result is a clean **vault** in `output/`: only the books and the files an AI needs to search,
read and cite them. Everything else (page images, drafts, review data, the run report) goes to
`work/support/`. To give the books to an AI, see section 5 and `output/VAULT-GUIDE.pdf`.

## 1. Before the first run

You need:

| Tool | Why | Check |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | runs every script and installs its pinned Python packages by itself | `uv --version` |
| Tesseract 5 with the `ara` and `script/Arabic` models | checks every PDF page against OCR; reads scanned pages when ABBYY is absent | step 1 |
| ABBYY FineReader PDF 16 (optional, recommended) | the OCR engine for scanned and text-less pages: far better Arabic than Tesseract. Its command line must be allowed to save (`FineReaderOCR.exe … /out`) | step 1 |
| Pandoc | Word files (installed automatically as `pypandoc-binary`) | step 1 |
| Poppler (optional) | `pdfinfo` / `pdffonts` diagnostics and the older v17 route | step 1 |
| Foxit PDF Editor (optional) | for looking at or fixing a PDF by hand; it has no command line, so the scripts do not use it | step 1 |

`requirements-apps.txt` lists every program with its winget id; `uv run steps/1-check-tools.py
--install-commands` prints the install commands (it runs nothing). Python packages need no install:
every script names its own and `uv run` fetches them.

How OCR is used: pages with a real text layer are read from the PDF and checked word by word against
Tesseract. Pages without one (scans, garbled fonts) are read by ABBYY FineReader when it is installed,
else by Tesseract; their text is marked ⟦OCR⟧. Set `BOOK_OCR_ENGINE=tesseract` to leave ABBYY out.
FineReader is given page images (never the PDF's own text layer) and its results are cached per batch of pages in `work/cache/abbyy/`; a failed batch falls back to Tesseract and is reported in `structure.json` (`quality.summary.ocr_engine`).

Better Tesseract: put the `tessdata_best` models for `ara` and `script/Arabic` in `<tessdata>/best/`.
Step 1 tells you when only the fast models are installed.

## 2. Put the books in place

1. Copy the books into `input/`.
2. Give each book an English title, which becomes its folder and file name. Add one line per book
   to `config/titles.yaml`:

   ```yaml
   "اسم الكتاب.pdf": "Book Title In English"
   ```

   A plain-text book `X.txt` is renamed to `X.md` by the steps (same text, word for word); its line
   may use either name.

   A book that exists only as an OCR scan in hOCR form (the Internet Archive's `<name>_hocr.html`):
   put the `.html` in `input\` with the `<name>_page_numbers.json` beside it, renamed to the same name
   with `.json`. `scripts/hocrbook.py` turns it into the book: paragraphs, headings (الباب/الفصل/المبحث/
   المطلب/الفرع), footnotes and the printed page numbers, with a few certain fixes (the comma «،» read as
   «؛», «»», «,» or a glued «ء»; Arabic-Indic digits). Every page has status `ocr`, so every citation
   says UNCERTAIN. Preview a page first: `uv run scripts/hocrbook.py preview "input\<name>.html" --page 21`
   (`stats` prints the fix counts and word confidence). Large `.html`/`.json` scans are not kept in git.

3. Optional: if the Arabic title the converter reads from the book is wrong (a garbled cover, a
   content heading), add the right one to `config/titles-ar.yaml` in the same form:

   ```yaml
   "اسم الكتاب.pdf": "اسم الكتاب"
   ```

## 3. Run everything

```powershell
uv run steps/0-run-all.py
```

It runs steps 1 to 4 and 7 in this order and writes `work/support/RUN-REPORT.md`. Books that are already up
to date are skipped, so running it again is cheap. Use `-o <folder>` for another output folder,
or `--all` to convert every book again.

## 4. The steps (run any one on its own)

| # | Script | What it does |
|---|---|---|
| 0 | `uv run steps/0-run-all.py` | runs 1 → 2 → 3 → 4 → 7, then writes `work/support/RUN-REPORT.md` |
| 1 | `uv run steps/1-check-tools.py` | checks the Python packages, Tesseract with both Arabic models, and Pandoc; installs nothing |
| 2 | `uv run steps/2-convert-books.py` | converts every new or changed book in `input/` to `output/<English title>/` and updates `output/catalog.json` |
| 3 | `uv run steps/3-validate-books.py` | validates every bundle; lists, per book, the pages to look at and the markers left in the text |
| 4 | `uv run steps/4-draft-fixes.py` | writes draft fixes for PDF books to each book's support folder `work/support/<title>/` (`--create` also makes a correction file) |
| — | *you* | check the drafts against the page images and copy the right entries into the book's correction file |
| 5 | `uv run steps/5-check-corrections.py` | checks every correction file in `config/corrections/` against its PDF |
| 6 | `uv run steps/6-apply-corrections.py` | steps 1 and 5, then converts the books whose correction file changed, then steps 3, 4 and 7; rewrites `RUN-REPORT.md` |
| 7 | `uv run steps/7-build-vault.py` | makes `output/` a clean vault: moves support files out, adds `vault.py`, `vault_mcp.py`, `AGENTS.md`, `CLAUDE.md`, `AI-INSTRUCTIONS.md`, `CASE-ANALYSIS.md`, `VAULT-GUIDE.pdf`, rebuilds `chunks.jsonl`, `vault.db` (only changed books), `llms.txt`, `INDEX.md`, `index.json` and each book's `README.md` and `parts/`, checks that nothing else is there |
| 8 | `uv run steps/8-add-book.py "<file>"` | adds ONE book start to finish: steps 1 and 5 for it, 2, 3, 4 for that book only, then 7 (`--title-en`, `--again`, `--ocr`); refuses a folder or an empty argument |
| 9 | `uv run steps/9-check-search.py` | asks the test questions in `config/search-eval.json` (one or more per book) and reports hit@1, hit@5 and MRR; `--mcp` also starts `vault_mcp.py` and calls each tool |
| 10 | `uv run steps/10-export-packs.py` | upload packs for Claude Projects, ChatGPT Projects/GPTs, NotebookLM and Gemini Gems in `exports/<app>/` (outside the vault): every passage with a citation tag, cut or grouped to each app's limits (`config/export-packs.json`), with instructions and upload notes; `--pack <name>` for one |
| 11 | `uv run steps/11-copy-vault.py "<vault folder>"` | copies the vault (`output/`) into your law project as an exact, clean mirror (old files removed; refuses any folder that is not empty or an earlier copy), runs its check there, refreshes the supporting guides in a `guides` folder next to it (outside the vault; `--no-guides` skips) and prints the MCP settings. Nothing is plugged in: plugging it into AI apps is by hand, with `PLUG-IN-GUIDE.pdf` and `PLUG-IN-AI.md` |
| 12 | `uv run steps/12-make-workspace.py "<workspace folder>"` | makes or refreshes a ready workspace for the AI that works on a case: `law-books-vault/` (step 11, checked), `Upload-packs/` (step 10), and `START-HERE.md` + `.pdf` (strength of the source, how to quote it, what is there, the path to connect, the settings to add on the AI side) and `HOWTOUSE/` (AI instructions and manual steps, without and with embeddings), with that folder's real paths filled into every setting. The guides come from `plug-in/workspace/`; every JSON and TOML setting is parsed before it is written. Refuses any folder that is not empty or an earlier workspace; `--mcp` also starts the workspace's MCP server once; `--dry-run`. Run it again after the vault changes or after moving the workspace. Nothing is plugged in |

Each script prints its own help with `--help`. Common options:
- `-o <folder>` (steps 0, 2, 3, 4, 6, 7, 8, 9, 10): the output folder. The default is `output/`. For another
  folder `X`, the support files go to its sibling `X-support/`.
- Books or folders (steps 0, 2, 5, 6): where the books are. The default is `input/`. Give the same
  folder to every step if your books are elsewhere.
- Step 2 also takes one file plus `--title-en "Title"`, for a book that is not listed in
  `config/titles.yaml`:

  ```powershell
  uv run steps/2-convert-books.py "C:/Books/كتاب.pdf" --title-en "My Book"
  ```

- To convert books one at a time, pass each file in its own run. An empty argument (for example a
  shell variable that matched no file), `.`, or a folder holding the project is refused, so a
  mistake never converts the project's own documents.
- `--ocr` (steps 0 and 2): `auto` (default) checks every page against OCR, so page statuses are
  measured, not sampled; `sample` is the quicker draft mode (books over 120 pages: 40 pages plus
  problem pages; the rest stay `unchecked`). OCR words are cached, so later runs are fast.

A book keeps the title of its first conversion: later runs convert it again into the same folder,
even if `config/titles.yaml` changes. To rename a book, run step 2 on that one file with the new
`--title-en`, then delete the old folder.

A book counts as changed, and step 2 converts it again, when:
- its file is new;
- the converter code or `config/glyph-profiles.yaml` changed; or
- its correction files were added, changed or deleted since its bundle was written; or
- its line in `config/titles-ar.yaml` changed.

Old bundles from earlier converter versions are skipped and listed as `SKIP`; convert them again
or delete them.

## 5. The vault: read the output

`output/` is the memory vault: the only folder copied into your law project and plugged into an AI,
always as a whole. Everything else here (scripts, `input/`, `work/`, `exports/`, `plug-in/`) is
supporting material that stays outside it. The vault holds only:

| File | What it is |
|---|---|
| `START-HERE.md` | where people start: what the vault is, what to copy together, what is supporting (no paths, no code) |
| `<title>/<title>.md` + `<title>/structure.json` | each book: its text and its index (below) |
| `catalog.json` | the list of all books |
| `<title>/README.md` + `<title>/parts/part-NNN.md` | each book's card (source, status, contents, laws cited) and its text in parts of about 10-15 thousand tokens, for AIs that only read files (e.g. a Filesystem MCP) |
| `INDEX.md`, `llms.txt` | the list of books with links, for people and for AIs that browse files |
| `index.json` | books, sections, parts and the article index in one JSON file |
| `AGENTS.md` (+ `CLAUDE.md` pointing to it) | the guide AI agents read first: rules, ways in, SQL recipes |
| `chunks.jsonl` | the books cut into passages, each with its citation (also for your own embedding tool, optional) |
| `vault.db` | SQLite: books, sections, pages, passages (text + citation), article references, full-text indexes |
| `vault.py` | search, read, cite, articles, topics, related and SQL tool: `uv run output/vault.py --help` |
| `vault_mcp.py` | the same tools as a read-only MCP server (`uv run output/vault_mcp.py`) |
| `AI-INSTRUCTIONS.md` | the rules any AI follows to search, read and cite (give it to the AI first) |
| `CASE-ANALYSIS.md` | the method an AI follows to analyse a legal case with the books |
| `VAULT-GUIDE.pdf` | the same for people: plugging the vault into an AI (MCP, files, embeddings) |

The vault needs nothing from the project: copy the whole folder wherever it is used. Never edit
it by hand; convert or correct books here and let step 7 rebuild it. `uv run output/vault.py check`
confirms that every book matches its index and that nothing else is in the folder.

Quick use:

```powershell
uv run output/vault.py search "التعويض عن الضرر المعنوي"
uv run output/vault.py search التعويض الضرر المعنوي --retrieval keyword   # fast BM25 keyword ranking, no models
uv run output/vault.py read "Principles of Legal Science" --page 21
uv run output/vault.py articles 120 --law "المعاملات المدنية"
uv run output/vault.py topics "الضرر المعنوي"
```

Plugging the vault into Claude Desktop, Claude Code, Cursor or another MCP app is done by hand, never
by the steps: follow `plug-in/PLUG-IN-GUIDE.pdf` (MCP path, without and with embeddings; the project
makes no embeddings) and give the AI `plug-in/PLUG-IN-AI.md`. For a workspace where the case work
happens, step 12 writes the same guidance with that folder's real paths in every setting:
`START-HERE.md`/`.pdf` and `HOWTOUSE/` next to the vault copy.

Each book gets a folder `output/<English title>/`:

| File | What it is |
|---|---|
| `<title>.md` | The book's text in reading order, word for word: headings, paragraphs, footnotes `[^id]`, tables. Every PDF page starts with `<a id="page-N" data-pdf-page="N" data-printed-page="…">`. |
| `structure.json` | The index: pages (printed page number, how the text was obtained, status), sections, paragraphs with SHA-256, footnotes, tables, every repair made, and the quality summary. Every entry gives its exact line range in the Markdown file. |

Each book's support files are in `work/support/<English title>/`: `review.json` (details for
checking), page images of the pages to look at, the fix drafts from step 4 and `steps-state.json`.

`output/catalog.json` lists all bundles. `work/support/RUN-REPORT.md` tells you, for each book:
- whether it is valid;
- the page status;
- which pages to look at;
- how many markers are left;
- where its drafts are;
- what to do next.

**Markers in the text:**

| Marker | Meaning | What to do before quoting |
|---|---|---|
| `⟦OCR⟧ … ⟦/OCR⟧` | read by OCR from the page image, not from the PDF text layer: all text of an `ocr` page, or a word whose OCR readings did not agree | check the page image |
| `⟦?⟧` | ink that could not be read | check the page image |
| `⟦TRANSCRIBED⟧ … ⟦/TRANSCRIBED⟧` | text that is only drawn (calligraphy) and was typed from the page image, recorded in the correction file | none, it was checked |

**Page status** (in `structure.json → pages` and the report):
- `verified`: OCR confirms the text layer.
- `review`: a page to look at.
- `ocr`: the page has no text layer, so its text is OCR.
- `transcribed`: the page's text was typed from the image.
- `unchecked`: the page was not compared with OCR.
- `blank`: the page has no text.

**Citing:** quote the Markdown text exactly. Give the printed page number (`data-printed-page`,
or `printed_pages` in `structure.json`), or the PDF page if there is no printed number.
`vault.py` builds the full citation for you.

## 6. Fix what is left (PDF books)

Some PDFs keep a few mistakes that no automatic rule can safely fix:
- a letter missing from the text layer;
- a plan item taken for a heading;
- a paragraph break the print gives no sign of.

You fix these once per book in its correction file, and every later conversion applies them.

1. Run `uv run steps/4-draft-fixes.py --create`. It creates `config/corrections/<book>.yaml`, the
   correction file, bound to the PDF's SHA-256. It also writes three drafts:
   - `work/support/<title>/corrections-draft.yaml`: suspicious words, such as wrong ligatures or `⟦?⟧` inside a word;
   - `work/support/<title>/headings-draft.yaml`: headings that look wrong, such as plan items or contents entries;
   - `work/support/<title>/paragraphs-draft.yaml`: paragraph breaks or joins where the spacing and punctuation
     disagree.
2. Open each listed page in the PDF. Copy only the draft entries that match the printed page into
   the correction file, and delete `review: true` from each.
3. Run `uv run steps/6-apply-corrections.py`. It checks the file, converts that book again,
   validates it and refreshes the report. Any entry that matched nothing is printed as
   `… not applied`.

What a correction file can hold. Each entry also takes `basis:`, a note saying why it is right:

```yaml
corrections:   # exact text fixes; kashida does not matter when matching
  - {page: 11, find: "فاعتب", replace: "فاعتبر", basis: "printed «فاعتبر»"}
  - {find: "^\\s*ز\\s*$", replace: "", regex: true, drop_line: true, basis: "…"}   # drop_line: remove the emptied line (no empty heading)
headings:      # text = the start of the line
  - {page: 5, text: "الفصل الأول", role: body}            # not a heading
  - {page: 17, text: "التمهيد", role: heading, level: 2}   # force a heading
paragraphs:    # text = the start of the line
  - {page: 8, text: "فالقرار الضمني", action: break}       # a new paragraph starts here
  - {page: 15, text: "بالرفض نستطيع", action: join}        # this line runs on from the one above
supplied:      # text that is only drawn, typed from the page image
  - {page: 1, lines: ["عنوان الكتاب"], replace_page: true, basis: "calligraphic cover"}
glyphs:        # one font glyph read wrongly everywhere (font without subset tag, glyph id)
  - {font: mylotus, gid: 150, text: "ضر", basis: "ligature ض+ر mapped to ر; 4 page crops"}
title_ar: "عنوان الكتاب"
authors: ["اسم المؤلف"]
```

Examples: `config/corrections/types-of-administrative-decisions.yaml`,
`config/corrections/judicial-protection.yaml` and (glyphs)
`config/corrections/effect-of-breach-of-good-faith-in-the-contract-negotiation.yaml`.
A `glyphs` entry fixes every use of that glyph in the book. Use it when the same wrong word
appears many times (for example «الرر» for «الضرر»), and check the glyph on page crops first.

**A PDF whose whole text layer is a cipher** (old Arabic DTP fonts: step 3 shows nearly every page
`ocr`, and the PDF's own text reads like «@LôìÇ†Ûbi»): decode its fonts instead of relying on OCR, with
`scripts/fontmap.py`. Keep its inputs in `config/fontmaps/<book>/` (see the two books there):

1. `uv run --script scripts/fontmap.py learn "input\<book>.pdf" learned-map.json --fonts "<cipher fonts>"` —
   aligns every glyph with Tesseract words on the page images.
2. `uv run --script scripts/fontmap.py sheet "input\<book>.pdf" <font> <gid,gid,…> sheet.png` — check by eye the
   digits, punctuation, marks, ligatures and every reading with low agreement; write them in
   `checked-readings.json` (`{"skip": true}` for a font whose own text is right).
3. `uv run --script scripts/fontmap.py write "input\<book>.pdf" learned-map.json checked-readings.json
   config/corrections/<book>-fontmap.yaml [corrections.yaml]` — the glyph readings, plus text corrections
   (e.g. Quran verses typed from the page images).
4. Convert the book (step 6), then `fontmap.py splits <book>.md <earlier OCR>.md corrections.yaml` lists
   words split before their last letters («تعا لى»); add them and convert again.

**A Word-made PDF whose words or numbers look right to the page check but are not** (pages show
`verified`, yet the text has «القارر» for «القرار», «المادة74» for «المادة 47», or years like «2212»):
the page check compares letters only. Cross-check against the page images:

1. `uv run --script scripts/glyphfix.py scan "output\<Title>"` — lists glyphs whose text layer is wrong
   where the embedded font program says otherwise: digits read as other digits («2212» for «2018»),
   and letters read as a space, so they vanish («لنجا» for «لنجاح»). Where two fonts share one name
   (a Type0 and a simple «Times New Roman»), the converter calls the Type0 one «Times New Roman#type0»,
   so each reading touches one font only. `write` saves `config/corrections/<book>-glyphs.yaml`.
   After converting again, compare the text: a glyph that is only the dots of a letter drawn apart
   from its body («فهي» turning «فهيي») is not a letter; delete its entry and convert again.
2. `uv run --script scripts/ocrcheck.py scan "output\<Title>"` — compares each page with OCR of its
   image: words whose «را» came out «ار» (Word overlaps the two letters), reversed numbers, a lost final
   «ج», «ح» or «خ», and digit glyphs. `write` saves `config/corrections/<book>-ocrcheck.yaml`. Look at a
   few of its fixes on the page images. A justification kashida that the text layer gives as a letter
   («بشةكل», «النتتتائج») is fixed by hand: a glyph reading with `text: ''` (see the
   «الضوابط القضائية» audit file).
3. Convert the book again (`steps/8-add-book.py "<file>" --again`). Write the fix files from a
   conversion that does not yet use them (delete the old file first), or the scan sees fixed text.

## 7. When something goes wrong

| Problem | What to do |
|---|---|
| Step 1 says MISSING | install what it names (Tesseract, its `ara` or `script/Arabic` model, Pandoc); open a new terminal; run step 1 again |
| `give an English title` | add the book to `config/titles.yaml`, or use step 2 with one file and `--title-en` |
| A book FAILED in step 2 | the reason is on the next line; the other books still convert |
| `correction not applied (text not found)` | the text changed since the entry was written: look at the bundle and update or delete that entry |
| Step 5 says `still marked review: true` | delete that line from the entry once you have checked it |
| Step 5 says `SKIP <file>: its PDF is not in …` | put the PDF in `input/`, or pass its folder to steps 5 and 6: `uv run steps/6-apply-corrections.py "C:/Books"` (a skipped file does not stop step 6, but its book is not converted again) |
| `the folder «…» holds another book` | two books have the same English title; give one of them another title |
| `no English title` | see `give an English title` above |
| Step 7 or `vault.py check` lists a file that does not belong | move or delete it: the vault holds only the files in section 5 |

## 8. Under the hood

The steps only run the project's tools, each with `uv run --script`:
- `scripts/book.py`: `doctor`, `convert`, `convert-all`, `validate` and `catalog`;
- `scripts/correct.py`: `init`, `suggest`, `headings`, `paragraphs`, `check` and `rebuild`;
- `scripts/fix-pdf.py`: converts one PDF and writes its drafts in one command;
- `scripts/vault-guide.py`: renders `vault/VAULT-GUIDE.md` to `VAULT-GUIDE.pdf`;
- `scripts/fontmap.py`: decodes a cipher-font PDF (`learn`, `sheet`, `write`, `splits`; section 6);
- `scripts/hocrbook.py`: an OCR scan in hOCR `.html` → the book's Markdown (`preview`, `stats`);
- `scripts/glyphfix.py`, `scripts/ocrcheck.py`: find wrong digits, vanished letters, swapped letters and lost final letters in Word-made PDFs (section 6);
- `scripts/pagecheck.py`, `scripts/wordfix.py`: check uncertain pages and broken words against the page images;
- `output/vault.py`: `chunks`, `db`, `layout` and `check` (step 7 runs them; each also runs on its own).

The vault files are kept in `vault/` (`vault.py`, `vault_mcp.py`, `AGENTS.md`, `CLAUDE.md`,
`AI-INSTRUCTIONS.md`, `CASE-ANALYSIS.md`, `VAULT-GUIDE.md`); step 7
copies them into the output folder. Edit them there, never in `output/`.

You can call these tools directly. `README.md` describes them and how the converter works.
`Review-notes.md` records the review and every fix made so far.
