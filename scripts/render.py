"""Render a PDF book model as one Markdown file plus its structure.json (schema v3)."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import html
import re

from mdtext import (DIGITS, GAP, OCR_CLOSE, OCR_OPEN, TR_CLOSE, TR_OPEN, block_start, escape, normalize, plain_title,
                    yaml_value)
from textfix import fix_brackets

SCHEMA_ID = "https://example.invalid/book-bundle/structure-v3.schema.json"
LEGEND = {
    OCR_OPEN + " … " + OCR_CLOSE: "text read by OCR from the page image (not from the PDF text layer); check against the page image before quoting",
    GAP: "ink that could not be read",
    TR_OPEN + " … " + TR_CLOSE: ("text that is only drawn on the page (calligraphy, artwork), transcribed from the "
                                 "page image and recorded in config/corrections; not from the PDF text layer"),
    '<a id="page-N">': "start of PDF page N; data-printed-page is the number printed on that page",
    "[^id]": "footnote reference; its text [^id]: … follows the paragraphs of the page where the note is printed",
    "1415/2/10, 74-77": ("number groups joined by / . : are written as printed, left to right, so they display as "
                         "on the page; ranges and lists joined by a hyphen are in reading order (74-77: from 74 to 77)"),
}
NOTE_AR = ("> ملاحظة المستودع: هذا الملف منقول بنصه من المصدر. ما بين ⟦OCR⟧ و⟦/OCR⟧ قُرئ آليًا من صورة الصفحة، "
           "وما بين ⟦TRANSCRIBED⟧ و⟦/TRANSCRIBED⟧ نص مرسوم في الصفحة (خط أو زخرفة) نُسخ من صورتها، "
           "و⟦?⟧ موضع لم تُقرأ حروفه، ووسوم ‎page‎ تحدد بداية كل صفحة من ملف PDF ورقمها المطبوع. "
           "هذه الملاحظة والفهرس الآتي من إعداد المستودع لا من نص المصدر.")


class Emitter:
    def __init__(self, labels: list):
        self.lines: list[str] = []
        self.labels = labels
        self.page = 0
        self.page_lines: dict[int, int] = {}

    @property
    def line_no(self) -> int:
        return len(self.lines) + 1

    def blank(self):
        if self.lines and self.lines[-1] != "":
            self.lines.append("")

    def anchor(self, page: int) -> str:
        label = self.labels[page - 1] if page - 1 < len(self.labels) else None
        printed = f' data-printed-page="{html.escape(label, quote=True)}"' if label else ""
        return f'<a id="page-{page}" data-pdf-page="{page}"{printed}></a>'

    def pages_to(self, page: int):
        """Standalone anchors for every page up to ``page`` not yet opened."""
        while self.page < page:
            self.page += 1
            self.blank()
            self.page_lines[self.page] = self.line_no
            self.lines.append(self.anchor(self.page))
            self.lines.append("")

    def block(self, text: str) -> tuple[int, int]:
        self.blank()
        first = self.line_no
        self.lines.extend(text.split("\n"))
        self.lines.append("")
        return first, self.line_no - 2


def _segments(block: dict, texts: dict, rows: dict) -> list[tuple[int, str, str]]:
    """(page, text, source) for each source line of a paragraph block."""
    refs = block.get("line_refs")
    if not refs:
        line = rows.get((block["page"], block["lines"][0])) if block.get("lines") else None
        return [(block["page"], block["text"], _source(line))]
    parts = [(ref["page"], texts.get((ref["page"], ref["line"]), ""), _source(rows.get((ref["page"], ref["line"]))))
             for ref in refs]
    if " ".join(t for _, t, _ in parts) != block["text"]:
        # Cannot split the joined text back into lines: keep it whole, with the weakest source of its lines.
        worst = _merge_sources(s for _, _, s in parts)
        return [(block["page"], block["text"], "ocr" if worst == "ocr" else worst)]
    return parts


def _note_segments(note: dict, rows: dict) -> list[tuple[int, str, str]]:
    """A footnote's text with the source of every line it was built from."""
    refs = note.get("line_refs") or [{"page": note["page"], "line": n} for n in note.get("lines", [])]
    sources = [_source(rows.get((r["page"], r["line"]))) for r in refs]
    return [(note["page"], note["text"], _merge_sources(sources))]


