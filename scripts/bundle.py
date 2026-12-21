"""Write, validate and catalogue book bundles (Markdown + structure.json v3)."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schema" / "structure-v3.schema.json"
CONVERTER = {"name": "book-convert", "version": "3.0.0", "route": "C-hybrid"}
CODE_FILES = ("abbyy.py", "book.py", "booktools.py", "bundle.py", "correct.py", "fix-pdf.py", "glyphvote.py", "hocrbook.py", "layout.py", "markdowntext.py", "mdtext.py",
              "ocr.py", "ocrreview.py", "ocrwords.py", "paintcoverage.py", "pdfbook.py", "primaryreader.py",
              "render.py", "scanlayer.py", "secondreader.py", "structure.py", "textbook.py", "textfix.py")


def code_sha256() -> str:
    digest = sha256()
    for name in CODE_FILES:
        path = ROOT / "scripts" / name
        if path.is_file():
            digest.update(name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    profile = ROOT / "config" / "glyph-profiles.yaml"
    if profile.is_file():
        digest.update(profile.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def converter_info(tools: dict | None = None) -> dict:
    return {**CONVERTER, "code_sha256": code_sha256(), "tools": tools or {}}


def support_root(out_dir: Path) -> Path:
    """Where support files live (page images, drafts, review data, step state, run report): outside
    the output folder, so the output folder holds only what an AI reads and cites.

    <project>/output → <project>/work/support; any other output folder X → its sibling X-support.
    """
    out_dir = Path(out_dir).resolve()
    if out_dir == (ROOT / "output").resolve():
        return ROOT / "work" / "support"
    return out_dir.parent / f"{out_dir.name}-support"


def support_dir(bundle_path: Path) -> Path:
    """A bundle's own support folder: <support root>/<bundle folder name>."""
    bundle_path = Path(bundle_path).resolve()
    return support_root(bundle_path.parent) / bundle_path.name


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_bundle(destination: Path, markdown_name: str, markdown: str, structure: dict, *,
                 review: dict | None = None, support: dict[str, Path | bytes] | None = None,
                 force: bool = False) -> Path:
    """Write the bundle atomically: stage in a sibling folder, then swap it in.

    The bundle folder gets only the Markdown and structure.json. The review data and support files go
    to support_dir(destination), outside the output folder, and replace that folder's old contents.
    """
    destination = destination.absolute()
    if destination.exists():
        if not force:
            raise FileExistsError(f"Output already exists: {destination} (use --force to replace this bundle)")
        if not (destination / "structure.json").is_file():
            raise FileExistsError(f"Refusing to replace a folder that is not a book bundle: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    raw = markdown.encode("utf-8")
    if b"\r" in raw:
        raise ValueError("Markdown must use LF line endings")
    structure["markdown"] = {"file": markdown_name, "sha256": sha256(raw).hexdigest(),
                             "bytes": len(raw), "lines": markdown.count("\n"), "line_endings": "LF",
                             "encoding": "UTF-8"}
    support_target = support_dir(destination)
    support_target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".bundle-", dir=destination.parent) as temp, \
            tempfile.TemporaryDirectory(prefix=".support-", dir=support_target.parent) as support_temp:
        staging = Path(temp) / "bundle"
        staging.mkdir(parents=True)
        (staging / markdown_name).write_bytes(raw)
        write_json(staging / "structure.json", structure)
        support_staging = Path(support_temp) / "support"
        support_staging.mkdir()
        if review is not None:
            write_json(support_staging / "review.json", review)
        for name, content in (support or {}).items():
            target = support_staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, Path):
                shutil.copyfile(content, target)
            else:
                target.write_bytes(content)
        errors = validate_bundle(staging)
        if errors:
            raise ValueError("Bundle failed validation:\n  " + "\n  ".join(errors[:20]))
        # Swap the support folder first: if one of its files is open (Windows refuses to move it),
        # nothing has changed yet and the book stays as it was, still marked as needing conversion.
        old_support = None
        try:
            if support_target.exists():  # the old support files belong to the bundle being replaced
                old_support = Path(support_temp) / "previous"
                support_target.rename(old_support)
            support_staging.rename(support_target)
        except OSError as exc:
            if old_support is not None and not support_target.exists():
                old_support.rename(support_target)
            raise OSError(f"cannot replace the support folder {support_target} (close any file open in it, "
                          f"then convert again): {exc}") from exc
        old = None
        if destination.exists():
            old = Path(temp) / "previous"
            destination.rename(old)
        try:
            staging.rename(destination)
        except OSError:
            if old is not None:  # put the previous bundle back before the temporary folders are removed
                old.rename(destination)
            shutil.rmtree(support_target, ignore_errors=True)
            if old_support is not None:
                old_support.rename(support_target)
            raise
    return destination


