# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pypandoc-binary==1.17", "markdown-it-py==4.2.0", "mdit-py-plugins>=0.4", "jsonschema>=4.20",
#   "pymupdf==1.28.2", "pdfplumber==0.11.10", "fonttools==4.67.0", "python-bidi==0.6.11",
#   "pillow>=11", "pyyaml==6.0.3", "regex==2026.9.29",
# ]
# ///
"""Convert a Word document or package existing Markdown in a new output folder.

By default this runs the route C converter of scripts/book.py (structure.json v3);
--legacy keeps the old packager (schema v1).
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from markdown_it import MarkdownIt
import pypandoc


ROOT = Path(__file__).resolve().parents[1]
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def clean(nodes):
    """Drop presentation-only RTL span wrappers while preserving their children."""
    if isinstance(nodes, dict):
        return {key: clean(value) for key, value in nodes.items()}
    if isinstance(nodes, list):
        result = []
        for node in nodes:
            if isinstance(node, dict) and node.get("t") == "Span" and node["c"][0] == ["", [], [["dir", "rtl"]]]:
                result.extend(clean(node["c"][1]))
            else:
                result.append(clean(node))
        return result
    return nodes


def inline_text(nodes):
    return "".join(node["c"] if node["t"] == "Str" else " " if node["t"] in
                   {"Space", "SoftBreak", "LineBreak"} else "" for node in nodes)


def word_markdown(source, support, heading_pattern):
    original = json.loads(pypandoc.convert_file(str(source), "json", format="docx"))
    data = clean(original)
    if heading_pattern:
        for block in data["blocks"]:
            if block["t"] == "Para" and all(n["t"] in {"Str", "Space"} for n in block["c"]):
                if heading_pattern.fullmatch(inline_text(block["c"]).strip()):
                    block.update(t="Header", c=[2, ["", [], []], block["c"]])
    markdown = pypandoc.convert_text(json.dumps(data, ensure_ascii=False), "markdown",
                                     format="json", extra_args=["--wrap=none"])
    headers = {}
    with ZipFile(source) as archive:
        for name in archive.namelist():
            if re.fullmatch(r"word/(?:header|footer)\d+\.xml", name):
                root = ElementTree.fromstring(archive.read(name))
                paragraphs = ["".join(t.text or "" for t in p.iter(W+"t"))
                              for p in root.iter(W+"p")]
                if any(p.strip() for p in paragraphs):
                    headers[name] = paragraphs
        images = [name for name in archive.namelist() if name.startswith("word/media/") and not name.endswith("/")]
        if images:
            assets = support / "media"
            assets.mkdir()
            for name in images:
                (assets/Path(name).name).write_bytes(archive.read(name))
            markdown = re.sub(r"(?<=\()media/", "_support/media/", markdown)
    return markdown, headers


def package(source, title, heading_pattern=None):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]*", title) or title.endswith(" "):
        raise ValueError("Use an English title with letters, digits, spaces, hyphens or underscores")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", title, re.I):
        raise ValueError("The title is a reserved Windows filename")
    kind = source.suffix.lower()
    if kind not in {".docx", ".md"}:
        raise ValueError("Expected a .docx or .md input")
    out = ROOT / "work" / "legacy" / title  # output/ is the AI vault: only route C bundles, no _support folders
    if out.exists() or out.is_symlink():
        raise ValueError(f"Output already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".convert-text-", dir=out.parent) as temp:
        bundle = Path(temp) / "bundle"
        support = bundle / "_support"
        support.mkdir(parents=True)
        copy = support / ("source" + kind)
        shutil.copyfile(source, copy)
        raw = copy.read_bytes()
        if raw != source.read_bytes():
            raise ValueError("Source changed while being copied")
        if kind == ".docx":
            markdown, furniture = word_markdown(copy, support, heading_pattern)
            contents = markdown.encode("utf-8")
            (support / "review.json").write_text(json.dumps({
                "reader": f"Pandoc {pypandoc.get_pandoc_version()}",
                "running_headers_and_footers": furniture
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        else:
            contents = raw
        book = bundle / (title + ".md")
        book.write_bytes(contents)
        parsed = MarkdownIt("commonmark", {"html": True}).enable("table").parse(contents.decode("utf-8-sig"))
        sections = [{"title": parsed[i+1].content, "level": int(token.tag[1:]),
                     "markdown_line": token.map[0]+1}
                    for i,token in enumerate(parsed) if token.type == "heading_open"]
        index = {"schema_version": 1, "source": {"name": source.name, "sha256": sha256(raw).hexdigest()},
                 "markdown": {"file": book.name, "sha256": sha256(contents).hexdigest()},
                 "sections": sections}
        (bundle/"structure.json").write_text(json.dumps(index, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        bundle.rename(out)
    return out / book.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--title-en", required=True)
    parser.add_argument("--heading-pattern", type=re.compile, help="full-match expression for visually identified headings")
    parser.add_argument("-o", "--output", type=Path, help="output folder for the bundle (default: output/)")
    parser.add_argument("--force", action="store_true", help="replace an existing bundle of the same title")
    parser.add_argument("--legacy", action="store_true", help="use the old packager (schema v1)")
    args = parser.parse_args()
    if not args.legacy:
        # Route C: same structure.json v3 as PDF bundles, headings found without a pattern. See scripts/book.py.
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import book

        argv = ["convert", str(args.source), "--title-en", args.title_en]
        if args.heading_pattern:
            argv += ["--heading-pattern", args.heading_pattern.pattern]
        if args.output:
            argv += ["-o", str(args.output)]
        if args.force:
            argv.append("--force")
        raise SystemExit(book.main(argv))
    try:
        print(package(args.source.resolve(), args.title_en, args.heading_pattern))
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"Conversion failed: {error}\n")


if __name__ == "__main__":
    main()
