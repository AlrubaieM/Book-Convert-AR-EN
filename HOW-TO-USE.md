# How to use

This project turns Arabic books (PDF, Word `.docx`, Markdown) into one Markdown file plus a
`structure.json` index per book, so an AI can read the book and quote it word for word with
page citations.

You run it with the numbered uv scripts in `steps/`, in order. `0-run-all.py` runs steps 1 to 4
for you and writes a report.

## 1. Before the first run

You need:

| Tool | Why | Check |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | runs every script and installs its pinned Python packages by itself | `uv --version` |
| Tesseract 5 with the `ara` and `script/Arabic` models | OCR checks of PDF pages | step 1 |
| Pandoc | Word files (installed automatically as `pypandoc-binary`) | step 1 |
| Poppler (optional) | only used by the older v17 route; step 1 lists it if found | step 1 |

Better OCR: put the `tessdata_best` models for `ara` and `script/Arabic` in `<tessdata>/best/`.
Step 1 tells you when only the fast models are installed.

## 2. Put the books in place

1. Copy the books into `input/`.
2. Give each book an English title, which becomes its folder and file name. Add one line per book
   to `config/titles.yaml`:

   ```yaml
   "اسم الكتاب.pdf": "Book Title In English"
   ```

## 3. Run everything

```powershell
uv run steps/0-run-all.py
```

It runs steps 1 to 4 in this order and writes `output/RUN-REPORT.md`. Books that are already up
to date are skipped, so running it again is cheap. Use `-o <folder>` for another output folder,
or `--all` to convert every book again.

## 4. The steps (run any one on its own)

| # | Script | What it does |
|---|---|---|
| 0 | `uv run steps/0-run-all.py` | runs 1 → 2 → 3 → 4, then writes `RUN-REPORT.md` |
| 1 | `uv run steps/1-check-tools.py` | checks the Python packages, Tesseract with both Arabic models, and Pandoc; installs nothing |
| 2 | `uv run steps/2-convert-books.py` | converts every new or changed book in `input/` to `output/<English title>/` and updates `output/catalog.json` |
| 3 | `uv run steps/3-validate-books.py` | validates every bundle; lists, per book, the pages to look at and the markers left in the text |
| 4 | `uv run steps/4-draft-fixes.py` | writes draft fixes for PDF books to each bundle's `_support/` folder (`--create` also makes a correction file) |
| — | *you* | check the drafts against the page images and copy the right entries into the book's correction file |
| 5 | `uv run steps/5-check-corrections.py` | checks every correction file in `config/corrections/` against its PDF |
| 6 | `uv run steps/6-apply-corrections.py` | steps 1 and 5, then converts the books whose correction file changed, then steps 3 and 4; rewrites `RUN-REPORT.md` |

Each script prints its own help with `--help`. Common options:
- `-o <folder>` (steps 0, 2, 3, 4, 6): the output folder. The default is `output/`.
- Books or folders (steps 0, 2, 5, 6): where the books are. The default is `input/`. Give the same
  folder to every step if your books are elsewhere.
- Step 2 also takes one file plus `--title-en "Title"`, for a book that is not listed in
  `config/titles.yaml`:

  ```powershell
  uv run steps/2-convert-books.py "C:/Books/كتاب.pdf" --title-en "My Book"
  ```

A book keeps the title of its first conversion: later runs convert it again into the same folder,
even if `config/titles.yaml` changes. To rename a book, run step 2 on that one file with the new
`--title-en`, then delete the old folder.

A book counts as changed, and step 2 converts it again, when:
- its file is new;
- the converter code or `config/glyph-profiles.yaml` changed; or
- its correction files were added, changed or deleted since its bundle was written.

Old bundles from earlier converter versions are skipped and listed as `SKIP`; convert them again
or delete them.

## 5. Read the output

Each book gets a folder `output/<English title>/`:

| File | What it is |
|---|---|
| `<title>.md` | The book's text in reading order, word for word: headings, paragraphs, footnotes `[^id]`, tables. Every PDF page starts with `<a id="page-N" data-pdf-page="N" data-printed-page="…">`. |
| `structure.json` | The index: pages (printed page number, how the text was obtained, status), sections, paragraphs with SHA-256, footnotes, tables, every repair made, and the quality summary. Every entry gives its exact line range in the Markdown file. |
| `_support/` | `review.json` (details for checking), page images of pages to look at, and the fix drafts from step 4. |

`output/catalog.json` lists all bundles. `output/RUN-REPORT.md` tells you, for each book:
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

## 6. Fix what is left (PDF books)

Some PDFs keep a few mistakes that no automatic rule can safely fix:
- a letter missing from the text layer;
- a plan item taken for a heading;
- a paragraph break the print gives no sign of.

You fix these once per book in its correction file, and every later conversion applies them.

1. Run `uv run steps/4-draft-fixes.py --create`. It creates `config/corrections/<book>.yaml`, the
   correction file, bound to the PDF's SHA-256. It also writes three drafts:
   - `_support/corrections-draft.yaml`: suspicious words, such as wrong ligatures or `⟦?⟧` inside a word;
   - `_support/headings-draft.yaml`: headings that look wrong, such as plan items or contents entries;
   - `_support/paragraphs-draft.yaml`: paragraph breaks or joins where the spacing and punctuation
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
headings:      # text = the start of the line
  - {page: 5, text: "الفصل الأول", role: body}            # not a heading
  - {page: 17, text: "التمهيد", role: heading, level: 2}   # force a heading
paragraphs:    # text = the start of the line
  - {page: 8, text: "فالقرار الضمني", action: break}       # a new paragraph starts here
  - {page: 15, text: "بالرفض نستطيع", action: join}        # this line runs on from the one above
supplied:      # text that is only drawn, typed from the page image
  - {page: 1, lines: ["عنوان الكتاب"], replace_page: true, basis: "calligraphic cover"}
title_ar: "عنوان الكتاب"
authors: ["اسم المؤلف"]
```

Examples: `config/corrections/types-of-administrative-decisions.yaml` and
`config/corrections/judicial-protection.yaml`.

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

## 8. Under the hood

The steps only run the project's tools, each with `uv run --script`:
- `scripts/book.py`: `doctor`, `convert`, `convert-all`, `validate` and `catalog`;
- `scripts/correct.py`: `init`, `suggest`, `headings`, `paragraphs`, `check` and `rebuild`;
- `scripts/fix-pdf.py`: converts one PDF and writes its drafts in one command.

You can call these tools directly. `README.md` describes them and how the converter works.
`Review-notes.md` records the review and every fix made so far.