def validate_bundle(path: Path) -> list[str]:
    """Schema check plus the checks a schema cannot express (hashes, line ranges, ids)."""
    errors: list[str] = []
    structure_path = path / "structure.json"
    if not structure_path.is_file():
        return [f"{path}: structure.json is missing"]
    data = json.loads(structure_path.read_text(encoding="utf-8"))
    try:
        import jsonschema

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        for error in sorted(validator.iter_errors(data), key=lambda e: list(e.path))[:50]:
            errors.append(f"schema: {'/'.join(map(str, error.path))}: {error.message[:200]}")
    except ImportError:
        errors.append("jsonschema is not installed; schema not checked")
    markdown = path / data.get("markdown", {}).get("file", "")
    if not markdown.is_file():
        return errors + ["Markdown file named in structure.json is missing"]
    raw = markdown.read_bytes()
    if sha256(raw).hexdigest() != data["markdown"]["sha256"]:
        errors.append("markdown.sha256 does not match the file bytes")
    if b"\r" in raw:
        errors.append("Markdown contains CR characters (must be LF)")
    lines = raw.decode("utf-8").split("\n")
    total = len(lines) - (lines[-1] == "")
    ids = Counter()
    for group in ("pages", "sections", "blocks", "objects"):
        for item in data.get(group, []):
            span = item.get("markdown_lines")
            if span and not (1 <= span[0] <= span[1] <= total):
                errors.append(f"{group} {item.get('id', item.get('pdf_page'))}: markdown_lines {span} outside 1..{total}")
            if group in ("sections", "blocks") and item.get("id"):
                ids[item["id"]] += 1
    errors += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    eastern = re.findall("[٠-٩۰-۹]", raw.decode("utf-8"))
    if eastern:
        errors.append(f"Markdown has {len(eastern)} Arabic-Indic digits (bundles use Western digits only)")
    eastern = re.findall("[٠-٩۰-۹]", json.dumps(data, ensure_ascii=False))
    if eastern:
        errors.append(f"structure.json has {len(eastern)} Arabic-Indic digits (bundles use Western digits only)")
    for block in data.get("blocks", []):
        a, b = block["markdown_lines"]
        text = "\n".join(lines[a - 1:b])
        if sha256(text.encode("utf-8")).hexdigest() != block["sha256"]:
            errors.append(f"block {block['id']}: sha256 does not match its lines")
            break
    sections = {s["id"]: s for s in data.get("sections", [])}
    for s in data.get("sections", []):
        a, b = s["markdown_lines"]
        line_no = s.get("heading_line")
        if line_no:
            heading = lines[line_no - 1] if 1 <= line_no <= total else ""
            setext = line_no < total and re.fullmatch(r" {0,3}(=+|-+)\s*", lines[line_no])
            atx = re.match(r" {0,3}#{1,6}(\s+|$)", heading)
            text = re.sub(r"\s+#+\s*$", "", heading[atx.end():]) if atx else heading
            shown = re.sub(r"\\(?=[^\s])", "", text)
            if not (atx or setext) or _plain(shown) != _plain(s["title"]):
                errors.append(f"section {s['id']}: line {line_no} is not its heading «{s['title'][:40]}»")
        if s.get("anchor") and f'<a id="{s["anchor"].lstrip("#")}"></a>' not in "\n".join(lines[a - 1:(line_no or a)]):
            errors.append(f"section {s['id']}: anchor is not at the start of the section")
        parent = sections.get(s.get("parent_id"))
        if parent and not (parent["markdown_lines"][0] <= a and b <= parent["markdown_lines"][1]):
            errors.append(f"section {s['id']}: lines {s['markdown_lines']} outside parent {parent['id']}")
    for block in data.get("blocks", []):
        owner = sections.get(block.get("section_id"))
        if owner and not (owner["markdown_lines"][0] <= block["markdown_lines"][0]
                          and block["markdown_lines"][1] <= owner["markdown_lines"][1]):
            errors.append(f"block {block['id']}: outside its section {owner['id']}")
    anchors = set(re.findall(r'<a id="([^"]+)"', raw.decode("utf-8")))
    for section in data.get("sections", []):
        if section.get("anchor") and section["anchor"].lstrip("#") not in anchors:
            errors.append(f"section {section['id']}: anchor missing in Markdown")
    for page in data.get("pages", []):
        if page.get("anchor") and page["anchor"].lstrip("#") not in anchors:
            errors.append(f"page {page['pdf_page']}: anchor missing in Markdown")
    return errors


def _plain(text: str) -> str:
    text = re.sub(r"\[\^[^\]]+\]|⟦/?(?:OCR|TRANSCRIBED)⟧", "", text)
    return re.sub(r"\s+", " ", text).strip(" :–-")


def catalog(out_dir: Path, inputs: list[Path] | None = None) -> dict:
    """List every bundle under out_dir; flag bundles whose source no longer matches an input file."""
    hashes = {}
    for folder in inputs or []:
        for path in sorted(folder.iterdir()) if folder.is_dir() else []:
            if path.suffix.lower() in (".pdf", ".docx", ".md") and path.is_file():
                hashes[file_sha256(path)] = path.name
    books = []
    for structure_path in sorted(out_dir.glob("*/structure.json")):
        try:
            data = json.loads(structure_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("schema_version") != 3:
            books.append({"folder": structure_path.parent.name, "schema_version": data.get("schema_version"),
                          "status": "old-schema"})
            continue
        doc = data["document"]
        source_hash = doc["source"]["sha256"]
        books.append({
            "folder": structure_path.parent.name, "title": doc.get("title"), "title_en": doc.get("title_en"),
            "kind": doc["source"]["kind"], "source_file": doc["source"]["file_name"], "source_sha256": source_hash,
            "markdown": f"{structure_path.parent.name}/{data['markdown']['file']}",
            "structure": f"{structure_path.parent.name}/structure.json",
            "pages": doc["source"].get("page_count"), "sections": len(data.get("sections", [])),
            "footnotes": sum(o["kind"] == "footnote" for o in data.get("objects", [])),
            "quality": data.get("quality", {}).get("summary"),
            "converter": data.get("converter", {}).get("version"),
            "status": "current" if not inputs or source_hash in hashes else "stale-or-orphan",
            "input_match": hashes.get(source_hash),
        })
    result = {"schema": "book-bundle/catalog-v1", "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "books": books}
    write_json(out_dir / "catalog.json", result)
    return result
