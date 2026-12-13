# Font map: qadeda.pdf («القضاء الإداري ديوان المظالم في المملكة العربية السعودية»)

A Word document printed to PDF (PScript5) with Type 3 fonts whose codes are a cipher (TTE2462A40t00 body,
TTE23DBF18t00 footnotes, TTE23F6260t00 headings, smaller ones). These files rebuild
`config/corrections/administrative-judiciary-fontmap.yaml`:

- `learned-map.json`: `uv run --script scripts/fontmap.py learn input/qadeda.pdf learned-map.json --fonts "^TTE"`
- `checked-readings.json`: readings checked on contact sheets (`fontmap.py sheet`); `{"skip": true}` for the
  fonts whose own text layer is right (Latin text and digits)
- `reference-ocr.md`: the book's earlier ABBYY reading, used only to find split words
- `corrections.yaml`: `uv run --script scripts/fontmap.py splits <trial .md> reference-ocr.md corrections.yaml`
  (words the reader split before their last letters, e.g. «تعا لى»)

Rebuild: `uv run --script scripts/fontmap.py write input/qadeda.pdf learned-map.json checked-readings.json config/corrections/administrative-judiciary-fontmap.yaml corrections.yaml`,
then `uv run steps/2-convert-books.py input/qadeda.pdf` (or step 6).
