"""Shared code for the numbered step scripts in steps/ (not a step itself).

The steps only orchestrate: every conversion and check is done by scripts/book.py and
scripts/correct.py, each started with `uv run --script` so it gets its own pinned packages.
This module uses the standard library only.
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
INPUT = ROOT / "input"
OUTPUT = ROOT / "output"
CORRECTIONS = ROOT / "config" / "corrections"
TITLES = ROOT / "config" / "titles.yaml"
TITLES_AR = ROOT / "config" / "titles-ar.yaml"  # Arabic titles where the one read from the book is wrong
KINDS = (".pdf", ".docx", ".md", ".html")  # .html: an OCR scan in hOCR form (scripts/hocrbook.py)
TEXT_KINDS = (".txt",)  # plain text: renamed to .md before converting (text_as_markdown)
MARKERS = {"ocr": "⟦OCR⟧", "unreadable": "⟦?⟧", "transcribed": "⟦TRANSCRIBED⟧"}
STATE_FILE = "steps-state.json"  # in the bundle's support folder: the correction files it was built with
VAULT = ROOT / "vault"  # the files copied into the output folder next to the books (step 7)
OCR_MODELS = ("ara", "script/Arabic")

sys.path.insert(0, str(SCRIPTS))
import bundle  # noqa: E402  (standard library only: code_sha256, file_sha256)


def setup_console() -> None:
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")


def heading(text: str) -> None:
    print(f"\n=== {text} ===", flush=True)


def uv() -> str:
    path = shutil.which("uv")
    if not path:
        sys.exit("uv is not on PATH. Install it from https://docs.astral.sh/uv/ and open a new terminal.")
    return path


def run_script(name: str | Path, *args, capture: bool = False) -> subprocess.CompletedProcess:
    """Run scripts/<name> (or a script path) with `uv run --script`; output streams to the console unless captured."""
    command = [uv(), "run", "--script", str(SCRIPTS / name), *map(str, args)]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    if capture:
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, check=False)
        result.stdout = result.stdout.decode("utf-8", "replace")
        result.stderr = result.stderr.decode("utf-8", "replace")
        return result
    return subprocess.run(command, cwd=ROOT, env=env, check=False)


def last_error(result: subprocess.CompletedProcess) -> str:
    lines = [l.strip() for l in (result.stderr or "").splitlines() if l.strip()]
    lines = lines or [l.strip() for l in (result.stdout or "").splitlines() if l.strip()]
    return lines[-1] if lines else f"exit code {result.returncode}"


# ---- sources, titles, bundles -----------------------------------------------------------------

def text_as_markdown(path: Path) -> Path:
    """A plain-text book (.txt) is read as Markdown: rename «X.txt» to «X.md» (same bytes, so the
    same source hash) and return the new path. Any other path is returned unchanged; so is a .txt
    whose «X.md» already exists with other text (it is then skipped, with a message)."""
    if path.suffix.lower() not in TEXT_KINDS or not path.is_file():
        return path
    target = path.with_suffix(".md")
    if target.exists():
        if target.read_bytes() != path.read_bytes():
            print(f"  skipped {path.name}: {target.name} already exists with other text; rename one of them")
            return path
        path.unlink()  # the same book twice: keep the .md
        print(f"  removed {path.name}: the same text is already in {target.name}")
        return target
    path.rename(target)
    print(f"  renamed {path.name} → {target.name} (plain text is read as Markdown, word for word)")
    return target


def source_files(paths: list[Path], *, quiet: bool = False) -> list[Path]:
    """Books to convert: the given files, plus every PDF/DOCX/MD/hOCR HTML directly inside the given folders.
    Plain-text books (.txt) are renamed to .md first (see text_as_markdown)."""
    found = []
    for path in paths:
        if path.is_dir():
            files = [text_as_markdown(p) for p in sorted(path.iterdir()) if p.is_file()]
            found += sorted({p for p in files if p.suffix.lower() in KINDS})  # «X.txt» may have become an existing «X.md»
        elif path.is_file() and text_as_markdown(path).suffix.lower() in KINDS:
            found.append(path.with_suffix(".md") if path.suffix.lower() in TEXT_KINDS else path)
        elif not quiet and path.suffix.lower() not in TEXT_KINDS:  # a skipped .txt was already reported
            print(f"  skipped (not a PDF, DOCX, MD, HTML (hOCR) or TXT file or folder): {path}")
    return found


def title_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).replace("‎", "").strip()


def load_titles(path: Path | None = None) -> dict[str, str]:
    """config/titles.yaml or titles-ar.yaml («"file name": "title"» per line) without a YAML package."""
    path = path or TITLES
    titles = {}
    if not path.is_file():
        return titles
    pattern = re.compile(r"""^\s*(["']?)(.+?)\1\s*:\s*(["']?)(.+?)\3\s*(?:#.*)?$""")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.lstrip().startswith("#"):
            continue
        match = pattern.match(line)
        if match:
            key = title_key(match.group(2))
            titles[key] = match.group(4).strip()
            if key.lower().endswith(TEXT_KINDS):  # «X.txt» also names the «X.md» it is renamed to
                titles.setdefault(key[:-4] + ".md", titles[key])
    return titles


def default_title(source: Path, titles: dict[str, str]) -> str | None:
    """The English title book.py would use without --title-en (titles.yaml, else an ASCII file name)."""
    title = titles.get(title_key(source.name)) or source.stem.strip()
    return title if title.isascii() and re.search("[A-Za-z]", title) else None


def load_structure(folder: Path) -> dict:
    return json.loads((folder / "structure.json").read_text(encoding="utf-8"))


def scan_bundles(output: Path) -> tuple[list[Path], list[tuple[Path, str]]]:
    """(current-schema bundles, [(folder, why it is skipped)]) under an output folder."""
    good, skipped = [], []
    for path in sorted(output.glob("*/structure.json")):
        try:
            data = load_structure(path.parent)
            if data.get("schema_version") != 3:
                skipped.append((path.parent, f"old schema {data.get('schema_version')}: convert again or delete it"))
                continue
            data["document"]["source"]["sha256"], data["markdown"]["file"]  # noqa: B018 (required keys)
            good.append(path.parent)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            skipped.append((path.parent, f"unreadable structure.json ({type(exc).__name__}): convert again or delete it"))
    return good, skipped


def bundles(output: Path) -> list[Path]:
    return scan_bundles(output)[0]


def report_skipped(output: Path) -> list[tuple[Path, str]]:
    skipped = scan_bundles(output)[1]
    for folder, why in skipped:
        print(f"  SKIP {folder.name}: {why}")
    return skipped


def bundles_by_source(output: Path) -> dict[str, list[Path]]:
    result: dict[str, list[Path]] = {}
    for folder in bundles(output):
        result.setdefault(load_structure(folder)["document"]["source"]["sha256"], []).append(folder)
    return result


def bound_sha(path: Path) -> str | None:
    """The source_sha256 a correction file is bound to (quoted or plain, any case), or None."""
    text = path.read_text(encoding="utf-8-sig")
    match = re.search(r"""^source_sha256:\s*["']?([0-9A-Fa-f]{64})["']?\s*(?:#.*)?$""", text, re.M)
    return match.group(1).lower() if match else None


def correction_files(digest: str) -> list[Path]:
    """The correction files bound to a source SHA-256 (config/corrections/*.yaml)."""
    return [p for p in sorted(CORRECTIONS.glob("*.yaml")) if CORRECTIONS.is_dir() and bound_sha(p) == digest]


def corrections_fingerprint(digest: str) -> dict[str, str]:
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in correction_files(digest)}


def remember_corrections(folder: Path, digest: str, title_ar: str | None = None) -> None:
    state = bundle.support_dir(folder) / STATE_FILE
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"corrections": corrections_fingerprint(digest), "title_ar": title_ar},
                                ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def book_state(source: Path, output: Path, known: dict[str, list[Path]], wanted: str | None,
               title_ar: str | None = None) -> tuple[str, Path | None]:
    """('new' | 'outdated' | 'retitled' | 'current', the book's bundle folder or None).

    outdated: the converter code or glyph profiles changed since the bundle was written, the
    book's correction files differ from the ones it was built with (added, edited or deleted), or
    its Arabic title in config/titles-ar.yaml changed.
    retitled: --title-en names a folder the book has no bundle in yet.
    """
    digest = bundle.file_sha256(source)
    folders = known.get(digest, [])
    if not folders:
        return "new", None
    if wanted and wanted not in [f.name for f in folders]:
        return "retitled", None
    named = [f for f in folders if f.name == wanted]
    folder = named[0] if named else max(folders, key=lambda f: (f / "structure.json").stat().st_mtime)
    if len(folders) > 1:
        print(f"  note: {len(folders)} bundles of {source.name} ({', '.join(f.name for f in folders)}); "
              f"using {folder.name}. Delete the ones you do not need.")
    if load_structure(folder).get("converter", {}).get("code_sha256") != bundle.code_sha256():
        return "outdated", folder
    state = bundle.support_dir(folder) / STATE_FILE
    if state.is_file():
        try:
            built = json.loads(state.read_text(encoding="utf-8"))
        except ValueError:
            built = {}
        if built.get("corrections") != corrections_fingerprint(digest) or built.get("title_ar") != title_ar:
            return "outdated", folder
    else:  # converted outside the steps: fall back to file times
        written = (folder / "structure.json").stat().st_mtime
        if title_ar or any(p.stat().st_mtime > written for p in correction_files(digest)):
            return "outdated", folder
    return "current", folder