def _source(line: dict | None) -> str:
    if not line:
        return "native"
    if line.get("source") == "ocr":
        return "ocr"
    if line.get("source") == "supplied":
        return "transcribed"
    if line.get("partial_ocr") or line.get("partial_transcribed"):
        return "mixed"  # the line itself carries ⟦OCR⟧ markers around the replaced words
    if line.get("gap"):
        return "gap"
    return "repaired" if line.get("repaired") else "native"


SAFE_REF = re.compile(r"\[\^([^\]\s]+)\]")


def safe_label(label: str) -> str:
    """Footnote ids that survive Markdown escaping: «*» → «x2a», «5-*» → «5-x2a»."""
    return "".join(c if c.isascii() and (c.isalnum() or c == "-") else f"x{ord(c):x}" for c in str(label))


def safe_refs(text: str) -> str:
    return SAFE_REF.sub(lambda m: f"[^{safe_label(m.group(1))}]", text)


def _paragraph(out: Emitter, segments, *, prefix: str = "") -> tuple[str, list[int]]:
    """Text of one paragraph with inline page anchors and OCR markers; returns (text, pages)."""
    markers = {"ocr": (OCR_OPEN, OCR_CLOSE), "transcribed": (TR_OPEN, TR_CLOSE)}
    pieces, pages, open_kind = [], [], None
    for page, text, source in segments:
        text = escape(normalize(safe_refs(text)))
        if not text:
            continue
        while out.page < page:
            out.page += 1
            if pieces:  # the paragraph continues across the page break: anchor inside it
                out.page_lines[out.page] = -1  # resolved by _fix_inline_pages
                pieces.append(out.anchor(out.page))
            else:
                out.blank()
                out.page_lines[out.page] = out.line_no
                out.lines.append(out.anchor(out.page))
                out.lines.append("")
        pages.append(page)
        kind = source if source in markers else None
        if kind != open_kind:
            if open_kind:
                pieces.append(markers[open_kind][1])
            if kind:
                pieces.append(markers[kind][0])
            open_kind = kind
        pieces.append(text)
    if open_kind:
        pieces.append(markers[open_kind][1])
    if not pieces:
        return "", pages
    body = " ".join(pieces)
    for opening, closing in markers.values():
        body = body.replace(opening + " ", opening).replace(" " + closing, closing)
    return prefix + block_start(body), pages


def _table(block: dict) -> str:
    rows = block.get("rows") or []
    simple = not block.get("merged_cells") and all("\n" not in c and "|" not in c for row in rows for c in row)
    width = max((len(r) for r in rows), default=0)
    if simple and width and len(rows) >= 2:
        lines = ["| " + " | ".join(escape(normalize(safe_refs(c))) for c in row + [""] * (width - len(row))) + " |"
                 for row in rows]
        lines.insert(1, "|" + "---|" * width)
        return "\n".join(lines)
    out = ['<table dir="rtl">']
    for index, row in enumerate(block.get("cells") or [[{"text": c} for c in r] for r in rows]):
        out.append("<tr>")
        tag = "th" if index == 0 else "td"
        for cell in row:
            if cell is None:
                continue
            spans = "".join(f' {k}="{cell[k]}"' for k in ("rowspan", "colspan") if cell.get(k, 1) > 1)
            cell_text = "\n".join(fix_brackets(line) for line in cell.get("text", "").split("\n"))
            text = html.escape(normalize(safe_refs(cell_text))).replace("\n", "<br>")
            out.append(f"<{tag}{spans}>{text}</{tag}>")
        out.append("</tr>")
    out.append("</table>")
    return "\n".join(out)


