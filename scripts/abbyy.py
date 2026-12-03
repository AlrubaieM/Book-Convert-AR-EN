"""ABBYY FineReader as the OCR engine for pages that have no usable text layer.

FineReader's own command line (``FineReaderOCR.exe <pdf> /lang … /out <file>.txt``) recognises the
pages and saves plain text in reading order: Arabic letters joined correctly, brackets and digits
the right way round, one paragraph per line and a form feed after every page. That text is far
better than Tesseract's on scanned Arabic pages, so the converter uses it for those pages (still
marked as OCR text) and keeps Tesseract for checking pages that do have a text layer.

FineReader is given page IMAGES (rendered at 300 dpi), never the PDF pages themselves, so it cannot
reuse a broken or old text layer: what it returns is its own reading. Saving from the command line
needs a FineReader licence that allows it (FineReader PDF 16 here). Each page is read in a run of its
own and cached, so a re-run reads only pages it has not read before; a failed page is never cached, and its
pages are left to Tesseract.
"""

from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import pymupdf

CACHE_VERSION = 2
LANGUAGES = ("Arabic", "English")
DPI = 300
SECONDS_PER_PAGE = 12  # generous: FineReader needs about 3-5 s a page on a 4-core PC
# Pages per FineReader run. FineReader's text export does not reliably end each page with a form feed
# (qadeda.pdf: none in 60 pages), so every page of a run is preceded by a separator page carrying a
# numbered marker («QXSEP 0001»); the text is split at the markers. A run whose markers do not all
# come back is read again one page per run. Fewer runs: fewer FineReader starts, and faster.
BATCH = 20
MARKER = "QXSEP"
MARKER_LINE = re.compile(MARKER + r"[\s\-_.:]*(\d{4})", re.IGNORECASE)
TASKKILL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"


def _cache_file(cache_dir: Path, source_sha: str, number: int, executable: str) -> Path:
    """One cache file per page (whatever the batch it was read in)."""
    key = sha256(json.dumps([CACHE_VERSION, source_sha, [number], list(LANGUAGES), DPI, Path(executable).name.lower()],
                            sort_keys=True).encode()).hexdigest()
    return cache_dir / f"{key}.json"


def _hidden() -> dict:
    """Start FineReader without showing its window (its progress dialog stays hidden); Windows only."""
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 0  # SW_HIDE
    return {"startupinfo": info, "creationflags": subprocess.CREATE_NO_WINDOW}