def find_source(digest: str, inputs: list[Path]) -> Path | None:
    for path in source_files(inputs, quiet=True):
        if bundle.file_sha256(path) == digest:
            return path
    return None


def count_markers(folder: Path, data: dict) -> dict[str, int]:
    """Markers in the book's text (the YAML front matter and the legend note are not counted)."""
    path = folder / data["markdown"]["file"]
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        text = text[end + 5:] if end > 0 else text
    body = "\n".join(line for line in text.split("\n") if not line.startswith(">"))
    return {name: body.count(mark) for name, mark in MARKERS.items()}


def book_summary(folder: Path) -> dict:
    data = load_structure(folder)
    summary = data.get("quality", {}).get("summary", {})
    doc = data["document"]
    to_check = [{"pdf_page": p["pdf_page"], "status": p["status"]} for p in data.get("pages", [])
                if p.get("status") in ("review", "ocr", "transcribed")]
    return {"folder": folder.name, "title": doc.get("title"), "kind": doc["source"]["kind"],
            "source_file": doc["source"]["file_name"], "sha256": doc["source"]["sha256"],
            "markdown": data["markdown"]["file"], "pages": summary.get("pages"), "status": summary.get("status"),
            "ocr_word_agreement": summary.get("ocr_word_agreement"), "sections": summary.get("sections"),
            "footnotes": summary.get("footnotes"), "markers": count_markers(folder, data), "to_check": to_check,
            "corrections": [p.name for p in correction_files(doc["source"]["sha256"])]}