def render_pdf(model: dict, *, title_en: str, source: dict, converter: dict, markdown_name: str):
    A = model["assembled"]
    labels = model["printed_labels"]
    rows = {(p["number"], i): line for p in model["pages"] for i, line in enumerate(p["lines"])}
    texts = {(c["page"], c["line"]): c["text"] for c in A["classification"]}
    title_rows = sorted(A.get("title_lines", []), key=lambda r: (r["page"], r["line"]))
    if model.get("title_given"):  # a title given with --title-ar (config/titles-ar.yaml) beats all others
        title, title_source = normalize(model["title_ar"]), "option"
    elif model.get("title_from_corrections"):  # a checked title beats lines detected on the page
        title, title_source = normalize(model["title_ar"]), "correction-file"
    elif title_rows:
        title, title_source = normalize(" ".join(r["text"] for r in title_rows)), "title-lines"
    else:
        title = model.get("title_ar") or title_en
        title_source = "detected" if model.get("title_ar") else "english-title"
    units = [u for u in A["units"]]
    sections_meta = [u for u in units if u["id"] != "text"]

    out = Emitter(labels)
    front = {
        "title": title, "title_en": title_en, "title_source": title_source,
        "source_file": source["file_name"], "source_sha256": source["sha256"], "pages": model["page_count"],
        "schema": "book-bundle/structure-v3", "index": "structure.json",
        "converter": f"{converter['name']} {converter['version']}",
        "normalizations": ["Unicode NFC", "bidi control characters removed", "Western digits",
                           "decorative tatweel removed", "paragraph lines joined",
                           "page furniture removed (running headers/footers, page numbers, watermarks)",
                           "footnotes as Markdown footnotes", "impossible diacritics removed",
                           "mis-mapped font glyphs repaired (listed in structure.json repairs)"],
        "markers": LEGEND,
    }
    out.lines.append("---")
    for k, v in front.items():
        out.lines.append(f"{k}: {yaml_value(v)}")
    out.lines.append("---")
    out.lines.append("")
    out.lines.append('<div dir="rtl">')
    out.lines.append("")
    out.lines.append(f"# {escape(plain_title(title))}")
    out.lines.append("")
    out.lines.append(NOTE_AR)
    out.lines.append("")
    if sections_meta:
        for u in sections_meta:
            indent = "  " * max(0, min(6, u["level"]) - 2)
            out.lines.append(f"{indent}- [{escape(plain_title(normalize(u['title'])))}](#{u['id']})")
        out.lines.append("")

    blocks_index, objects, sections = [], [], []
    counter = Counter()

    def record(kind, lines, pages, source_kinds, section_id, extra=None):
        counter["block"] += 1
        text = "\n".join(out.lines[lines[0] - 1:lines[1]])
        item = {"id": f"b{counter['block']}", "kind": kind, "section_id": section_id,
                "pdf_pages": [min(pages), max(pages)] if pages else None,
                "printed_pages": _printed(labels, pages),
                "markdown_lines": list(lines), "text_source": _merge_sources(source_kinds),
                "sha256": sha256(text.encode("utf-8")).hexdigest()}
        if extra:
            item.update(extra)
        blocks_index.append(item)
        return item

    # front content: title lines and cover lines, in page order
    front_rows = [dict(page=r["page"], lines=[r["line"]], text=r["text"], kind="paragraph") for r in title_rows]
    front_rows += [b for b in A.get("cover", [])]
    front_rows.sort(key=lambda b: (b["page"], b["lines"][0] if b.get("lines") else 0))
    for b in front_rows:
        text, pages = _paragraph(out, _segments(b, texts, rows))
        if text:
            lines = out.block(text)
            record("paragraph", lines, pages, [s for _, _, s in _segments(b, texts, rows)], None)

    for unit in units:
        heading_line = None
        if unit["id"] != "text":
            out.pages_to(unit["page"])
            out.blank()
            anchor_line = out.line_no
            out.lines.append(f'<a id="{unit["id"]}"></a>')
            out.lines.append("")
            level = min(6, max(2, unit["level"]))
            heading = escape(normalize(safe_refs(unit["title"])))
            if unit.get("heading_ocr"):
                heading = f"{OCR_OPEN}{heading}{OCR_CLOSE}"
            heading_line = out.line_no
            out.lines.append("#" * level + " " + heading)
            out.lines.append("")
            parent = next((s for s in reversed(sections) if s["level"] < level), None)
            sections.append({"id": unit["id"], "title": plain_title(normalize(unit["title"])), "level": level,
                             "kind": unit.get("kind"), "code": unit.get("code"), "number": unit.get("number"),
                             "parent_id": parent["id"] if parent else None, "anchor": f"#{unit['id']}",
                             "pdf_pages": [unit["page"], unit.get("end_page", unit["page"])],
                             "printed_pages": _printed(labels, [unit["page"], unit.get("end_page", unit["page"])]),
                             "markdown_lines": [anchor_line, heading_line], "heading_line": heading_line,
                             "heading_source":
                                 "ocr" if unit.get("heading_ocr") else
                                 "text-layer+ocr" if OCR_OPEN in unit["title"] else "text-layer"})
        section_id = None if unit["id"] == "text" else unit["id"]
        pending = sorted((b for b in unit["blocks"] if b.get("kind") == "footnote"),
                         key=lambda f: (f["page"], f.get("reference_order", 10 ** 9)))

        def flush_notes(before_page=None, hold=frozenset()):
            """Write the footnotes of pages already finished, so each note stays inside its own page's lines.

            Notes whose reference mark is in the block about to be written (``hold``) wait until after it,
            so a definition never comes before its reference.
            """
            for note in [n for n in pending if before_page is None or n["page"] < before_page]:
                if note["label_id"] in hold:
                    continue
                pending.remove(note)
                write_note(note)

        def write_note(f):
            segments = _note_segments(f, rows)
            body = escape(normalize(safe_refs(f["text"])))
            source = segments[0][2]
            if source == "ocr":
                body = f"{OCR_OPEN}{body}{OCR_CLOSE}"
            label = safe_label(f["label_id"])
            lines = out.block(f"[^{label}]: {body}")
            pages = [f["page"], f.get("end_page", f["page"])]
            item = record("footnote", lines, pages, [source], section_id, {"label": f.get("label")})
            objects.append({"kind": "footnote", "id": label, "label": f.get("label"),
                            "source_mark": (f.get("source_label") or "").translate(DIGITS) or None, "block_id": item["id"],
                            "pdf_page": f["page"], "referenced": bool(f.get("mark_location")),
                            "reference_page": f["mark_location"][0] if f.get("mark_location") else None,
                            "section_id": section_id, "markdown_lines": list(lines)})

        for b in unit["blocks"]:
            kind = b.get("kind")
            if kind == "footnote":
                continue
            # notes of every page this block reaches beyond: written before it, so they stay in their page's lines
            last_page = max([r["page"] for r in b.get("line_refs", [])] + [b.get("page") or 0])
            held = {n["label_id"] for n in pending if f"[^{n['label_id']}]" in (b.get("text") or "")}
            flush_notes(last_page, held)
            if kind == "table":
                out.pages_to(b["page"])
                lines = out.block(_table(b))
                cell_sources = [_source(rows.get((b["page"], n))) for n in b.get("lines", [])] or ["native"]
                item = record("table", lines, [b["page"]], cell_sources, section_id)
                objects.append({"kind": "table", "id": f"table-{len([o for o in objects if o['kind'] == 'table']) + 1}",
                                "block_id": item["id"], "pdf_page": b["page"], "section_id": section_id,
                                "markdown_lines": list(lines)})
                continue
            if kind == "vault-note":
                lines = out.block(b["text"])
                record("note", lines, [b["page"]], ["generated"], section_id)
                continue
            segments = _segments(b, texts, rows)
            if b.get("hemistichs"):
                segments = [(b["page"], " … ".join(b["hemistichs"]), segments[0][2])]
            text, pages = _paragraph(out, segments)
            if not text:
                continue
            lines = out.block(text)
            item = record("verse" if b.get("hemistichs") else "paragraph", lines, pages,
                          [s for _, _, s in segments], section_id)
            if item["text_source"] in ("ocr", "mixed"):
                objects.append({"kind": "ocr-text", "block_id": item["id"], "pdf_pages": item["pdf_pages"],
                                "section_id": section_id, "markdown_lines": list(lines)})
            if held:
                flush_notes(last_page + 1, frozenset())  # the held notes, right after their reference
        flush_notes()
    out.pages_to(model["page_count"])
    out.blank()
    out.lines.append("</div>")
    markdown = "\n".join(out.lines) + "\n"
    total = len(out.lines)

    # section end lines: up to the next heading at the same or a higher level
    for i, s in enumerate(sections):
        nxt = next((t for t in sections[i + 1:] if t["level"] <= s["level"]), None)
        s["markdown_lines"][1] = (nxt["markdown_lines"][0] - 1) if nxt else total - 1
    _fix_inline_pages(out, markdown)
    starts = sorted(out.page_lines.items())
    pages_index = []
    stats = model["ocr_stats"]
    removed = Counter((r["page"]) for r in A.get("removed", []) if r.get("text"))
    out_lines = markdown.split("\n")
    for n, (page, start) in enumerate(starts):
        if n + 1 < len(starts):
            nxt = starts[n + 1][1]
            standalone = out_lines[nxt - 1].startswith('<a id="page-') and out_lines[nxt - 1].endswith("></a>")
            end = nxt - 1 if standalone else nxt  # an inline anchor shares its line with the previous page
        else:
            end = total - 1
        p = model["pages"][page - 1]
        st = stats.get(page, {})
        agreement = round(st["matched"] / st["compared"], 3) if st.get("compared", 0) >= 5 else None
        source_kind = p.get("text_source") or "native"
        # unreadable ink that is really in this page's output; a hidden running header that was removed
        # as furniture is not page text, so its gaps must not make the page a «review» page
        p = {**p, "gaps": "\n".join(out_lines[start - 1:max(start, end)]).count("⟦?⟧")}
        status = ("review" if p.get("gaps") and p.get("checked") else
                  "verified" if p.get("checked") else  # compared with the page image by a person (correction file)
                  "review" if p.get("ocr_missing") or p.get("likely_missing_text") else
                  "blank" if source_kind == "empty" else "ocr" if source_kind == "ocr" else
                  "transcribed" if source_kind == "transcribed" else
                  "review" if (p.get("gaps") or (agreement is not None and agreement < 0.85)) else
                  "unchecked" if agreement is None else "verified")
        content = "\n".join(normalize(l["text"]) for l in p["lines"] if not l.get("hidden") and l["text"].strip())
        pages_index.append({
            "pdf_page": page, "printed_label": labels[page - 1], "printed_label_source": model["printed_label_sources"][page - 1],
            "anchor": f"#page-{page}", "markdown_lines": [start, max(start, end)],
            "text_source": source_kind, "reader": p.get("reader"), "ocr_checked": page in model["ocr_pages"],
            "ocr_agreement": agreement, "status": status,
            "ocr_lines": sum(1 for l in p["lines"] if l.get("source") == "ocr"),
            "ocr_words_inserted": p.get("ocr_words_inserted") or 0,
            "repaired_words": st.get("repaired_words", 0),
            "gaps": p.get("gaps") or 0, "furniture_lines_removed": removed.get(page, 0),
            "content_sha256": sha256(content.encode("utf-8")).hexdigest(),
        })
    return markdown, {"title": title, "title_source": title_source, "sections": sections, "blocks": blocks_index,
                      "objects": objects, "pages": pages_index}


def _fix_inline_pages(out: Emitter, markdown: str) -> None:
    """Inline anchors were placed inside paragraphs; find their actual line numbers."""
    pattern = re.compile(r'<a id="page-(\d+)" data-pdf-page')
    for number, line in enumerate(markdown.split("\n"), 1):
        for match in pattern.finditer(line):
            page = int(match.group(1))
            if out.page_lines.get(page, -1) == -1:
                out.page_lines[page] = number


def _printed(labels: list, pages) -> list | None:
    if not pages:
        return None
    first, last = labels[min(pages) - 1], labels[max(pages) - 1]
    return [first, last] if first or last else None


def _merge_sources(kinds) -> str:
    kinds = set(kinds) or {"native"}
    if kinds == {"generated"}:
        return "generated"
    if kinds == {"ocr"}:
        return "ocr"
    if kinds == {"transcribed"}:
        return "transcribed"
    if kinds & {"ocr", "mixed", "transcribed"}:
        return "mixed"
    if "gap" in kinds:
        return "gap"
    return "repaired" if "repaired" in kinds else "native"
