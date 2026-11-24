"""DOCX and Markdown sources: Markdown text plus the same v3 index as PDF bundles."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata as ud
from xml.etree import ElementTree
from zipfile import ZipFile

from markdown_it import MarkdownIt

from mdtext import CONTROLS, DIGITS, TATWEEL, plain_title, yaml_value

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DC = "{http://purl.org/dc/elements/1.1/}"
NOTE_AR = ("> ملاحظة المستودع: هذا الملف منقول بنصه من ملف Word، وقد أُضيفت إليه هذه الملاحظة والفهرس "
           "ومعرّفات العناوين، وليست من نص المصدر.")


def _clean(nodes):
    """Drop presentation-only RTL span wrappers while keeping their children."""
    if isinstance(nodes, dict):
        return {k: _clean(v) for k, v in nodes.items()}
    if isinstance(nodes, list):
        out = []
        for node in nodes:
            if isinstance(node, dict) and node.get("t") == "Span" and node["c"][0] == ["", [], [["dir", "rtl"]]]:
                out.extend(_clean(node["c"][1]))
            else:
                out.append(_clean(node))
        return out
    return nodes


def _inline_text(nodes) -> str:
    parts = []
    for node in nodes:
        t = node.get("t")
        if t == "Str":
            parts.append(node["c"])
        elif t in ("Space", "SoftBreak", "LineBreak"):
            parts.append(" ")
        elif t in ("Strong", "Emph", "Underline", "SmallCaps"):
            parts.append(_inline_text(node["c"]))
        elif t == "Span":
            parts.append(_inline_text(node["c"][1]))
    return "".join(parts)


def _bold_only(nodes) -> bool:
    content = [n for n in nodes if n.get("t") not in ("Space", "SoftBreak", "LineBreak")]
    return bool(content) and all(n.get("t") == "Strong" for n in content)


def docx_markdown(source: Path, heading_pattern: str | None = None) -> tuple[str, dict]:
    import pypandoc

    ast = _clean(json.loads(pypandoc.convert_file(str(source), "json", format="docx")))
    blocks = ast["blocks"]
    headers = [b for b in blocks if b["t"] == "Header"]
    method = "word-heading-styles" if headers else None
    if heading_pattern:
        pattern = re.compile(heading_pattern)
        for block in blocks:
            if block["t"] == "Para" and pattern.fullmatch(_inline_text(block["c"]).strip()):
                block.update(t="Header", c=[2, ["", [], []], block["c"]])
        method = "pattern"
    elif not headers:
        promoted = 0
        for block in blocks:
            text = _inline_text(block["c"]).strip() if block["t"] == "Para" else ""
            if text and len(text) <= 120 and _bold_only(block["c"]) and not re.search(r"[.!؟?]$", text):
                block.update(t="Header", c=[2, ["", [], []], [n for n in block["c"]]])
                promoted += 1
        method = "bold-paragraph" if promoted else "none"
        if not promoted:
            # Short label paragraphs that end with ":" and share their first word (القاعدة الأولى: …)
            labels = [b for b in blocks if b["t"] == "Para" and re.fullmatch(r"\S+(\s+\S+){0,5}\s*:",
                                                                         _inline_text(b["c"]).strip())]
            first = lambda b: _inline_text(b["c"]).split()[0]  # noqa: E731
            common = {w for w in map(first, labels) if sum(first(b) == w for b in labels) >= 3}
            for block in labels:
                if first(block) in common:
                    block.update(t="Header", c=[2, ["", [], []], block["c"]])
                    promoted += 1
            if promoted:
                method = "repeated-label"
    body = pypandoc.convert_text(json.dumps(ast, ensure_ascii=False), "gfm", format="json",
                                 extra_args=["--wrap=none", "--markdown-headings=atx"])
    body = body.replace("\r\n", "\n")
    lines = []
    for line in body.split("\n"):
        line = TATWEEL.sub("", ud.normalize("NFC", CONTROLS.sub("", line)).translate(DIGITS))
        lines.append(line.rstrip())
    title = None
    with ZipFile(source) as archive:
        if "docProps/core.xml" in archive.namelist():
            node = ElementTree.fromstring(archive.read("docProps/core.xml")).find(DC + "title")
            if node is not None and node.text and re.search("[؀-ۿ]", node.text):
                title = ud.normalize("NFC", node.text.strip())
    return "\n".join(lines).strip("\n") + "\n", {"heading_source": method, "title": title}

ANCHOR_LINE = re.compile(r'^<a id="([^"]+)"></a>$')
WRAPPER = re.compile(r'^</?div( dir="rtl")?>$')


def index_markdown(text: str, *, generated: tuple[int, int] | None = None,
                   skip_heading_lines: set[int] = frozenset()) -> tuple[list[dict], list[dict], list[dict]]:
    """Sections, blocks and objects of a Markdown text, with exact 1-based line ranges.

    YAML front matter is skipped. A heading directly preceded by `<a id="X"></a>` takes the id X
    and its range starts at that anchor; other headings get sequential ids s1, s2, … (always
    unique). Lines inside ``generated`` (converter-written note and contents) form blocks with
    text_source "generated"; anchor-only and <div> wrapper lines form no block.
    """
    from mdit_py_plugins.footnote import footnote_plugin
    from mdit_py_plugins.front_matter import front_matter_plugin

    md = MarkdownIt("commonmark", {"html": True}).enable("table").use(front_matter_plugin).use(footnote_plugin)
    tokens = md.parse(text)
    lines = text.split("\n")
    sections, blocks, objects, stack = [], [], [], []
    for i, token in enumerate(tokens):
        if token.level != 0 or not token.map or token.nesting == -1 or token.type == "front_matter":
            continue
        a, b = token.map[0] + 1, token.map[1]
        if token.type == "heading_open":
            if a in skip_heading_lines:  # the converter's own title line
                body = "\n".join(lines[a - 1:b])
                blocks.append({"id": f"b{len(blocks) + 1}", "kind": "heading", "section_id": None, "pdf_pages": None,
                               "printed_pages": None, "markdown_lines": [a, b], "text_source": "generated",
                               "sha256": sha256(body.encode("utf-8")).hexdigest()})
                continue
            level = int(token.tag[1:])
            start, anchor = a, None
            above = a - 1
            while above >= 1 and not lines[above - 1].strip():
                above -= 1
            match = ANCHOR_LINE.match(lines[above - 1]) if above >= 1 else None
            taken = ({s["id"] for s in sections} | set(re.findall(r'(?m)^<a id="([^"]+)"></a>$', text))
                     if not match else set())
            ident = match.group(1) if match else next(f"s{n}" for n in range(len(sections) + 1, 10 ** 6)
                                                      if f"s{n}" not in taken)
            if match:
                anchor, start = "#" + ident, above
            while stack and stack[-1]["level"] >= level:
                stack.pop()
            section = {"id": ident, "title": plain_title(tokens[i + 1].content), "level": level, "kind": "heading",
                       "parent_id": stack[-1]["id"] if stack else None, "anchor": anchor,
                       "markdown_lines": [start, b], "heading_line": a, "heading_source": "markdown"}
            sections.append(section)
            stack.append(section)
            continue
        kind = {"paragraph_open": "paragraph", "bullet_list_open": "list", "ordered_list_open": "list",
                "table_open": "table", "blockquote_open": "quote", "html_block": "html", "fence": "code",
                "code_block": "code", "footnote_block_open": "footnotes", "hr": "rule"}.get(token.type)
        if not kind:
            continue
        body_lines = lines[a - 1:b]
        if all(ANCHOR_LINE.match(l) or WRAPPER.match(l) or not l.strip() for l in body_lines):
            continue
        body = "\n".join(body_lines)
        made = bool(generated and generated[0] <= a <= generated[1])
        blocks.append({"id": f"b{len(blocks) + 1}", "kind": kind, "section_id": stack[-1]["id"] if stack else None,
                       "pdf_pages": None, "printed_pages": None, "markdown_lines": [a, b],
                       "text_source": "generated" if made else "native",
                       "sha256": sha256(body.encode("utf-8")).hexdigest()})
        if kind == "table":
            objects.append({"kind": "table", "id": f"table-{sum(o['kind'] == 'table' for o in objects) + 1}",
                            "block_id": blocks[-1]["id"], "section_id": blocks[-1]["section_id"], "markdown_lines": [a, b]})
    total = len(lines) - (lines[-1] == "")
    for n, s in enumerate(sections):
        nxt = next((t for t in sections[n + 1:] if t["level"] <= s["level"]), None)
        s["markdown_lines"][1] = nxt["markdown_lines"][0] - 1 if nxt else total
    for match in re.finditer(r"(?m)^\[\^([^\]]+)\]:", text):
        line = text[:match.start()].count("\n") + 1
        objects.append({"kind": "footnote", "id": match.group(1), "label": match.group(1),
                        "section_id": next((s["id"] for s in reversed(sections) if s["markdown_lines"][0] <= line), None),
                        "markdown_lines": [line, line]})
    return sections, blocks, objects


def with_anchors(body: str, sections: list[dict]) -> str:
    """Insert <a id> anchors before each heading (DOCX output only; MD input stays byte for byte)."""
    lines = body.split("\n")
    for s in sorted(sections, key=lambda s: -s["heading_line"]):
        at = s["heading_line"] - 1
        lines[at:at] = [f'<a id="{s["id"]}"></a>', ""]
    return "\n".join(lines)


def render_docx(source: Path, *, title_ar: str | None, title_en: str, source_info: dict, converter: dict,
                heading_pattern: str | None = None) -> tuple[str, dict]:
    body, info = docx_markdown(source, heading_pattern)
    sections, _, _ = index_markdown(body)
    body = with_anchors(body, sections)
    first_h1 = next((s for s in sections if s["level"] == 1), None)
    title = title_ar or info["title"] or (first_h1["title"] if first_h1 else None) or ud.normalize("NFC", source.stem)
    title_source = "option" if title_ar else "document-properties" if info["title"] else \
        "first-heading" if first_h1 and title == first_h1["title"] else "file-name"
    head = ["---", f"title: {yaml_value(title)}", f"title_en: {yaml_value(title_en)}",
            f"title_source: {yaml_value(title_source)}", f"source_file: {yaml_value(source_info['file_name'])}",
            f"source_sha256: {yaml_value(source_info['sha256'])}", 'schema: "book-bundle/structure-v3"',
            'index: "structure.json"', f"converter: {yaml_value(converter['name'] + ' ' + converter['version'])}",
            f"heading_source: {yaml_value(info['heading_source'])}",
            'normalizations: ["Unicode NFC", "bidi control characters removed", "Western digits", '
            '"decorative tatweel removed", "Word formatting converted to Markdown by Pandoc"]',
            "---", "", '<div dir="rtl">', ""]
    title_line = len(head) + 1
    head += [f"# {plain_title(title)}", "", NOTE_AR, ""]
    toc = [("  " * max(0, s["level"] - 2)) + f"- [{s['title']}](#{s['id']})" for s in sections]
    head += toc + ([""] if toc else [])
    generated = (title_line, len(head))
    text = "\n".join(head + body.rstrip("\n").split("\n") + ["", "</div>", ""])
    final_sections, blocks, objects = index_markdown(text, generated=generated, skip_heading_lines={title_line})
    if [s["id"] for s in final_sections] != [s["id"] for s in sections]:
        raise ValueError("DOCX headings changed between indexing passes")
    for s in final_sections:
        s["heading_source"] = info["heading_source"]
    return text, {"title": title, "title_source": title_source, "sections": final_sections, "blocks": blocks,
                  "objects": objects, "pages": [], "heading_source": info["heading_source"]}


def render_md(source: Path, *, title_ar: str | None, title_en: str) -> tuple[str, dict]:
    raw = source.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if not text.endswith("\n"):
        text += "\n"
    # Western digits only, as in every bundle (the only change to the Markdown source besides LF).
    folded = sum(1 for c in text if "٠" <= c <= "٩" or "۰" <= c <= "۹")
    text = text.translate(DIGITS)
    sections, blocks, objects = index_markdown(text)
    first = next((s["title"] for s in sections if s["level"] == 1), None)
    title = title_ar or first or ud.normalize("NFC", source.stem)
    title_source = "option" if title_ar else "first-heading" if first else "file-name"
    return text, {"title": title, "title_source": title_source, "sections": sections, "blocks": blocks,
                  "objects": objects, "pages": [], "heading_source": "markdown", "digits_folded": folded}