def status_text(status: dict | None) -> str:
    return ", ".join(f"{name} {count}" for name, count in (status or {}).items())


def project_label(path: Path) -> str:
    """A path for messages: relative to the project when it is inside it."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def support_label(folder: Path, name: str = "") -> str:
    """A book's support folder, or a file in it, for messages."""
    path = bundle.support_dir(folder)
    return project_label(path / name if name else path)


def report_path(output: Path) -> Path:
    """RUN-REPORT.md lives with the support files, not in the output folder."""
    return bundle.support_root(output) / "RUN-REPORT.md"


def output_flag(output: Path) -> str:
    return "" if output.resolve() == OUTPUT.resolve() else f' -o "{output}"'


# ---- the steps, shared by the step scripts and 0-run-all.py --------------------------------------

def check_tools() -> bool:
    """Step 1. Ready = Tesseract with both Arabic models, and Pandoc (Poppler is optional)."""
    heading("1 check tools")
    result = run_script("book.py", "doctor", capture=True)
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        print(result.stdout + result.stderr)
        print("  MISSING: the converter's Python packages could not be installed (see the error above)")
        return False
    packages = report.get("packages", {})
    print(f"  python       {report.get('python')}")
    print("  packages     " + ", ".join(f"{k} {v or 'MISSING'}" for k, v in packages.items()))
    print("               (Arabic text: python-bidi for right-to-left order, regex for Arabic letter classes, "
          "fonttools for the fonts' glyph tables, pymupdf for the PDF text and images)")
    tools = report.get("tools", {})
    for name, value in tools.items():
        if not isinstance(value, dict) or not value:
            optional = name.startswith("pdf") or name in ("abbyy_finereader", "foxit")
            print(f"  {name:12} not found" + (" (optional)" if optional else ""))
            continue
        models = ", ".join(value.get("models", {}))  # e.g. default:ara, best:ara
        print(f"  {name:12} {value.get('version') or value.get('path')}" + (f" (models: {models})" if models else ""))
    for problem in report.get("problems", []):
        print(f"  note: {problem}")
    tesseract = tools.get("tesseract") or {}
    have = {m.split(":", 1)[-1] for m in tesseract.get("models", {})}
    missing = [] if tesseract else ["Tesseract"]
    missing += [f"Tesseract model {m}" for m in OCR_MODELS if tesseract and m not in have]
    missing += [] if tools.get("pandoc") else ["Pandoc"]
    print("  tools ready" if not missing else f"  MISSING: {', '.join(missing)} (see HOW-TO-USE.md, section 1)")
    return not missing


