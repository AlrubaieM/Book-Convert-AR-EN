# Arabic PDF conversion implementation plan

Objective: implement the v17 prompt locally, test the supplied PDF as a fixture,
and publish only independently verified complete Markdown.

Constraints: Python 3.12 through the existing uv environment; local processing;
unchanged originals; no commits, global changes, or OCR model downloads.
The sample is test data, never a parser constant. No claim of support for every
possible PDF can be established from a finite test suite.

1. Establish preflight and native-tool paths; validate required packages/models.
2. Implement separately written pdfplumber and PyMuPDF glyph readers, font audit,
   local dual-model OCR, geometry, normalization, and review evidence.
3. Implement recursive discovery, configuration, hierarchy, footnotes, Markdown,
   staging, independent verification, recovery, and publication.
4. Run unit/adversarial PDF tests and sample fixture; inspect page renders and
   record decisions. Check requirements against actual results before completion.

Risks: shared ToUnicode defects require cmap and rendered evidence; OCR is
   inherently uncertain and must be labelled; missing review evidence blocks
   publication; a verifier must reject corrupted output independently.

Outcomes: verified output; correctly marked unresolved readings; or an explicit
   blocked document with retained staging and actionable review evidence.

Decision points: ambiguous printed wording, missing native tools/models, and
   user review of the completed sample before recording a golden fixture.

Impact: staging prevents an incomplete extraction replacing accepted output;
   independent re-reading and mutations reduce false success; persistent source
   hashes invalidate stale decisions when inputs change.

Current: preflight implemented; package mdit-py-plugins installed project-locally.
