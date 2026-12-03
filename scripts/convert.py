# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pymupdf==1.28.2", "pdfplumber==0.11.10", "fonttools==4.67.0",
#   "python-bidi==0.6.11", "pillow>=11,<13", "pyyaml==6.0.3", "regex==2026.9.29",
#   "markdown-it-py==4.2.0", "mdit-py-plugins>=0.4", "jsonschema>=4.20",
# ]
# ///
"""Convert a local Arabic PDF into a Markdown bundle.

By default this runs the route C (hybrid) converter of scripts/book.py. With --legacy,
--review or --ocr-page it runs the old page-dump converter kept below (schema v2).
"""

import argparse
from collections import Counter
from html import escape
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

import pymupdf

from bookindex import build_index
from scanlayer import invisible_scan_pages
from layout import enrich
from markdowntext import escape_label
from pipeline import ROOT, load_yaml, native, sha256, write_json
from primaryreader import read_pdf as read_primary
from secondreader import read_pdf as read_second


def corrections(path, digest, count):
    if path is None:
        return {}, {}, {}
    data = load_yaml(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("sha256") != digest:
        raise ValueError("Review SHA-256 does not match the input PDF")
    pages = data.get("pages", {})
    glyphs = data.get("glyph_decisions", {})
    labels = data.get("page_labels", {})
    if not all(isinstance(mapping, dict) for mapping in (pages, glyphs, labels)):
        raise ValueError("Review pages, glyph_decisions and page_labels must be mappings")
    for number, body in pages.items():
        if type(number) is not int or not 1 <= number <= count or not isinstance(body, str) or not body.strip():
            raise ValueError(f"Invalid reviewed transcription for PDF page {number!r}")
    for number, label in labels.items():
        if type(number) is not int or not 1 <= number <= count or not isinstance(label, str) or not label.strip():
            raise ValueError(f"Invalid printed label for PDF page {number!r}")
    return pages, glyphs, labels


def ocr_tools():
    try:
        executable = native("tesseract")
    except RuntimeError:
        return None
    data = Path(os.environ.get("TESSDATA_PREFIX", executable.parent / "tessdata"))
    if executable.is_file() and all((data / (name + ".traineddata")).is_file() for name in ("ara", "script/Arabic")):
        return {"tools": {"tesseract": {"path": str(executable)}}, "tessdata": str(data)}
    return None


def visible(page):
    return [line for line in page["lines"] if line["text"].strip() and not line.get("hidden")]


def plain(page):
    return "\n".join(line["text"] for line in visible(page))


def render_table(table):
    rows = ['<table dir="rtl">']
    for index, row in enumerate(table["cells"]):
        rows.append("<tr>")
        tag = "th" if index == 0 else "td"
        for cell in row:
            if cell is None:
                continue
            spans = "".join(f' {key}="{cell[key]}"' for key in ("rowspan", "colspan") if cell.get(key, 1) > 1)
            text = escape(cell["text"]).replace("\n", "<br>")
            rows.append(f"<{tag}{spans}>{text}</{tag}>")
        rows.append("</tr>")
    return "\n".join([*rows, "</table>"])


def page_text(page):
    tables = page.get("tables", [])
    in_table = {index for table in tables for index in table["source_lines"]}
    items = [(table["bbox"][1], render_table(table)) for table in tables]
    for index, line in enumerate(page["lines"]):
        if index in in_table or line.get("hidden") or not line["text"].strip():
            continue
        text = re.sub(r'[\\`*_~!\[\]]', lambda match: f"&#{ord(match[0])};", escape(line["text"]))
        if line.get("bold"):
            text = f"<strong>{text}</strong>"
        items.append((line["top"], f'<span dir="auto">{text}</span>'))
    blocks, lines = [], []
    for _, content in sorted(items, key=lambda item: item[0]):
        if content.startswith("<table"):
            if lines:
                blocks.append("  \n".join(lines))
                lines.clear()
            blocks.append(content)
        else:
            lines.append(content)
    if lines:
        blocks.append("  \n".join(lines))
    return "\n\n".join(blocks)


def english_title(source, title_en):
    title = (title_en if title_en is not None else source.stem).strip()
    if not title.isascii() or not re.search(r"[A-Za-z]", title):
        raise ValueError("Provide an English filename title with --title-en")
    if (re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', title) or title.endswith(".")
            or re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", title.split(".")[0].rstrip(), re.I)):
        raise ValueError("The English title must be a valid filename without a directory")
    return title


def convert(source, destination, review=None, dpi=180, ocr_psm=3, ocr_pages=(), *, title_en=None):
    title = english_title(source, title_en)
    if destination is None:
        destination = ROOT / "work" / "legacy" / title
    if Path(destination).absolute().resolve().is_relative_to((ROOT / "output").resolve()):
        raise ValueError("--legacy bundles keep page images and review data in their own _support folder; "
                         "output/ is the AI vault and takes only route C bundles. Choose a folder outside output/ "
                         "(default: work/legacy/<title>)")
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"Output already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".convert-", dir=destination.parent) as temp:
        staging = Path(temp) / "bundle"
        support = staging / "_support"
        assets = support / "pages"
        assets.mkdir(parents=True)
        original = support / "source.pdf"
        shutil.copyfile(source, original)
        digest = sha256(original)
        if sha256(source) != digest:
            raise ValueError("Input PDF changed while it was being copied")

        with pymupdf.open(original) as pdf:
            if not pdf.is_pdf or pdf.needs_pass or not len(pdf):
                raise ValueError("Expected a readable, nonempty PDF")
            reviewed, glyphs, labels = corrections(review, digest, len(pdf))
            page_labels = [labels.get(page.number + 1, page.get_label() or None) for page in pdf]
            outline = pdf.get_toc()
            forced = set(ocr_pages)
            if any(not 1 <= number <= len(pdf) for number in forced):
                raise ValueError("--ocr-page refers to a page outside the PDF")
            if forced.intersection(reviewed):
                raise ValueError("A page cannot use both --ocr-page and a supplied transcription")
            tools = ocr_tools()
            if forced and tools is None:
                raise ValueError("--ocr-page requires local Tesseract with ara and script/Arabic models")
            scan_ocr = invisible_scan_pages(pdf) - set(reviewed) if tools is not None else set()
            forced.update(scan_ocr)
            if scan_ocr:
                print(f"Re-OCRing {len(scan_ocr)} scanned pages with invisible text layers…", flush=True)
            decisions = {**glyphs, "settings": {"pages": {number: {"force_ocr": True} for number in forced}}}
            print(f"Reading {len(pdf)} PDF pages through two native readers…", flush=True)
            try:
                primary = read_primary(original, decisions)
            except ValueError as exc:
                if "Unresolved font glyph identity" not in str(exc):
                    raise
                primary = None
                primary_error = str(exc)
            secondary = read_second(original, decisions)
            data = primary if primary is not None else secondary
            print("Checking tables and image text…", flush=True)
            data = enrich(original, data, tools, Path(temp) / "ocr", skip_ocr_pages=reviewed, ocr_psm=ocr_psm)

            report = {"source_name": source.name, "sha256": digest, "dpi": dpi,
                      "ocr_available": tools is not None, "ocr_psm": ocr_psm, "pages": []}
            if primary is None:
                report["primary_reader_error"] = primary_error
            blocks = [f"# {escape_label(source.stem)}"]
            issues = [*data["issues"], *secondary["issues"]] if primary is not None else data["issues"]
            for page, reading, cross in zip(pdf, data["pages"], secondary["pages"], strict=True):
                number = page.number + 1
                filename = f"page-{number:04d}.png"
                page.get_pixmap(dpi=dpi, alpha=False, annots=True).save(assets / filename)
                details = [{key: value for key, value in issue.items() if key != "render"}
                           for issue in issues if issue.get("page") == number]
                page_issues = Counter(issue["kind"] for issue in details)
                alternate = plain(cross)
                agrees = number not in forced and primary is not None and plain(primary["pages"][page.number]) == alternate
                status = "supplied-transcription" if number in reviewed else "review-needed" if (
                    page_issues or not agrees or reading.get("ocr") or not visible(reading)) else "native-readers-agree"
                report["pages"].append({
                    "page": number, "image": f"pages/{filename}", "status": status,
                    "native_readers_agree": agrees, "issues": dict(page_issues),
                    "forced_ocr": number in forced,
                    "invisible_scan_text": number in scan_ocr,
                    "issue_details": details,
                    "table_rows": [len(table["rows"]) for table in reading["tables"]],
                    "images": reading["image_regions"],
                    "ocr": [{"clip": item["clip"], "readings": item["readers"]} for item in reading["ocr"]],
                    "alternate_native": None if agrees else alternate,
                    "primary_native": plain(primary["pages"][page.number]) if primary is not None and (
                        number in reviewed or not agrees) else None,
                })
                body = reviewed[number].strip() if number in reviewed else page_text(reading)
                blocks.append(f'<a id="pdf-page-{number}"></a>\n\n## صفحة PDF {number}')
                if body:
                    blocks.append('<div dir="rtl">\n\n' + body + '\n\n</div>')
            report["document_issues"] = dict(Counter(i["kind"] for i in issues if not i.get("page")))
        markdown = staging / f"{title}.md"
        markdown.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
        statuses = [page["status"] for page in report["pages"]]
        write_json(staging / "structure.json", build_index(markdown, page_labels, outline, digest, statuses))
        write_json(support / "review.json", report)
        staging.rename(destination)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="new bundle directory (route C: output/<English title>; --legacy: work/legacy/<English title>, never output/)")
    parser.add_argument("--title-en", help="English book title for the Markdown filename (default: English PDF filename)")
    parser.add_argument("--review", type=Path, help="optional SHA-256-bound YAML with reviewed page transcriptions")
    parser.add_argument("--dpi", type=int, default=180, help="page image resolution, from 96 to 400")
    parser.add_argument("--ocr-psm", type=int, choices=(3, 6, 11), default=3,
                        help="OCR layout: 3 automatic, 6 one text block, 11 sparse")
    parser.add_argument("--ocr-page", type=int, action="append", default=[],
                        help="OCR a 1-based PDF page even when it has a text layer; repeat for more pages")
    parser.add_argument("--force", action="store_true", help="route C only: replace an existing bundle")
    parser.add_argument("--legacy", action="store_true",
                        help="use the old page-dump converter (schema v2); implied by --review and --ocr-page")
    args = parser.parse_args()
    if not 96 <= args.dpi <= 400:
        parser.error("--dpi must be between 96 and 400")
    if not (args.legacy or args.review or args.ocr_page):
        # Route C (hybrid): headings, footnotes, glyph repair, structure.json v3. See scripts/book.py.
        import book

        argv = ["convert", str(args.pdf)]
        if args.output is not None:  # the old --output named the bundle folder itself
            argv += ["-o", str(args.output.absolute().parent), "--title-en", args.output.name]
            if args.title_en and args.title_en != args.output.name:
                print(f"note: the bundle folder name '{args.output.name}' is used as the title (route C names the "
                      f"folder and the Markdown file alike)", file=sys.stderr)
        elif args.title_en:
            argv += ["--title-en", args.title_en]
        if args.force:
            argv.append("--force")
        sys.exit(book.main(argv))
    try:
        source = args.pdf.resolve()
        title = english_title(source, args.title_en)
        destination = args.output.absolute() if args.output is not None else ROOT / "work" / "legacy" / title
        report = convert(source, destination, args.review, args.dpi, args.ocr_psm, args.ocr_page, title_en=title)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Conversion failed: {exc}\n")
    count = sum(page["status"] == "review-needed" for page in report["pages"])
    print(f"{destination / (title + '.md')} | {len(report['pages'])} pages | {count} pages need text review")


if __name__ == "__main__":
    main()