def convert_books(inputs: list[Path], output: Path, *, everything: bool = False, title_en: str | None = None,
                  ocr: str = "auto") -> list[dict]:
    """Step 2: convert new and changed books (all with everything=True), then rebuild catalog.json."""
    heading("2 convert books")
    for line in migrate_support(output):  # before anything writes to the support folders
        print(f"  moved {line}")
    sources = source_files(inputs)
    if title_en and len(sources) != 1:
        sys.exit("--title-en needs exactly one input file")
    report_skipped(output)
    known, titles, titles_ar = bundles_by_source(output), load_titles(), load_titles(TITLES_AR)
    results = []
    for source in sources:
        title_ar = titles_ar.get(title_key(source.name))
        state, folder = book_state(source, output, known, title_en, title_ar)
        # the title the book keeps: given now, else the one its bundle already has, else titles.yaml
        title = title_en or (folder.name if folder else None) or default_title(source, titles)
        if state == "current" and not everything:
            print(f"  up to date   {source.name} → {folder.name}")
            results.append({"source": source.name, "action": "up to date", "folder": folder.name, "ok": True})
            continue
        if title is None:
            error = "no English title: add it to config/titles.yaml, or give --title-en with this one file"
            print(f"  FAILED       {source.name}: {error}")
            results.append({"source": source.name, "action": "FAILED", "folder": None, "ok": False, "error": error})
            continue
        target = output / title
        current_bundles = {f for folders in known.values() for f in folders}
        if target in current_bundles and target not in known.get(bundle.file_sha256(source), []):
            error = f"the folder «{title}» holds another book; choose another title"
            print(f"  FAILED       {source.name}: {error}")
            results.append({"source": source.name, "action": "FAILED", "folder": None, "ok": False, "error": error})
            continue
        print(f"  converting   {source.name} ({'again' if state == 'current' else state}) …", flush=True)
        args = ["convert", source, "-o", output, "--ocr", ocr, "--title-en", title]
        if title_ar:
            args += ["--title-ar", title_ar]
        if (target / "structure.json").is_file():
            args.append("--force")  # the folder is this book's own bundle, or an old or unreadable one
        result = run_script("book.py", *args, capture=True)
        for line in (result.stdout + result.stderr).splitlines():
            if line.startswith("OK "):  # «OK <path>.md | pages=…»: show the folder and the counts
                path, _, stats = line[3:].partition(" | ")
                print(f"    → {Path(path).parent.name} | {stats}")
            elif line.startswith(("  correction not applied", "  heading override not applied",
                                  "  paragraph override not applied", "WARNING")):
                print("    " + line.strip())
        ok = result.returncode == 0
        results.append({"source": source.name, "action": "converted" if ok else "FAILED", "folder": title if ok else None,
                        "ok": ok, "error": None if ok else last_error(result)})
        if ok:
            remember_corrections(target, bundle.file_sha256(source), title_ar)
            if state == "retitled":
                print(f"    note: the earlier bundle(s) of this book are kept: "
                      f"{', '.join(f.name for f in known[bundle.file_sha256(source)])}")
        else:
            print(f"    FAILED: {results[-1]['error']}")
    folders = {INPUT, *(p if p.is_dir() else p.parent for p in inputs)}
    catalog = run_script("book.py", "catalog", output, *[x for d in sorted(map(str, folders)) for x in ("--input", d)],
                         capture=True)
    if catalog.returncode:
        print(f"  catalog.json not rebuilt: {last_error(catalog)}")
    return results


def page_order_errors(folder: Path) -> list[str]:
    """Text filed under the wrong pages: most page anchors come back to back with no text between them
    while one page holds most of the book (the reading order put a late page's lines first). Page
    citations of such a book are wrong although the schema, hashes and line ranges are valid."""
    try:
        structure = json.loads((folder / "structure.json").read_text(encoding="utf-8"))
        spans = [p["markdown_lines"] for p in structure["pages"] if p.get("markdown_lines")]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    if len(spans) < 10:
        return []
    total = max(1, spans[-1][1] - spans[0][0])
    widest = max(spans, key=lambda s: s[1] - s[0])
    empty = sum(1 for a, b in spans if b - a < 2)
    if empty > len(spans) * 0.5 and (widest[1] - widest[0]) > total * 0.4:
        page = structure["pages"][spans.index(widest)]["pdf_page"]
        return [f"page order: {empty} of {len(spans)} pages hold no text and PDF page {page} holds "
                f"{(widest[1] - widest[0]) * 100 // total}% of the lines (page citations would be wrong)"]
    return []


LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|AppData[\\/]|[\\/]Temp[\\/]claude", re.IGNORECASE)


