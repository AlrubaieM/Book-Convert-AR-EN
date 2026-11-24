"""Build the navigation sidecar from the exact bytes of a converted book."""

from bisect import bisect_right
from hashlib import sha256
import re
from urllib.parse import quote

from markdown_it import MarkdownIt


PAGE_ANCHOR = re.compile(r'<a id="pdf-page-(\d+)"></a>')
FOOTNOTE_ANCHOR = re.compile(r'<a id="(p\d+-note[\w-]+)"></a>')


def heading_text(token):
    return "".join(child.content for child in token.children or ()
                   if child.type in {"text", "code_inline", "image"}) or token.content


def build_index(markdown, page_labels, outline, source_sha256, page_statuses=None):
    raw = markdown.read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    line_count = len(lines) - (lines[-1] == "")
    tokens = MarkdownIt("commonmark", {"html": True}).enable("table").parse(text)
    starts = []
    for token in tokens:
        if token.type not in {"html_block", "paragraph_open"}:
            continue
        match = PAGE_ANCHOR.fullmatch(lines[token.map[0]])
        if match:
            starts.append((int(match[1]), token.map[0]))
    if [number for number, _ in starts] != list(range(1, len(page_labels) + 1)):
        raise ValueError("Markdown page anchors do not match the source page inventory")

    offsets = [line for _, line in starts]
    filename = quote(markdown.name, safe="")
    pages = [{
        "pdf_page": number,
        "printed_label": page_labels[number - 1],
        "target": f"{filename}#pdf-page-{number}",
        "markdown_lines": [start + 1, offsets[number] if number < len(offsets) else line_count],
    } for number, start in starts]
    if page_statuses is not None:
        for page, status in zip(pages, page_statuses, strict=True):
            page["text_status"] = status

    # Generated page headings and wrappers do not extend a section.
    body_lines = []
    in_body = False
    page_starts = set(offsets)
    for line, value in enumerate(lines):
        if line in page_starts:
            in_body = False
        elif value == '<div dir="rtl">':
            in_body = True
        elif in_body and value.strip() and value != "</div>":
            body_lines.append(line)

    sections, objects, stack = [], [], []
    heading_counts = {}

    def finish(section, before):
        body_end = bisect_right(body_lines, before - 1) - 1
        last = section["markdown_lines"][0] - 1
        if body_end >= 0:
            last = max(last, body_lines[body_end])
        section["markdown_lines"][1] = last + 1
        section["pdf_page_range"][1] = bisect_right(offsets, last)

    for position, token in enumerate(tokens):
        if not token.map:
            continue
        line, end = token.map
        page = bisect_right(offsets, line)
        if not page:
            continue
        target = pages[page - 1]["target"]
        if token.type == "heading_open":
            if line == offsets[page - 1] + 2:  # Generated PDF page heading.
                continue
            level = int(token.tag[1:])
            while stack and stack[-1]["level"] >= level:
                finish(stack.pop(), line)
            heading_counts[page] = heading_counts.get(page, 0) + 1
            section = {
                "id": f"p{page}-section-{heading_counts[page]}",
                "title": heading_text(tokens[position + 1]),
                "level": level,
                "parent_id": stack[-1]["id"] if stack else None,
                "target": target,
                "pdf_page_range": [page, page],
                "markdown_lines": [line + 1, end],
            }
            sections.append(section)
            stack.append(section)
            continue
        footnote = FOOTNOTE_ANCHOR.match(lines[line]) if token.type == "paragraph_open" else None
        if footnote:
            kind, target = "footnote", f"{filename}#{quote(footnote[1], safe='')}"
        elif token.type == "table_open" or (token.type == "html_block" and re.match(r"\s*<table\b", token.content, re.I)):
            kind = "table"
        else:
            continue
        objects.append({"kind": kind, "pdf_page": page, "target": target,
                        "section_id": stack[-1]["id"] if stack else None,
                        "markdown_lines": [line + 1, end]})
    for section in stack:
        finish(section, len(lines))

    return {
        "schema_version": 2,
        "markdown": {"file": markdown.name, "sha256": sha256(raw).hexdigest()},
        "source_pdf": {"sha256": source_sha256, "page_count": len(pages)},
        "pages": pages,
        "sections": sections,
        "objects": objects,
        "pdf_outline": [{"level": level, "title": title, "pdf_page": page,
                         "target": pages[page - 1]["target"]}
                        for level, title, page in outline if 1 <= page <= len(pages)],
    }
