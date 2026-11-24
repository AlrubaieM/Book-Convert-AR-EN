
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
            if a in skip_heading_lines:
                continue
            level = int(token.tag[1:])
            start, ident, anchor = a, f"s{len(sections) + 1}", None
            above = a - 1
            while above >= 1 and not lines[above - 1].strip():
                above -= 1
            match = ANCHOR_LINE.match(lines[above - 1]) if above >= 1 else None
            if match:
                ident, anchor, start = match.group(1), "#" + match.group(1), above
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
    sections, blocks, objects = index_markdown(text)
    first = next((s["title"] for s in sections if s["level"] == 1), None)
    title = title_ar or first or ud.normalize("NFC", source.stem)
    title_source = "option" if title_ar else "first-heading" if first else "file-name"
    return text, {"title": title, "title_source": title_source, "sections": sections, "blocks": blocks,
                  "objects": objects, "pages": [], "heading_source": "markdown"}