def local_path_errors(folder: Path) -> list[str]:
    """A local folder path (C:/Users/..., AppData, a temp folder) inside a bundle file: it would reach the
    vault and the AI that reads it. It usually comes from a correction's basis; describe the page instead."""
    errors = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in {".md", ".json"}:
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if LOCAL_PATH.search(line):
                    errors.append(f"local path in {path.name} line {n}: «{LOCAL_PATH.search(line).group(0)}…»")
                    break
    return errors


def block_page_errors(folder: Path) -> list[str]:
    """Text filed under the wrong page anchor: a block (not a footnote: footnotes may sit after the next
    page's anchor) whose PDF page is not the page whose anchor it follows in the Markdown, or a page typed
    from its image that holds no text. Page citations of that text would be wrong."""
    import bisect
    try:
        structure = json.loads((folder / "structure.json").read_text(encoding="utf-8"))
        md = (folder / f"{folder.name}.md").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return []
    starts = sorted((p["markdown_lines"][0], p["pdf_page"]) for p in structure.get("pages", []) if p.get("markdown_lines"))
    keys = [a for a, _ in starts]
    wrong = []
    for b in structure.get("blocks", []):
        if b.get("kind") == "footnote" or not b.get("markdown_lines") or not b.get("pdf_pages"):
            continue
        i = bisect.bisect_right(keys, b["markdown_lines"][0]) - 1
        if i < 0 or not (b["pdf_pages"][0] <= starts[i][1] <= b["pdf_pages"][1]):
            wrong.append(b["pdf_pages"][0])
    errors = []
    if wrong:
        errors.append(f"page anchors: {len(wrong)} blocks sit under another page's anchor "
                      f"(PDF pages {', '.join(map(str, sorted(set(wrong))[:10]))}); their citations would be wrong")
    empty = []
    contents = set(structure.get("quality", {}).get("summary", {}).get("typography", {}).get("contents_pages") or [])
    for p in structure.get("pages", []):
        a, b = p.get("markdown_lines") or (0, 0)
        if p["pdf_page"] in contents:  # the printed table of contents: the vault's own index replaces it
            continue
        if p.get("status") == "transcribed" and not any(l.strip() and not l.startswith("<a id=") for l in md[max(a - 1, 0):b]):
            empty.append(p["pdf_page"])
    if empty:
        errors.append(f"typed pages without text: PDF pages {', '.join(map(str, empty))}")
    return errors


def validate_books(output: Path, only: list[str] | None = None) -> list[dict]:
    """Step 3: validate every bundle (one at a time, so one broken bundle cannot hide the others);
    with `only`, just the bundles with these folder names."""
    heading("3 validate books")
    skipped = [] if only else report_skipped(output)
    folders = [f for f in bundles(output) if not only or f.name in only]
    if not folders and not skipped:
        print(f"  no bundles in {output}")
    results = []
    for folder in folders:
        check = run_script("book.py", "validate", folder, capture=True)
        errors = [l.strip() for l in check.stdout.splitlines() if l.startswith("    ")]
        ok = check.returncode == 0 and check.stdout.startswith("OK")
        if not ok and not errors:
            errors = [last_error(check)]
        try:
            info = {**book_summary(folder), "ok": ok, "errors": errors}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            info = {"folder": folder.name, "ok": False, "errors": errors + [f"cannot read: {exc!r}"], "kind": None,
                    "source_file": "?", "markdown": "?", "pages": None, "status": None, "ocr_word_agreement": None,
                    "sections": None, "footnotes": None, "markers": dict.fromkeys(MARKERS, 0), "to_check": [],
                    "corrections": []}
        info["errors"] += page_order_errors(folder)
        info["errors"] += local_path_errors(folder)
        info["errors"] += block_page_errors(folder)
        info["ok"] = info["ok"] and not info["errors"]
        results.append(info)
        marks = info["markers"]
        print(f"  {'OK ' if info['ok'] else 'BAD'} {folder.name}")
        if info["pages"]:
            print(f"      pages {info['pages']} ({status_text(info['status'])}), OCR letter agreement {info['ocr_word_agreement']}")
        print(f"      sections {info['sections']}, footnotes {info['footnotes']}, "
              f"⟦OCR⟧ {marks['ocr']}, ⟦?⟧ {marks['unreadable']}, ⟦TRANSCRIBED⟧ {marks['transcribed']}")
        if info["to_check"]:
            print("      pages to look at: " + ", ".join(f"{p['pdf_page']} ({p['status']})" for p in info["to_check"]))
        for error in info["errors"]:
            print("      " + error)
    for folder, why in skipped:
        results.append({"folder": folder.name, "ok": False, "errors": [why], "skipped": True})
    return results


