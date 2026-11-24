# Arabic PDF converter handoff — 2026-11-09

Project: C:\Users\rubaie\Projects\Codex-Book-Convert

The user's key preference is that both UV commands save to the main project folder's output directory by default, regardless of where the source PDF is stored or the command is launched. Preserve earlier runs and originals. Prefer a separate additive correction step when a draft needs repair.

- User guide: useme.txt. README.md has the same workflow and additional details.
- Convert: uv run scripts/convert.py 'C:\Books\source.pdf' --title-en 'English Book Title'
- Review: uv run scripts/apply-review.py 'output/English Book Title' --review 'C:\Books\review.yaml'
- Default folders: output/English Book Title and output/English Book Title-reviewed. Use --output for an explicit new location. Existing bundles are refused.
- Give the AI the English-named Markdown and structure.json at the bundle root. The original PDF, page images and review evidence are in _support. The section index lives in structure.json. A separate index is unnecessary for this workflow.
- apply-review.py checks both PDF and draft Markdown hashes, rebuilds the index, and preserves the automatic draft. Source-only review YAML for convert.py has a different format. See useme.txt.

Finished bundles are in output/Foundations of Judicial Apprenticeship in Criminal Courts and output/Commentary on the Civil Transactions Law. The previous working copies remain under work/conversions. The main output copies were verified against their PDF and Markdown checksums. The two default CLI paths were exercised from outside a temporary project.

Judicial apprenticeship: 12 pages, seven indexed sections, a 14-row table, 10 footnotes, and a transcribed flowchart. Civil Transactions commentary: 20 supplied pages, 16 with visually checked transcriptions and four visually blank (2, 12, 14, 16). Its _support/UV-conversion-report.md documents OCR failures on decorative text, hidden production text, a missing attribution, and two doubled lines. The additive correction script was tested for hash validation, blank pages, preserved drafts, and overwrite refusal.

For future PDFs, check flagged text against the page images. Both readers can agree on faulty PDF character maps. Exact typography and calligraphic detail are in the preserved PDF and page images. Earlier baseline delivery evidence remains in work/reports/final-delivery-report.md and work/session.
