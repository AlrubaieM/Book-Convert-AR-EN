# /// script
# requires-python = ">=3.12"
# dependencies = ["markdown-it-py==4.2.0", "mdit-py-plugins>=0.4"]
# ///
"""A book whose only text is an OCR scan in hOCR form (Tesseract's XHTML, as the Internet Archive
publishes it: «<name>_hocr.html», with «<name>_page_numbers.json» beside it) → the vault's Markdown.

    uv run --script scripts/hocrbook.py preview "input/<book>.html" --page 21     # one page as Markdown
    uv run --script scripts/hocrbook.py stats   "input/<book>.html"               # fixes and confidence

`book.py convert` calls `render_hocr` for .html inputs. The text is OCR, so every page gets status
"ocr" and every citation says UNCERTAIN: check the page image before quoting. What the OCR read is
kept word for word, except a short list of fixes for misreadings that are certain from the page
layout or from this same book (each counted in structure.json → repairs.hocr_fixes):

- the Arabic comma «،», which this OCR reads as «؛», as «»» (when no «« is open), as «,» after an Arabic
  letter, or as a «ء» glued to a word whose form without it is common in the book and the glued
  form is not (so «الضررء» → «الضرر،», but «القضاء» stays);
- Arabic-Indic digits → Western digits (0-9), as everywhere in the vault;
- the printed page number at the foot of the page is removed (it becomes the page's printed label);
- runs of zeros glued to letters («0000لا»), which are ink noise, become ⟦?⟧.

Layout: paragraphs follow the OCR's paragraphs; a short centred paragraph that starts with الباب /
الفصل / المبحث / المطلب / الفرع (or تمهيد, مقدمة, خاتمة …) is a heading; small-type paragraphs below
the text that start with «(N)» are the page's footnotes, and «(N)» in the text of that page becomes
the reference [^pP-N].
"""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata as ud
import xml.etree.ElementTree as ET

XHTML = "{http://www.w3.org/1999/xhtml}"
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
ARABIC = "\u0600-\u06ff"
HEADING_WORDS = ("الباب", "الفصل", "المبحث", "المطلب", "الفرع", "تمهيد", "التمهيد", "مقدمة", "المقدمة",
                 "خاتمة", "الخاتمة", "الخلاصة", "قائمة المراجع", "المراجع", "الفهرس", "فهرس")
LEVELS = {"الباب": 2, "الفصل": 3, "المبحث": 4, "المطلب": 5, "الفرع": 6}
FOOTNOTE_START = re.compile(r"^\(\s*(\d{1,3})\s*\)")
NOISE = re.compile(r"(?<![\d.,/])0{3,}(?=[^\s\d.,/])[^\s\d]*")
GLUED_HAMZA = re.compile(rf"(?<![{ARABIC}])([{ARABIC}]{{2,}}?)ء(?![{ARABIC}])")


def _title(el) -> dict:
    out = {}
    for part in (el.get("title") or "").split(";"):
        bits = part.strip().split()
        if bits:
            out[bits[0]] = bits[1:]
    return out


def read(html: Path, numbers: Path | None = None) -> list[dict]:
    """Pages → paragraphs → lines → words, with sizes, boxes and confidence, in reading order."""
    root = ET.parse(html).getroot()
    labels = []
    if numbers and numbers.is_file():
        labels = [str(p.get("pageNumber") or "") for p in json.loads(numbers.read_text("utf-8")).get("pages", [])]
    pages = []
    for n, page in enumerate(root.iter(f"{XHTML}div"), 0):
        if page.get("class") != "ocr_page":
            continue
        box = [int(v) for v in _title(page).get("bbox", ["0", "0", "1", "1"])]
        pars = []
        for par in page.iter(f"{XHTML}p"):
            lines = []
            for line in par.iter(f"{XHTML}span"):
                if not (line.get("class") or "").startswith("ocr_") or line.get("class") == "ocrx_word":
                    continue
                t = _title(line)
                words = [((w.text or "").strip(), int((_title(w).get("x_wconf") or ["0"])[0]))
                         for w in line.iter(f"{XHTML}span") if w.get("class") == "ocrx_word"]
                words = [(ud.normalize("NFC", w), c) for w, c in words if w]
                if words:
                    lines.append({"words": words, "bbox": [int(v) for v in t.get("bbox", ["0"] * 4)],
                                  "size": float((t.get("x_size") or ["0"])[0])})
            if lines:
                pars.append({"lines": lines})
        number = len(pages) + 1
        label = labels[number - 1] if number - 1 < len(labels) else ""
        pages.append({"number": number, "width": box[2], "height": box[3], "pars": pars,
                      "label": label.translate(DIGITS) or None})
    return pages


def _text(line: dict) -> str:
    return " ".join(w for w, _ in line["words"])


def _par_text(par: dict) -> str:
    return " ".join(_text(l) for l in par["lines"])