def draft_fixes(folders: list[Path], *, create: bool = False) -> list[dict]:
    """Step 4: correct.py suggest / headings / paragraphs drafts for every PDF bundle."""
    heading("4 draft fixes (PDF books)")
    for folder in {f.parent for f in folders}:
        for line in migrate_support(folder):
            print(f"  moved {line}")
    results = []
    for folder in folders:
        try:
            info = book_summary(folder)
        except (OSError, ValueError, KeyError, TypeError):
            print(f"  SKIP {folder.name}: not a current bundle (convert it again)")
            continue
        if info["kind"] != "pdf":
            continue
        entry = {"folder": folder.name, "drafts": {}, "correction_file": None, "errors": []}
        if info["corrections"]:
            entry["correction_file"] = f"config/corrections/{info['corrections'][0]}"
        elif create:
            made = run_script("correct.py", "init", folder, capture=True)
            if made.returncode == 0 and made.stdout.strip():
                entry["correction_file"] = Path(made.stdout.strip()).resolve().relative_to(ROOT).as_posix()
            else:
                entry["errors"].append(f"init: {last_error(made)}")
        for command, key in (("suggest", "corrections"), ("headings", "headings"), ("paragraphs", "paragraphs")):
            out = run_script("correct.py", command, folder, capture=True)
            match = re.match(r"^(\d+) candidate", out.stdout.strip())
            if out.returncode or not match:
                entry["errors"].append(f"{command}: {last_error(out)}")
            entry["drafts"][key] = {"count": int(match.group(1)) if match else None,
                                    "file": support_label(folder, f"{key}-draft.yaml")}
        results.append(entry)
        counts = ", ".join(f"{k} {v['count'] if v['count'] is not None else 'FAILED'}" for k, v in entry["drafts"].items())
        print(f"  {folder.name}: drafts {counts}")
        print(f"      correction file: {entry['correction_file'] or 'none yet (run step 4 with --create)'}")
        for error in entry["errors"]:
            print(f"      FAILED {error}")
    if not results:
        print("  no PDF bundles")
    return results


LIST_KEYS = ("corrections", "glyphs", "supplied", "headings", "paragraphs", "checked_pages")


def empty_list_keys(path: Path) -> list[str]:
    """Top-level list keys left with no value («corrections:» and nothing under it): YAML reads them as
    null and the converter stops on the book. Write «corrections: []» or delete the key."""
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.lstrip().startswith("#")]
    empty = []
    for i, line in enumerate(lines):
        key = line.split(":", 1)[0]
        if key in LIST_KEYS and line.rstrip() == key + ":":
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if not nxt.startswith(("-", " ")):
                empty.append(f"«{key}:» has no entries (write «{key}: []» or delete it)")
    return empty


def check_corrections(inputs: list[Path], *, quiet_skips: bool = False) -> list[dict]:
    """Step 5: correct.py check for every correction file whose PDF is in the input folders
    (quiet_skips: do not list the files whose book is not among the inputs)."""
    heading("5 check correction files")
    results = []
    for path in sorted(CORRECTIONS.glob("*.yaml")) if CORRECTIONS.is_dir() else []:
        digest = bound_sha(path)
        if digest is None:
            print(f"  BAD {path.name}: no source_sha256 line (64 hex characters)")
            results.append({"file": path.name, "ok": False, "problems": ["no source_sha256"]})
            continue
        source = find_source(digest, inputs)
        if source is None:
            if quiet_skips:
                continue
            print(f"  SKIP {path.name}: its PDF is not in {', '.join(str(i) for i in inputs)}")
            results.append({"file": path.name, "ok": None, "problems": ["its PDF is not in the input folders"]})
            continue
        out = run_script("correct.py", "check", path, "--pdf", source, capture=True)
        problems = [l[8:] for l in out.stdout.splitlines() if l.startswith("PROBLEM ")]
        if out.returncode and not problems:
            problems = [last_error(out)]
        problems += empty_list_keys(path)
        ok = out.returncode == 0 and not problems
        print(f"  {'OK ' if ok else 'BAD'} {path.name} ({source.name})")
        for problem in problems:
            print("      " + problem)
        results.append({"file": path.name, "ok": ok, "problems": problems})
    if not results:
        print("  no correction file for this book" if quiet_skips else "  no correction files in config/corrections/")
    return results


