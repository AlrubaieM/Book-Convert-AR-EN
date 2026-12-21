# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pymupdf==1.28.2", "pdfplumber==0.11.10", "fonttools==4.67.0", "python-bidi==0.6.11",
#   "pillow>=11", "pyyaml==6.0.3", "regex==2026.9.29", "markdown-it-py==4.2.0",
#   "mdit-py-plugins>=0.4", "jsonschema>=4.20", "pypandoc-binary==1.17",
# ]
# ///
"""Convert Arabic books (PDF, DOCX, Markdown, an hOCR .html scan) into one cited-ready Markdown file plus structure.json.

Commands:
  doctor                      report Python packages, Poppler, Tesseract models and Pandoc
  convert INPUT               convert one book into OUTPUT/<English title>/
  convert-all INPUT_DIR       convert every PDF, DOCX, MD and hOCR .html file, then write catalog.json
  validate BUNDLE...          check structure.json against the schema, hashes and line ranges
  catalog OUTPUT_DIR          rebuild catalog.json and flag stale bundles
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))

import booktools  # noqa: E402
import bundle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KINDS = {".pdf": "pdf", ".docx": "docx", ".md": "md", ".html": "hocr"}
WINDOWS_RESERVED = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.I)


def english_title(source: Path, given: str | None, titles: dict) -> str:
    import unicodedata

    key = unicodedata.normalize("NFC", source.name).replace("‎", "")
    title = (given or titles.get(key) or source.stem).strip()
    if not title.isascii() or not re.search(r"[A-Za-z]", title):
        raise ValueError(f"{source.name}: give an English title with --title-en (or add it to config/titles.yaml)")
    if re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', title) or title.endswith(".") or WINDOWS_RESERVED.fullmatch(title):
        raise ValueError(f"{title!r} is not a valid folder name")
    return title


def load_titles() -> dict:
    path = ROOT / "config" / "titles.yaml"
    if not path.is_file():
        return {}
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def tool_summary(kind: str) -> dict:
    import importlib.metadata as meta

    result = {}
    for name in ("pymupdf", "pdfplumber", "fonttools", "markdown-it-py"):
        try:
            result[name] = meta.version(name)
        except meta.PackageNotFoundError:
            pass
    if kind == "pdf":
        t = booktools.tesseract()
        if t:
            result["tesseract"] = t["version"]
            result["tesseract_models"] = t["model_set"]
    if kind == "docx":
        p = booktools.pandoc()
        if p:
            result["pandoc"] = p["version"]
    return result


def pdf_structure(model: dict, index: dict) -> tuple[dict, dict, dict]:
    A = model["assembled"]
    rules = model["learned_rules"]
    uses = model["learned_uses"]
    learned = []
    for ident, rule in sorted(rules.items(), key=lambda kv: (-kv[1]["votes"], str(kv[0]))):
        method = "embedded-font-cmap+ocr-check" if rule.get("basis") == "embedded-font-cmap" else "ocr-vote"
        learned.append({"method": method, "font": ident[0][0], "glyph_ids": [g[1] for g in ident],
                        "from": "".join(g[2] for g in ident), "to": rule["text"], "votes": rule["votes"],
                        "observations": rule["observations"], "uses": uses.get(ident, 0),
                        "examples": rule["examples"][:3]})
    profile = [{"method": "profile", "font": f, "glyph_id": g, "from": src, "to": to, "uses": n}
               for (f, g, src, to), n in sorted(model["profile_uses"].items(), key=lambda kv: str(kv[0]))]
    pages = index["pages"]
    statuses = Counter(p["status"] for p in pages)
    sources = Counter(p["text_source"] for p in pages)
    compared = sum(s.get("compared", 0) for s in model["ocr_stats"].values())
    matched = sum(s.get("matched", 0) for s in model["ocr_stats"].values())
    footnotes = [o for o in index["objects"] if o["kind"] == "footnote"]
    repairs = {"learned_glyphs": learned, "profile_glyphs": profile, "diacritics": dict(model["mark_fixes"]),
               "ocr_lines": sum(p["ocr_lines"] for p in pages), "gaps": sum(p["gaps"] for p in pages),
               "ocr_words": sum(p["ocr_words_inserted"] for p in pages),
               "repaired_words": sum(p["repaired_words"] for p in pages),
               "corrections": model["corrections"], "transcriptions": model["supplied"],
               "glyph_readings": model.get("glyph_readings", []), "layout": dict(model["layout_fixes"]),
               "heading_overrides": model["heading_overrides"], "paragraph_overrides": model["paragraph_overrides"]}
    if model["ocr_unavailable"] and any(p["status"] == "review" and p["text_source"] in ("ocr", "empty") for p in pages):
        print("WARNING: Tesseract is not available, so scanned pages kept only the PDF's own OCR layer or no text; "
              "run `book.py doctor`.", file=sys.stderr)
    removed = Counter(r["rule"] for r in A.get("removed", []) if r.get("text"))  # merged heading lines are not furniture
    furniture = {"lines_removed": sum(removed.values()), "by_rule": dict(removed)}
    quality = {"summary": {
        "pages": len(pages), "status": dict(statuses), "text_source": dict(sources),
        "ocr_word_agreement": round(matched / compared, 3) if compared else None,
        "ocr_checked_pages": len(model["ocr_pages"]), "ocr_models": model["ocr_model_set"],
        "ocr_engine": {"abbyy_finereader_pages": len((model.get("ocr_engine_pages") or {}).get("abbyy", [])),
                       "abbyy_finereader_errors": model.get("ocr_engine_errors") or []},
        "sections": len(index["sections"]), "footnotes": len(footnotes),
        "footnotes_without_reference": sum(not f["referenced"] for f in footnotes),
        "tables": sum(o["kind"] == "table" for o in index["objects"]),
        "second_reader_pages": len(model["provenance"]["second_reader_pages"]),
        "open_structure_findings": len(A.get("issues", [])), "typography": model["typography"]},
        "how_to_read": {
            "verified": ("OCR of the page image confirms the letters of at least 85% of the native words that were "
                         "not machine-repaired (repaired_words counts the others; every repair is listed in repairs)"),
            "citation": ("find a passage through sections → blocks; quote the block's markdown_lines and give "
                         "blocks[].printed_pages (or pdf_pages); check the block sha256 against the quoted lines; "
                         "compare text after Unicode NFC normalisation"),
            "unchecked": "native text layer, not compared with OCR",
            "review": "OCR confirms fewer than 85% of the words, or unreadable ink was found (⟦?⟧)",
            "ocr": "the page has no usable text layer; its text is OCR (marked ⟦OCR⟧ in the Markdown)",
            "transcribed": ("the page's text is only drawn (calligraphy, artwork); it was transcribed from the page "
                            "image (marked ⟦TRANSCRIBED⟧; see repairs.transcriptions)"),
            "blank": "no text on the page"}}
    grouped = {}
    for issue in A.get("issues", []):
        entry = grouped.setdefault(issue["kind"], {"count": 0, "examples": []})
        entry["count"] += 1
        if len(entry["examples"]) < 15:
            entry["examples"].append({"pdf_page": issue.get("page"), "line": issue.get("line"),
                                      "text": (issue.get("text") or "")[:120]})
    review = {"pages_to_check": [{"pdf_page": p["pdf_page"], "status": p["status"], "ocr_agreement": p["ocr_agreement"],
                                  "gaps": p["gaps"], "ocr_lines": p["ocr_lines"]}
                                 for p in pages if p["status"] in ("review", "ocr")],
              "structure_findings": grouped,
              "reader_findings": dict(model["reader_issues"].most_common()),
              "reader_provenance": model["provenance"],
              "ocr_unavailable": model["ocr_unavailable"],
              "ocr_word_replacements": model["ocr_word_log"][:500],
              # every possible paragraph mistake, for `correct.py paragraphs` (structure_findings keeps 15 examples)
              "paragraph_candidates": model.get("paragraph_candidates", []),
              "diacritic_changes": model["mark_log"][:500],
              "seconds": model["seconds"],
              "ocr_errors": {str(k): v["ocr_error"] for k, v in model["ocr_stats"].items() if v.get("ocr_error")}}
    return {"repairs": repairs, "furniture": furniture, "quality": quality}, review, {}


def convert(source: Path, out_dir: Path, *, title_en: str, title_ar: str | None = None, authors=(),
            ocr: str = "auto", reader: str = "auto", page_images: str = "review", force: bool = False,
            heading_pattern: str | None = None, corrections_file: Path | None = None) -> Path:
    """``corrections_file``: extra YAML of final text corrections; files in config/corrections/
    whose source_sha256 matches the input are always applied."""
    kind = KINDS.get(source.suffix.lower())
    if kind is None:
        raise ValueError(f"Unsupported input type: {source.suffix}")
    destination = out_dir / title_en
    if destination.exists() and not force:
        raise FileExistsError(f"Output already exists: {destination} (use --force to replace this bundle)")
    info = {"file_name": source.name, "sha256": bundle.file_sha256(source), "bytes": source.stat().st_size, "kind": kind}
    converter = bundle.converter_info(tool_summary(kind))
    markdown_name = f"{title_en}.md"
    extra, review, support = {}, None, {}
    if kind == "pdf":
        import pymupdf

        import pdfbook
        import render

        import textfix

        book_data = textfix.load_book_data(ROOT / "config" / "corrections", info["sha256"])
        if corrections_file is not None:
            folder = ROOT / "config" / "corrections"
            if corrections_file.resolve().parent != folder.resolve():  # files in that folder are already loaded
                extra_data = textfix.load_book_data(corrections_file.parent, info["sha256"], only=corrections_file.name)
                if not (extra_data["corrections"] or extra_data["supplied"] or extra_data["headings"]
                        or extra_data["paragraphs"] or extra_data["glyphs"] or extra_data["title_ar"]):
                    raise ValueError(f"{corrections_file.name}: its source_sha256 does not match {source.name}")
                for key_name in ("corrections", "supplied", "headings", "paragraphs", "glyphs", "authors"):
                    book_data[key_name] += extra_data[key_name]
                book_data["title_ar"] = extra_data["title_ar"] or book_data["title_ar"]
        given_title = bool(title_ar)  # --title-ar (config/titles-ar.yaml): checked by a person
        title_ar = title_ar or book_data["title_ar"]
        authors = list(authors) or book_data["authors"]
        with TemporaryDirectory(prefix=".book-") as temp:
            model = pdfbook.convert_pdf(source, work_dir=Path(temp), ocr_mode=ocr, reader=reader, title_ar=title_ar,
                                        corrections=book_data["corrections"], supplied=book_data["supplied"],
                                        headings=book_data["headings"], paragraphs=book_data["paragraphs"],
                                        glyphs=book_data["glyphs"], checked_pages=book_data["checked_pages"])
        model["title_from_corrections"] = bool(book_data["title_ar"]) and title_ar == book_data["title_ar"]
        model["title_given"] = given_title
        markdown, index = render.render_pdf(model, title_en=title_en, source=info, converter=converter,
                                            markdown_name=markdown_name)
        info["page_count"] = model["page_count"]
        extra, review, _ = pdf_structure(model, index)
        extra["outline"] = [{**o, "anchor": f"#page-{o['pdf_page']}"} for o in model["outline"]]
        metadata = model["metadata"]
        if page_images != "none":
            wanted = {p["pdf_page"] for p in index["pages"]
                      if page_images == "all" or p["status"] in ("review", "ocr")}
            with pymupdf.open(source) as doc:
                for number in sorted(wanted):
                    pix = doc[number - 1].get_pixmap(dpi=150, alpha=False)
                    support[f"pages/page-{number:04d}.png"] = pix.tobytes("png")
    elif kind == "hocr":  # an OCR scan in hOCR form (Internet Archive): see scripts/hocrbook.py
        import hocrbook
        import textfix

        book_data = textfix.load_book_data(ROOT / "config" / "corrections", info["sha256"])
        title_ar = title_ar or book_data["title_ar"]
        authors = list(authors) or book_data["authors"]
        markdown, index = hocrbook.render_hocr(source, title_ar=title_ar, title_en=title_en,
                                               corrections=book_data["corrections"])
        info["page_count"] = len(index["pages"])
        metadata = {}
        statuses = Counter(p["status"] for p in index["pages"])
        footnotes = [o for o in index["objects"] if o["kind"] == "footnote"]
        extra = {"repairs": {"learned_glyphs": [], "profile_glyphs": [], "diacritics": {},
                             "ocr_lines": sum(p["ocr_lines"] for p in index["pages"]),
                             "gaps": sum(p["gaps"] for p in index["pages"]), "hocr_fixes": index["hocr_fixes"],
                             "corrections": book_data["corrections"]},
                 "furniture": {"lines_removed": index["hocr_fixes"].get("page_numbers_removed", 0),
                               "by_rule": {"page number": index["hocr_fixes"].get("page_numbers_removed", 0)}},
                 "outline": [],
                 "quality": {"summary": {"pages": len(index["pages"]), "status": dict(statuses),
                                         "text_source": dict(Counter(p["text_source"] for p in index["pages"])),
                                         "sections": len(index["sections"]), "footnotes": len(footnotes),
                                         "ocr_word_confidence": index["word_confidence"],
                                         "heading_source": index["heading_source"]},
                             "how_to_read": {
                                 "ocr": "the whole text is OCR of the page images (hOCR); check the page before quoting",
                                 "blank": "no text on the page",
                                 "citation": "cite the PDF page and printed page of the nearest page anchor above"}}}
    else:
        import textbook

        if kind == "docx":
            markdown, index = textbook.render_docx(source, title_ar=title_ar, title_en=title_en, source_info=info,
                                                   converter=converter, heading_pattern=heading_pattern)
        else:
            markdown, index = textbook.render_md(source, title_ar=title_ar, title_en=title_en)
        info["page_count"] = None
        metadata = {}
        extra = {"repairs": {"learned_glyphs": [], "profile_glyphs": [], "diacritics": {}, "ocr_lines": 0, "gaps": 0},
                 "furniture": {}, "outline": [],
                 "quality": {"summary": {"sections": len(index["sections"]), "blocks": len(index["blocks"]),
                                         "footnotes": sum(o["kind"] == "footnote" for o in index["objects"]),
                                         "heading_source": index.get("heading_source"),
                                         "digits_folded_to_western": index.get("digits_folded", 0)},
                             "how_to_read": {"citation": "no printed pages: cite the section title and block id"}}}
    structure = {
        "schema": "book-bundle/structure-v3", "schema_version": 3, "converter": converter,
        "document": {"title": index["title"], "title_en": title_en, "title_source": index["title_source"],
                     "authors": list(authors), "language": "ar", "direction": "rtl",
                     "metadata": metadata, "source": info},
        "markdown": {}, "pages": index["pages"], "sections": index["sections"], "blocks": index["blocks"],
        "objects": index["objects"], **extra,
    }
    path = bundle.write_bundle(destination, markdown_name, markdown, structure, review=review, support=support,
                               force=force)
    summary = structure["quality"]["summary"]
    print(f"OK {path / markdown_name} | " + ", ".join(f"{k}={v}" for k, v in summary.items()
                                                       if k in ("pages", "status", "sections", "footnotes",
                                                                "ocr_word_agreement", "blocks")))
    return path


def cmd_doctor(_args) -> int:
    report = booktools.report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if booktools.tesseract() and booktools.pandoc() else 1


def cmd_convert(args) -> int:
    source = args.input.resolve()
    title = english_title(source, args.title_en, load_titles())
    convert(source, args.output.resolve(), title_en=title, title_ar=args.title_ar, authors=args.author,
            ocr=args.ocr, reader=args.reader, page_images=args.page_images, force=args.force,
            heading_pattern=args.heading_pattern, corrections_file=args.corrections)
    return 0


def cmd_convert_all(args) -> int:
    titles = load_titles()
    failures = 0
    for source in sorted(args.input_dir.iterdir()):
        if source.suffix.lower() not in KINDS or not source.is_file():
            continue
        try:
            title = english_title(source, None, titles)
            convert(source.resolve(), args.output.resolve(), title_en=title, ocr=args.ocr, reader=args.reader,
                    page_images=args.page_images, force=args.force)
        except Exception as exc:  # one bad book must not stop the batch
            failures += 1
            print(f"FAILED {source.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
    data = bundle.catalog(args.output.resolve(), [args.input_dir.resolve()])
    print(f"catalog.json: {len(data['books'])} bundles")
    return 1 if failures else 0


def cmd_validate(args) -> int:
    bad = 0
    for path in args.bundle:
        errors = bundle.validate_bundle(path)
        print(f"{'OK ' if not errors else 'BAD'} {path}")
        for error in errors:
            print("   ", error)
        bad += bool(errors)
    return 1 if bad else 0


def cmd_catalog(args) -> int:
    data = bundle.catalog(args.output.resolve(), [p.resolve() for p in args.input])
    for book in data["books"]:
        print(f"{book['status']:16} {book['folder']}")
    return 0


def main(argv=None) -> int:
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="report installed tools").set_defaults(func=cmd_doctor)

    def common(p):
        p.add_argument("-o", "--output", type=Path, default=ROOT / "output", help="output folder (default: output/)")
        p.add_argument("--ocr", choices=("auto", "all", "sample", "none"), default="auto",
                       help="OCR check: auto/all = every page; sample = every page up to 120 pages, else 40 "
                            "sampled + problem pages (faster drafts; unsampled pages stay unchecked)")
        p.add_argument("--reader", choices=("auto", "primary", "second"), default="auto")
        p.add_argument("--page-images", choices=("review", "all", "none"), default="review",
                       help="PNG page images in the support folder (work/support/<title>/pages) (default: pages that need review or are OCR)")
        p.add_argument("--force", action="store_true", help="replace an existing bundle of the same title")

    c = sub.add_parser("convert", help="convert one book")
    c.add_argument("input", type=Path)
    c.add_argument("--title-en", help="English title (folder and file name)")
    c.add_argument("--title-ar", help="Arabic title, when it cannot be read from the book")
    c.add_argument("--author", action="append", default=[], help="author name; repeat for several")
    c.add_argument("--heading-pattern", help="DOCX only: regular expression for paragraphs that are headings")
    c.add_argument("--corrections", type=Path,
                   help="PDF only: YAML of final text corrections bound to this PDF's SHA-256 "
                        "(see scripts/correct.py); config/corrections/*.yaml are applied automatically")
    common(c)
    c.set_defaults(func=cmd_convert)
    a = sub.add_parser("convert-all", help="convert every PDF/DOCX/MD/hOCR HTML in a folder")
    a.add_argument("input_dir", type=Path)
    common(a)
    a.set_defaults(func=cmd_convert_all)
    v = sub.add_parser("validate", help="validate bundles")
    v.add_argument("bundle", type=Path, nargs="+")
    v.set_defaults(func=cmd_validate)
    k = sub.add_parser("catalog", help="rebuild catalog.json")
    k.add_argument("output", type=Path)
    k.add_argument("--input", type=Path, action="append", default=[], help="input folder(s) to check sources against")
    k.set_defaults(func=cmd_catalog)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
