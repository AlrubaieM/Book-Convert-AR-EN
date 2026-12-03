# /// script
# requires-python = ">=3.12"
# dependencies = ["markdown-it-py==4.2.0", "pyyaml==6.0.3"]
# ///
"""Apply source-checked page transcriptions to a copy of a conversion bundle."""

import argparse
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from bookindex import build_index
from pipeline import ROOT, load_yaml, sha256, write_json


def apply_review(draft, review, output):
    index = json.loads((draft / "structure.json").read_text(encoding="utf-8"))
    name = index["markdown"]["file"]
    if Path(name).name != name or "/" in name or "\\" in name or not name.endswith(".md"):
        raise ValueError("Invalid Markdown filename in the draft index")
    if output is None:
        output = ROOT / "work" / "legacy" / f"{Path(name).stem}-reviewed"
    if Path(output).absolute().resolve().is_relative_to((ROOT / "output").resolve()):
        raise ValueError("reviewed legacy bundles keep a _support folder; output/ is the AI vault (route C bundles "
                         "only). Choose a folder outside output/ (default: work/legacy/<title>-reviewed)")
    original = draft / name
    pdf = draft / "_support/source.pdf"
    review_hash = sha256(review)
    config = load_yaml(review.read_text(encoding="utf-8"))
    markdown_hash, pdf_hash = sha256(original), sha256(pdf)
    if not isinstance(config, dict) or config.get("markdown_sha256") != markdown_hash or config.get("source_sha256") != pdf_hash:
        raise ValueError("Review hashes do not match the draft Markdown and its source PDF")
    if index["markdown"]["sha256"] != markdown_hash or index["source_pdf"]["sha256"] != pdf_hash:
        raise ValueError("Draft index hashes do not match its files")
    if output.exists() or output.is_symlink() or output.is_relative_to(draft):
        raise ValueError("Choose a new output directory outside the draft")

    lines = original.read_text(encoding="utf-8").split("\n")
    labels = [page["printed_label"] for page in index["pages"]]
    statuses = [page.get("text_status", "review-needed") for page in index["pages"]]
    outline = [(item["level"], item["title"], item["pdf_page"]) for item in index["pdf_outline"]]
    corrections = config.get("pages")
    if not isinstance(corrections, dict) or not corrections:
        raise ValueError("Review pages must be a nonempty mapping")
    records = []
    for page, body in corrections.items():
        if type(page) is not int or not 1 <= page <= len(labels) or not isinstance(body, str):
            raise ValueError(f"Invalid transcription for PDF page {page!r}")
        if re.search(r'<a\s+id=["\']pdf-page-', body, re.I):
            raise ValueError(f"Review cannot define PDF page anchors: {page}")
    for page, body in sorted(corrections.items(), reverse=True):
        start, end = index["pages"][page - 1]["markdown_lines"]
        expected = [f'<a id="pdf-page-{page}"></a>', "", f"## صفحة PDF {page}"]
        if lines[start - 1:start + 2] != expected:
            raise ValueError(f"Draft index range does not identify PDF page {page}")
        replacement = [*expected, ""]
        if body.strip():
            replacement.extend(['<div dir="rtl">', "", *body.strip().split("\n"), "", "</div>", ""])
        statuses[page - 1] = "visually-reviewed" if body.strip() else "visually-blank"
        lines[start - 1:end] = replacement
        records.append({"pdf_page": page, "text_status": statuses[page - 1]})

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".review-", dir=output.parent) as temp:
        staging = Path(temp) / "bundle"
        support = staging / "_support"
        shutil.copytree(draft / "_support", support)
        shutil.copyfile(original, support / "automatic-draft.md")
        if sha256(support / "automatic-draft.md") != markdown_hash or sha256(support / "source.pdf") != pdf_hash:
            raise ValueError("Draft files changed while the review was being applied")
        markdown = staging / name
        markdown.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
        updated = build_index(markdown, labels, outline, pdf_hash, statuses)
        write_json(staging / "structure.json", updated)
        write_json(support / "corrections.json", {
            "draft_markdown_sha256": markdown_hash, "source_sha256": pdf_hash,
            "review_sha256": review_hash, "final_markdown_sha256": updated["markdown"]["sha256"],
            "pages": list(reversed(records)), "notes": config.get("notes", []),
        })
        staging.rename(output)
    return output / name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", type=Path)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--output", "-o", type=Path, help="new bundle directory outside output/ (default: work/legacy/<English title>-reviewed)")
    args = parser.parse_args()
    try:
        output = args.output.resolve() if args.output is not None else None
        print(apply_review(args.draft.resolve(), args.review.resolve(), output))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Review failed: {error}\n")


if __name__ == "__main__":
    main()