def migrate_support(output: Path) -> list[str]:
    """Move what older runs left in the output folder (each book's _support/, RUN-REPORT.md) to the
    support folder. Files already there with the same name are replaced by the moved ones."""
    moved = []
    for folder in sorted(p for p in output.iterdir() if p.is_dir() and (p / "_support").is_dir()):
        source, target = folder / "_support", bundle.support_dir(folder)
        target.mkdir(parents=True, exist_ok=True)
        for item in sorted(source.iterdir()):
            destination = target / item.name
            if destination.is_dir():
                shutil.rmtree(destination)
            elif destination.exists():
                destination.unlink()
            item.rename(destination)
        source.rmdir()
        moved.append(f"{folder.name}/_support → {support_label(folder)}")
    report = output / "RUN-REPORT.md"
    if report.is_file():
        target = report_path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        report.replace(target)
        moved.append(f"RUN-REPORT.md → {project_label(target)}")
    return moved


def build_vault(output: Path) -> dict:
    """Step 7: make the output folder a clean vault: only the books (Markdown + structure.json),
    catalog.json, chunks.jsonl, vault.db, vault.py, vault_mcp.py, the browsing files (llms.txt, INDEX.md,
    each book's README.md and parts/), AI-INSTRUCTIONS.md, CASE-ANALYSIS.md and VAULT-GUIDE.pdf."""
    heading("7 build the vault")
    result = {"moved": migrate_support(output), "errors": [], "chunks": None, "problems": []}
    for line in result["moved"]:
        print(f"  moved {line}")
    catalog = run_script("book.py", "catalog", output, "--input", INPUT, capture=True)  # the books there now
    if catalog.returncode:
        result["errors"].append(f"catalog.json: {last_error(catalog)}")
    for name in ("vault.py", "vault_mcp.py", "START-HERE.md", "AGENTS.md", "CLAUDE.md", "AI-INSTRUCTIONS.md", "CASE-ANALYSIS.md"):
        shutil.copyfile(VAULT / name, output / name)
    guide = run_script("vault-guide.py", VAULT / "VAULT-GUIDE.md", output / "VAULT-GUIDE.pdf", capture=True)
    if guide.returncode:
        result["errors"].append(f"VAULT-GUIDE.pdf: {last_error(guide)}")
    chunks = run_script(output / "vault.py", "--vault", output, "chunks", "--json", capture=True)
    try:
        result["chunks"] = json.loads(chunks.stdout)["chunks"]
    except (ValueError, KeyError):
        result["errors"].append(f"chunks.jsonl: {last_error(chunks)}")
    db = run_script(output / "vault.py", "--vault", output, "db", "--json", capture=True)
    try:
        result["db"] = json.loads(db.stdout)
        print(f"  vault.db: {result['db']['passages']} passages, {result['db']['articles']} article references "
              f"(written {len(result['db']['written'])}, unchanged {result['db']['kept']})")
    except (ValueError, KeyError):
        result["errors"].append(f"vault.db: {last_error(db)}")
    layout = run_script(output / "vault.py", "--vault", output, "layout", "--json", capture=True)
    try:
        result["layout"] = json.loads(layout.stdout)
        print(f"  llms.txt, INDEX.md, README.md and parts/: {result['layout']['parts']} parts "
              f"({result['layout']['files_written']} files written)")
    except (ValueError, KeyError):
        result["errors"].append(f"layout: {last_error(layout)}")
    check = run_script(output / "vault.py", "--vault", output, "check", "--json", capture=True)
    try:
        result["problems"] = json.loads(check.stdout)["problems"]
    except (ValueError, KeyError):
        result["errors"].append(f"vault check: {last_error(check)}")
    result["ok"] = not result["errors"] and not result["problems"]
    print(f"  {len(bundles(output))} books, {result['chunks']} chunks, vault.db, vault.py, vault_mcp.py, "
          "AI-INSTRUCTIONS.md, CASE-ANALYSIS.md, VAULT-GUIDE.pdf")
    for line in result["errors"] + result["problems"]:
        print(f"  PROBLEM {line}")
    if result["ok"]:
        print(f"  OK: {project_label(output)} holds only vault files; support files are in "
              f"{project_label(bundle.support_root(output))}")
    return result


