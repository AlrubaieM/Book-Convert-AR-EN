# /// script
# requires-python = ">=3.12"
# dependencies = ["pymupdf==1.28.2", "markdown-it-py==4.2.0"]
# ///
"""Render a Markdown guide (vault/VAULT-GUIDE.md) to an A4 PDF.

    uv run --script scripts/vault-guide.py vault/VAULT-GUIDE.md output/VAULT-GUIDE.pdf

Headings, paragraphs, lists, tables and code blocks are kept. Arabic words are shaped and set
right to left with a system font that has Arabic letters (Arial, Tahoma or Segoe UI on Windows;
DejaVu Sans or Noto Sans Arabic elsewhere). Code lines too long for the page are broken onto the
next line (indented), never cut off.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from markdown_it import MarkdownIt
import pymupdf

FONT_CANDIDATES = (
    "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/tahoma.ttf", "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)
MONO_CANDIDATES = ("C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/cour.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/System/Library/Fonts/Menlo.ttc")

# Shaded boxes (code, table headers) have no padding above or below: MuPDF's Story paints that padding
# of boxes from earlier pages again on every later page, as thin gray strips. The code box gets its
# space from the <code> block inside it instead, the header row from its line height.
CSS = """
@font-face {font-family: body; src: url(body.ttf);}
@font-face {font-family: mono; src: url(mono.ttf);}
* {font-family: body;}
body {font-size: 10.5pt; line-height: 1.35;}
h1 {font-size: 20pt; color: #1f3a5f; margin-bottom: 4pt;}
h2 {font-size: 14pt; color: #1f3a5f; margin-top: 14pt; border-bottom: 1px solid #c8d3e0;}
h3 {font-size: 11.5pt; color: #2c4a70; margin-top: 10pt;}
p, li {margin-top: 2pt; margin-bottom: 3pt;}
code, pre {font-family: mono; font-size: 9pt;}
pre {background-color: #f2f4f7; padding: 0 5pt; border: 1px solid #d9dee5;}
pre code {display: block; padding-top: 5pt; padding-bottom: 5pt;}
table {border-collapse: collapse; margin-top: 4pt; margin-bottom: 6pt;}
th, td {border: 1px solid #b9c3cf; padding: 3pt; font-size: 9.5pt; vertical-align: top;}
th {background-color: #e6ecf3; padding: 0 3pt; line-height: 1.7;}
blockquote {margin-left: 10pt; padding-left: 6pt; border-left: 3px solid #9fb3c8; color: #333333;}
"""


def first_font(candidates) -> Path:
    for path in map(Path, candidates):
        if path.is_file():
            return path
    sys.exit("no suitable font found for the PDF (see FONT_CANDIDATES in scripts/vault-guide.py)")


CODE_WIDTH = 88  # characters of the 9 pt code font that fit in a code box on A4 (about 97), with room for lists


def wrap_code(text: str, width: int = CODE_WIDTH) -> str:
    """Break code lines longer than WIDTH, which the PDF would cut off at the page's edge: after a space,
    slash, backslash or comma when one is in the line's second half, else at WIDTH. The rest goes on
    the next line, indented two spaces more."""
    lines = []
    for line in text.split("\n"):
        indent = " " * min(len(line) - len(line.lstrip(" ")) + 2, width // 4)
        while len(line) > width:
            cut = max(line.rfind(mark, width // 2, width) for mark in " /\\,")
            cut = cut + 1 if cut > 0 else width
            lines.append(line[:cut].rstrip(" "))
            line = indent + line[cut:].lstrip(" ")
        lines.append(line)
    return "\n".join(lines)


def render(markdown: str, out: Path) -> int:
    parser = MarkdownIt("commonmark").enable("table")
    tokens = parser.parse(markdown)
    for token in tokens:
        if token.type in ("fence", "code_block"):
            token.content = wrap_code(token.content)
    html = parser.renderer.render(tokens, parser.options, {})
    archive = pymupdf.Archive()
    archive.add(first_font(FONT_CANDIDATES).read_bytes(), "body.ttf")
    archive.add(first_font(MONO_CANDIDATES).read_bytes(), "mono.ttf")
    story = pymupdf.Story(html=f"<body>{html}</body>", user_css=CSS, archive=archive)
    page_rect = pymupdf.paper_rect("a4")
    frame = page_rect + (50, 50, -50, -60)
    writer = pymupdf.DocumentWriter(str(out))
    pages, more = 0, 1
    while more:
        device = writer.begin_page(page_rect)
        more, _ = story.place(frame)
        story.draw(device)
        writer.end_page()
        pages += 1
    writer.close()
    doc = pymupdf.open(str(out))  # page numbers in the footer
    for page in doc:
        page.insert_text((page_rect.width / 2 - 20, page_rect.height - 30), f"{page.number + 1} / {doc.page_count}",
                         fontsize=8, color=(0.4, 0.4, 0.4))
    doc.saveIncr()
    doc.close()
    return pages


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("markdown", type=Path)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args(argv)
    pages = render(args.markdown.read_text(encoding="utf-8"), args.pdf)
    print(f"{pages} pages → {args.pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