def _body_size(pages: list[dict]) -> float:
    sizes = Counter(round(l["size"]) for p in pages for par in p["pars"] for l in par["lines"] if len(l["words"]) >= 6)
    return float(sizes.most_common(1)[0][0]) if sizes else 60.0


def _is_folio(par: dict, page: dict) -> bool:
    text = _par_text(par).translate(DIGITS).strip()
    line = par["lines"][-1]
    return (len(par["lines"]) == 1 and bool(re.fullmatch(r"\d{1,4}", text))
            and line["bbox"][1] > page["height"] * 0.85)


def _is_heading(par: dict, page: dict) -> int | None:
    text = _par_text(par).strip()
    if len(par["lines"]) > 3 or len(text) > 120:
        return None
    first = text.split()[0] if text.split() else ""
    word = next((h for h in HEADING_WORDS if text.startswith(h)), None)
    if not word:
        return None
    x0 = min(l["bbox"][0] for l in par["lines"])
    x1 = max(l["bbox"][2] for l in par["lines"])
    middle = (x0 + x1) / 2
    centred = abs(middle - page["width"] / 2) < page["width"] * 0.12 and (x1 - x0) < page["width"] * 0.75
    if not centred:
        return None
    return LEVELS.get(first, 3)


def fix_text(text: str, counts: Counter, common: Counter) -> str:
    """The certain fixes listed in the module docstring; counts what each changed."""
    out = text.translate(DIGITS)
    if out != text:
        counts["arabic_indic_digits"] += sum(1 for a, b in zip(text, out) if a != b)
    # «»» is an Arabic comma unless a «« is open before it
    chars, depth = [], 0
    for ch in out:
        if ch == "«":
            depth += 1
        elif ch == "»":
            if depth:
                depth -= 1
            else:
                ch = "،"
                counts["comma_from_guillemet"] += 1
        chars.append(ch)
    out = "".join(chars)
    out, n = re.subn("؛", "،", out)  # this OCR reads every printed «،» of the book as «؛» (checked on page images)
    counts["comma_from_semicolon"] += n
    out, n = re.subn(rf"(?<=[{ARABIC}]),", "،", out)
    counts["comma_from_latin_comma"] += n
    out, n = re.subn(r"\.ء(?=\s|$)", "،", out)
    counts["comma_from_dot_hamza"] += n

    def hamza(m: re.Match) -> str:
        base = m.group(1)
        if common[base] >= 2 and common[base] >= 2 * common[base + "ء"]:
            counts["comma_from_glued_hamza"] += 1
            return base + "،"
        return m.group(0)

    out = GLUED_HAMZA.sub(hamza, out)
    out, n = NOISE.subn("⟦?⟧", out)
    counts["noise_to_gap"] += n
    return out


def render_body(pages: list[dict], *, start_line: int) -> tuple[list[str], list[dict], Counter]:
    """Markdown lines of the pages (from ``start_line``), the page entries and the fix counts."""
    body = _body_size(pages)
    common = Counter(w for p in pages for par in p["pars"] for l in par["lines"] for w, _ in l["words"])
    counts: Counter = Counter()
    out: list[str] = []
    entries = []
    for page in pages:
        first = start_line + len(out)
        out += [f'<a id="page-{page["number"]}" data-pdf-page="{page["number"]}"'
                + (f' data-printed-page="{page["label"]}"' if page["label"] else "") + "></a>", ""]
        pars = [p for p in page["pars"] if not _is_folio(p, page)]
        if len(pars) != len(page["pars"]):
            counts["page_numbers_removed"] += len(page["pars"]) - len(pars)
        # footnotes: small type, below the text, starting with (N); everything after the first one
        notes_from = None
        for i, par in enumerate(pars):
            size = sum(l["size"] for l in par["lines"]) / len(par["lines"])
            if (size < body * 0.8 and FOOTNOTE_START.match(_par_text(par).translate(DIGITS).strip())
                    and par["lines"][0]["bbox"][1] > page["height"] * 0.45):
                notes_from = i
                break
        main, notes = (pars, []) if notes_from is None else (pars[:notes_from], pars[notes_from:])
        numbers: dict[str, str] = {}
        note_lines = []
        for par in notes:
            text = fix_text(_par_text(par), counts, common)
            m = FOOTNOTE_START.match(text)
            if m and m.group(1) not in numbers:
                numbers[m.group(1)] = f"p{page['number']}-{m.group(1)}"
                note_lines.append(f"[^{numbers[m.group(1)]}]: {text}")
            elif note_lines:
                note_lines[-1] += " " + text
            else:
                note_lines.append(text)
        for par in main:
            text = fix_text(_par_text(par), counts, common)
            for num, ident in numbers.items():
                text, n = re.subn(rf"\(\s*{num}\s*\)", f"[^{ident}]", text, count=1)
                counts["footnote_references"] += n
            level = _is_heading(par, page)
            out += [("#" * level + " " + text) if level else text, ""]
            counts["headings"] += bool(level)
        for line in note_lines:
            out += [line, ""]
        counts["footnotes"] += len(note_lines)
        last = start_line + len(out) - 1
        content = "\n".join(out[first - start_line + 2:])
        entries.append({"pdf_page": page["number"], "printed_label": page["label"],
                        "printed_label_source": "printed-folio" if page["label"] else None,
                        "anchor": f"#page-{page['number']}", "markdown_lines": [first, max(first, last)],
                        "text_source": "ocr" if content.strip() else "empty", "reader": None,
                        "ocr_checked": False, "ocr_agreement": None,
                        "status": "ocr" if content.strip() else "blank",
                        "ocr_lines": sum(len(p["lines"]) for p in pars), "gaps": content.count("⟦?⟧"),
                        "content_sha256": sha256(content.encode("utf-8")).hexdigest()})
    return out, entries, counts


