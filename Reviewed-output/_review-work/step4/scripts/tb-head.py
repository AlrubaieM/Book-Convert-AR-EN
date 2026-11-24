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
