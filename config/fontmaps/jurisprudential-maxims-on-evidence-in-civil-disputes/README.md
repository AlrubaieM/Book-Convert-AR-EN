# Font map: «القواعد الفقهية المتعلقة بالإثبات في النزاعات الحقوقية»

The PDF's text layer is a legacy cipher (Rateblotusb22, AL-MohanadBold, AL-Mateen, JFFlat and KFGQPC
Quran-page fonts). These files rebuild `config/corrections/jurisprudential-maxims-on-evidence-in-civil-disputes.yaml`:

- `learned-map.json`: `uv run --script scripts/fontmap.py learn "input/<book>.pdf" learned-map.json --fonts "^(Rateblotusb22|AL-MohanadBold|AL-Mateen|JFFlat)$"`
- `checked-readings.json`: readings checked by eye on contact sheets (`fontmap.py sheet`); they win over the learned ones
- `corrections.yaml`: text corrections copied under `corrections:` (Quran verses typed from the page images,
  list-marker and split-word fixes)

Rebuild: `uv run --script scripts/fontmap.py write "input/<book>.pdf" learned-map.json checked-readings.json config/corrections/jurisprudential-maxims-on-evidence-in-civil-disputes.yaml corrections.yaml`,
then `uv run steps/6-apply-corrections.py`.