def _run(executable: str, pdf: Path, out: Path, pages: int) -> str | None:
    """One FineReader run, hidden; returns an error message or None. On a timeout only this run's
    process tree is killed (never other FineReader windows)."""
    command = [executable, str(pdf), "/lang", *LANGUAGES, "/out", str(out), "/report", str(out.with_suffix(".xml"))]
    limit = 60 + SECONDS_PER_PAGE * pages
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_hidden())
    except OSError as exc:
        return f"FineReader could not start: {exc}"
    try:
        code = process.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        subprocess.run([str(TASKKILL), "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass
        return f"FineReader did not finish within {limit} s"
    if not out.is_file():
        return f"FineReader wrote no text (exit {code}; its licence must allow saving from the command line)"
    return None


def _decode(raw: bytes) -> str | None:
    """The text FineReader wrote, as UTF-8 or UTF-16 (by its byte-order mark); None if it is not clean."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace").lstrip("﻿")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    return None if "\ufffd" in text else text.replace("\r\n", "\n").replace("\r", "\n")


def _paragraphs(text: str) -> list[str]:
    return [line.strip() for line in text.replace("\f", "\n").split("\n") if line.strip()]


def _split_pages(text: str, count: int) -> list[list[str]] | None:
    """The paragraphs of each page. One page: the whole text. Several pages: the text after each
    separator marker 0001…count, which must all come back once and in order, else None (text is never
    shifted to another page)."""
    if count == 1:
        return [_paragraphs(text)]
    found = list(MARKER_LINE.finditer(text))
    if [int(m.group(1)) for m in found] != list(range(1, count + 1)):
        return None
    ends = [m.start() for m in found[1:]] + [len(text)]
    pages = []
    for m, end in zip(found, ends):
        body = text[m.end():end]
        body = body.split("\n", 1)[1] if "\n" in body else ""  # the rest of the marker's own line is not text
        pages.append(_paragraphs(body))
    return pages


def _separator(images, number: int, width: float, height: float) -> None:
    """A page holding only «QXSEP 000n» in large Latin type, as an image like the book pages."""
    sheet = pymupdf.open()
    page = sheet.new_page(width=width, height=height)
    page.insert_text((width * 0.15, height * 0.5), f"{MARKER} {number:04d}", fontsize=min(48, width / 9),
                     fontname="helv")
    pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY, alpha=False)
    target = images.new_page(width=width, height=height)
    target.insert_image(target.rect, stream=pix.tobytes("png"))
    sheet.close()


def _image_pdf(doc, batch: list[int], path: Path) -> None:
    """The batch's pages as images only, each at its own page size; with several pages, each is
    preceded by a numbered separator page."""
    images = pymupdf.open()
    for n, number in enumerate(batch, 1):
        page = doc[number - 1]
        if len(batch) > 1:
            _separator(images, n, page.rect.width, page.rect.height)
        pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
        target = images.new_page(width=page.rect.width, height=page.rect.height)
        target.insert_image(target.rect, stream=pix.tobytes("png"))
    images.save(path, deflate=True)
    images.close()


def _read_batch(doc, batch: list[int], executable: str, folder: Path, tag: str) -> tuple[dict, str | None]:
    """({page: paragraphs}, error) for one FineReader run over the batch."""
    pdf, out = folder / f"{tag}.pdf", folder / f"{tag}.txt"
    _image_pdf(doc, batch, pdf)
    error = _run(executable, pdf, out, 2 * len(batch) if len(batch) > 1 else 1)
    text = None if error else _decode(out.read_bytes())
    pages = None if text is None else _split_pages(text, len(batch))
    if error or pages is None:
        return {}, error or f"pages {batch[0]}-{batch[-1]}: FineReader's text did not split into {len(batch)} pages"
    return dict(zip(batch, pages)), None


def read_pages(source: Path, source_sha: str, numbers: list[int], executable: str, cache_dir: Path,
               log=print) -> dict:
    """{page number: [paragraph, …]} for the 1-based pages FineReader read, plus {"error": …} naming any
    batch that failed (its pages are then left to Tesseract). Never raises."""
    numbers = sorted(set(numbers))
    result: dict = {}
    errors: list[str] = []
    if not numbers:
        return result
    try:
        with tempfile.TemporaryDirectory(prefix="abbyy-", ignore_cleanup_errors=True) as temp, \
                pymupdf.open(source) as doc:
            folder = Path(temp)
            if not str(folder).isascii():  # FineReader's command line does not take every Unicode path
                folder = Path(tempfile.mkdtemp(prefix="abbyy-", dir=Path(os.environ.get("SystemDrive", "C:") + "\\")))
            todo = []
            for number in numbers:  # pages read before come from the cache
                cached = _cache_file(cache_dir, source_sha, number, executable)
                try:
                    if cached.is_file():
                        stored = json.loads(cached.read_text(encoding="utf-8"))["pages"]
                        result.update({int(k): v for k, v in stored.items()})
                        continue
                except (ValueError, KeyError, OSError):
                    pass  # a broken cache entry is read again
                todo.append(number)
            if todo:
                log(f"  ABBYY FineReader: {len(todo)} page(s) to read ({len(numbers) - len(todo)} from the cache)…")
            done = 0
            for start in range(0, len(todo), BATCH):
                batch = todo[start:start + BATCH]
                found, error = _read_batch(doc, batch, executable, folder, f"part{start}")
                if error and len(batch) > 1:  # markers lost: read these pages one at a time
                    found, failed = {}, []
                    for number in batch:
                        one, one_error = _read_batch(doc, [number], executable, folder, f"page{number}")
                        found.update(one)
                        if one_error:
                            failed.append(f"page {number}: {one_error}")
                    error = "; ".join(failed) or None
                if error:
                    errors.append(error)
                for number, paragraphs in found.items():
                    result[number] = paragraphs
                    cached = _cache_file(cache_dir, source_sha, number, executable)
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    cached.write_text(json.dumps({"pages": {number: paragraphs}}, ensure_ascii=False),
                                      encoding="utf-8", newline="\n")
                done += len(batch)
                log(f"  ABBYY FineReader: {done} of {len(todo)} page(s) read, {len(todo) - done} left")
    except Exception as exc:  # noqa: BLE001  (OCR by FineReader is an improvement, never a reason to fail)
        errors.append(f"{type(exc).__name__}: {exc}")
    for error in errors:
        log(f"  ABBYY FineReader: {error}; those pages are read by Tesseract")
    return {**result, "error": "; ".join(errors)} if errors else result


def page_lines(paragraphs: list[str], page_rect, normalize, body_size: float) -> list[dict]:
    """Converter lines for one page from FineReader's paragraphs: one line per paragraph, in the body
    size and spread down the page (FineReader's text has no positions); each starts a paragraph of
    its own (``paragraph_start``) and is marked as OCR text."""
    texts = [t for t in (normalize(p).strip() for p in paragraphs) if t]
    height, width = max(page_rect.height, 1), max(page_rect.width, 1)
    # The parts the converter finds by position: a printed page number (a lone number first or last)
    # goes to the bottom band, and the trailing paragraphs that open with a note mark («(12) …») are the
    # page's footnotes, set smaller in the lower part of the page.
    folio = None
    if texts and PAGE_NUMBER.fullmatch(texts[-1]):
        folio = texts.pop()
    elif texts and PAGE_NUMBER.fullmatch(texts[0]):
        folio = texts.pop(0)
    split = len(texts)
    while split > 1 and NOTE_START.match(texts[split - 1]):
        split -= 1
    if split == len(texts) or not NOTE_START.match(texts[split]):
        split = len(texts)
    body, notes = texts[:split], texts[split:]
    lines = []

    def place(items, first, last, size):
        step = min(3 * size, (last - first) / max(len(items), 1))
        for n, text in enumerate(items):
            top = first + n * step
            lines.append({"text": text, "x0": width * 0.1, "x1": width * 0.9, "top": top, "bottom": top + size,
                          "baseline": top + size, "size": size, "font": "OCR", "bold": False, "glyphs": [],
                          "logical_glyphs": [], "source": "ocr", "ocr_engine": "abbyy", "paragraph_start": True,
                          "synthetic_position": True})

    place(body, height * 0.08, height * (0.58 if notes else 0.9), body_size)
    place(notes, height * 0.62, height * 0.9, round(body_size * 0.72, 1))
    if folio:
        place([folio], height * 0.95, height * 0.97, round(body_size * 0.8, 1))
    return lines


PAGE_NUMBER = re.compile(r"[-–(]?\s*\d{1,4}\s*[-–)]?")
NOTE_START = re.compile(r"^\(\s*\d{1,3}\s*\)")