def write_report(output: Path, converted: list[dict], validated: list[dict], drafts: list[dict], tools_ok: bool,
                 *, by: str = "steps/0-run-all.py", vault: dict | None = None) -> Path:
    """RUN-REPORT.md (work/support/): what the run did, the state of every book, and what to do next."""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    flag = output_flag(output)
    lines = [f"# Run report ({stamp}, written by `{by}`)", "",
             f"Tools: {'ready' if tools_ok else 'MISSING (run steps/1-check-tools.py)'}", ""]
    if converted:
        lines += ["## Conversion", "", "| Source | Result | Bundle |", "|---|---|---|"]
        lines += [f"| {r['source']} | {r['action']}{': ' + r['error'] if r.get('error') else ''} | {r.get('folder') or ''} |"
                  for r in converted]
        lines.append("")
    lines += ["## Books", ""]
    by_folder = {d["folder"]: d for d in drafts}
    for info in validated:
        if info.get("skipped"):
            lines += [f"### {info['folder']}", "", f"- Skipped: {info['errors'][0]}", ""]
            continue
        marks = info["markers"]
        lines += [f"### {info['folder']}", "",
                  f"- Valid: {'yes' if info['ok'] else 'NO: ' + '; '.join(info['errors'])}",
                  f"- Source: {info['source_file']} ({info['kind']})",
                  f"- Read: `{info['folder']}/{info['markdown']}` and `{info['folder']}/structure.json`"]
        if info["pages"]:
            lines.append(f"- Pages: {info['pages']} ({status_text(info['status'])}), OCR letter agreement "
                         f"{info['ocr_word_agreement']}")
        lines.append(f"- Sections {info['sections']}, footnotes {info['footnotes']}; markers in the text: "
                     f"⟦OCR⟧ {marks['ocr']}, ⟦?⟧ {marks['unreadable']}, ⟦TRANSCRIBED⟧ {marks['transcribed']}")
        if info["to_check"]:
            lines.append("- Pages to look at: " + ", ".join(f"{p['pdf_page']} ({p['status']})" for p in info["to_check"]))
        draft = by_folder.get(info["folder"])
        if draft:
            lines.append("- Drafts: " + ", ".join(f"{k} {v['count'] if v['count'] is not None else 'FAILED'} "
                                                  f"(`{v['file']}`)" for k, v in draft["drafts"].items()))
            lines.append(f"- Correction file: {draft['correction_file'] or 'none yet'}")
            lines += [f"- Draft FAILED: {e}" for e in draft.get("errors", [])]
        lines.append("")
    pending = any(v["count"] for d in drafts for v in d["drafts"].values()) or any(
        i.get("to_check") or i.get("markers", {}).get("ocr") or i.get("markers", {}).get("unreadable") for i in validated)
    failed = (not tools_ok or any(not r["ok"] for r in converted) or any(not i["ok"] for i in validated)
              or any(d.get("errors") for d in drafts) or (vault is not None and not vault["ok"]))
    if vault is not None:
        lines += ["## Vault", "", f"- Folder: `{project_label(output)}` (give this folder to the AI)",
                  f"- Books: {len(validated)}; passages (chunks): {vault['chunks']}",
                  f"- Support files: `{project_label(bundle.support_root(output))}`"]
        lines += [f"- Moved out of the vault: {m}" for m in vault["moved"]]
        lines += [f"- PROBLEM: {p}" for p in vault["errors"] + vault["problems"]]
        lines += ["- Clean: only vault files are in the folder" if vault["ok"] else "", ""]
    lines += ["## Next", ""]
    if failed:
        lines.append(f"- Fix the failures above first (see the console output), then run "
                     f"`uv run steps/0-run-all.py{flag}` again.")
    if pending:
        lines += ["- Open each page listed above in the PDF, and each draft file in the book's support folder "
                  f"(`{project_label(bundle.support_root(output))}/<title>/`).",
                  "- Copy the entries that match the printed page into the book's correction file "
                  f"(`uv run steps/4-draft-fixes.py --create{flag}` makes one), deleting `review: true`.",
                  f"- Then run `uv run steps/6-apply-corrections.py{flag}`.",
                  "- Pages marked transcribed or review stay listed after they are checked; that is expected."]
    if not failed and not pending:
        lines.append("- Nothing left to review. The bundles are ready to read and cite.")
    path = report_path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def common_arguments(parser, *, inputs: bool = True) -> None:
    if inputs:
        parser.add_argument("inputs", nargs="*", type=Path, help="book files or folders (default: input/)")
    parser.add_argument("-o", "--output", type=Path, default=OUTPUT, help="bundle folder (default: output/)")


def resolve(args) -> tuple[list[Path], Path]:
    given = getattr(args, "inputs", None) or []
    for path in given:
        # An empty argument (a shell variable that matched nothing) is Path("."): never take it, or any
        # folder holding the project, as "every book here".
        if not str(path).strip() or str(path) == "." or path.resolve() in (ROOT, *ROOT.parents):
            raise SystemExit(f"refusing input {str(path)!r}: give a book file or the input folder, not the project")
    inputs = [p.resolve() for p in given or [INPUT]]
    return inputs, args.output.resolve()