def render_hocr(source: Path, *, title_ar: str | None, title_en: str, corrections=()) -> tuple[str, dict]:
    """Markdown and v3 index for an hOCR book; ``corrections`` are config/corrections entries
    ({page, find, replace, regex?}) applied to the final text of their page."""
    pages = read(source, source.with_suffix(".json"))
    confs = [c for p in pages for par in p["pars"] for l in par["lines"] for _, c in l["words"]]
    title = title_ar or ud.normalize("NFC", source.stem)
    head = ["<div dir=\"rtl\">", "", f"# {title}", "",
            "> ملاحظة المستودع: نص هذا الكتاب مقروء آليًا (OCR) من صور صفحاته المصوّرة، لا من نص رقمي؛ "
            "فكل صفحاته بحالة ‎ocr‎ وكل اقتباس منه غير مؤكد: يُراجع على صورة الصفحة قبل الاعتماد عليه. "
            "⟦?⟧ موضع لم تُقرأ حروفه، ووسوم ‎page‎ تحدد بداية كل صفحة ورقمها المطبوع. "
            "هذه الملاحظة من إعداد المستودع لا من نص المصدر.", ""]
    lines, entries, counts = render_body(pages, start_line=len(head) + 1)
    text = "\n".join(head + lines + ["</div>", ""])
    if corrections:
        text, applied = apply_corrections(text, entries, corrections)
        counts["corrections"] = applied
    from textbook import index_markdown  # same indexer as every other Markdown bundle

    sections, blocks, objects = index_markdown(text, generated=(1, len(head)), skip_heading_lines={3})
    for b in blocks:
        a, z = b["markdown_lines"]
        hit = [e for e in entries if e["markdown_lines"][0] <= z and e["markdown_lines"][1] >= a]
        if hit and b["text_source"] != "generated":
            b["pdf_pages"] = [hit[0]["pdf_page"], hit[-1]["pdf_page"]]
            labels = [e["printed_label"] for e in hit]
            b["printed_pages"] = [labels[0], labels[-1]] if any(labels) else None
            b["text_source"] = "ocr"
    for e in entries:  # page hashes over the final text
        a, z = e["markdown_lines"]
        e["content_sha256"] = sha256("\n".join(text.split("\n")[a + 1:z]).encode("utf-8")).hexdigest()
    return text, {"title": title, "title_source": "option" if title_ar else "file-name", "sections": sections,
                  "blocks": blocks, "objects": objects, "pages": entries, "heading_source": "hocr-layout",
                  "hocr_fixes": dict(counts), "word_confidence": {
                      "words": len(confs), "below_60": sum(c < 60 for c in confs),
                      "below_80": sum(c < 80 for c in confs)}}


def apply_corrections(text: str, entries: list[dict], corrections) -> tuple[str, int]:
    lines = text.split("\n")
    applied = 0
    for item in corrections:
        pattern = re.compile(item["find"] if item.get("regex") else re.escape(item["find"]))
        for e in entries:
            if item.get("page") and e["pdf_page"] != item["page"]:
                continue
            a, z = e["markdown_lines"]
            for i in range(a - 1, z):
                new, n = pattern.subn(item["replace"], lines[i])
                lines[i], applied = new, applied + n
    return "\n".join(lines), applied


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview", help="print pages as they will appear in the vault")
    p.add_argument("html", type=Path)
    p.add_argument("--page", type=int, action="append", required=True)
    s = sub.add_parser("stats", help="fix counts, page labels and word confidence")
    s.add_argument("html", type=Path)
    args = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.stdout.reconfigure(encoding="utf-8")
    text, index = render_hocr(args.html, title_ar=None, title_en="preview")
    if args.cmd == "stats":
        print(json.dumps({"pages": len(index["pages"]), "sections": len(index["sections"]),
                          "footnotes": sum(o["kind"] == "footnote" for o in index["objects"]),
                          "fixes": index["hocr_fixes"], "confidence": index["word_confidence"],
                          "labelled_pages": sum(bool(p["printed_label"]) for p in index["pages"])},
                         ensure_ascii=False, indent=1))
        return 0
    lines = text.split("\n")
    for e in index["pages"]:
        if e["pdf_page"] in args.page:
            a, z = e["markdown_lines"]
            print("\n".join(lines[a - 1:z]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
