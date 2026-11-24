# Final delivery report

Delivered the reusable UV/Python converter and verified sample under the user's instruction to finish with documented edge cases for later PDF testing.

## Delivered files

- `README.md`: setup, commands, configuration and review workflow.
- `scripts/pipeline.py`: preflight, discover, configure, scan, build, verify, publish, report and fixture commands.
- `work/staging/Moral-damage-compensation.md`: verified sample Markdown.
- `tests/fixtures/expected/Moral-damage-compensation.expected.md`: agent-reviewed regression snapshot. This is not a claim of user approval of these exact bytes.
- `work/fixture-results/result.json`: detailed verification evidence.
- `work/reports/delivery-manifest.json`: source, sample and program checksums.

## Observed final verification

The final full test run enabled full sample and slow OCR checks. All 124 tests passed with no skips. The independent Civil Transactions fixture exercised 122 pages and 721 articles through each native reader; this was structural testing, not a published conversion of that book.

```
WARN `--no-project` was provided, but no project was found
warning: `--no-sync` has no effect when used alongside `--no-project`
CIVIL_FIXTURE {"reader": "primary", "pages": 122, "articles": 721, "styles": {"part": 14, "ch": 44, "sec": 82, "div": 0}, "doubled_bodies": 607, "title_duplicate_glyphs": 17, "duplicate_glyphs": 49}
CIVIL_FIXTURE {"reader": "second", "pages": 122, "articles": 721, "styles": {"part": 14, "ch": 44, "sec": 82, "div": 0}, "doubled_bodies": 607, "title_duplicate_glyphs": 17, "duplicate_glyphs": 49}
............................................................................................................................
----------------------------------------------------------------------
Ran 124 tests in 217.862s

OK
```

The final sample run reported:

```
DOC Moral-damage-compensation pages=15 divisions=22 articles=0 footnotes=33
A1 Preflight: deficiencies=0 PASS
A2 Coverage: deficiencies=0 PASS
A3 Letter conservation: deficiencies=0 PASS
A4 Reader agreement: deficiencies=0 PASS
A5 Exact wording: deficiencies=0 PASS
A6 Order: deficiencies=0 PASS
A7 Structure: deficiencies=0 PASS
A8 IDs and links: deficiencies=0 PASS
A9 Markdown and characters: deficiencies=0 PASS
A10 Visual checks: deficiencies=0 PASS
A11 Determinism: deficiencies=0 PASS
A12 Mutation: rejected=14 N/A=0 deficiencies=0 PASS
RESULT Moral-damage-compensation PASS open=0
```

The supplied PDF remains unchanged by SHA-256. The expected Markdown snapshot matches the delivered sample byte for byte. The manifest records both hashes. Source-bound review records cover font glyphs, reading order, page layouts, headings, removals, marked passages and OCR discrepancies. The final sample has 15 pages, 22 divisions and 33 footnotes; all 14 mutation checks were rejected.

## Reusable behavior

The implementation provides independent native readers, embedded font mapping, Arabic and mixed-direction reading, locally installed dual OCR, per-page calibration, source-bound corrections, column and table handling, footnote references, source provenance, comparison inputs, deterministic regeneration and guarded publication. The sample is a test fixture, not a hard-coded production document. New PDFs require their own scan, configuration and review of unresolved evidence.

## Known limitations and deferred testing

Further PDF testing is needed for complex scanned tables, OCR footnote binding, cover/title footnotes, merged HTML tables with footnotes, unusual annotations and back-matter boundaries, and other producer/layout combinations. Literal Markdown footnote-like syntax outside table cells needs more escaping tests. These are documented limitations, not claims of universal Arabic PDF correctness.

Live GitHub navigation and Obsidian rendering were not checked. Local Markdown rendering, footnote parsing and round-trip checks were exercised; the required RTL wrapper can affect Obsidian HTML rendering.

The prompt's expected heading example differs from the source-preserving output by one space before a colon. The native readings retain that space; the source was not changed to match an example. The source's three-digit `434` date reading is retained with its review note rather than expanded speculatively.

No production document was configured or published. No commit or push was made. Additional feature expansion is deferred under the user's delivery direction.
