"""Read-only audit of every structure.json bundle under the project's output/ folder.

Run with the project's venv:  python.exe -B check_structure.py
Writes report.json and report.txt next to this script. Never writes under the project.
"""

from __future__ import annotations

import collections
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote, unquote

import pymupdf
from markdown_it import MarkdownIt

ROOT = Path(r"C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review")
OUT = ROOT / "output"
INPUT = ROOT / "input"
HERE = Path(__file__).resolve().parent

PAGE_ANCHOR = re.compile(r'<a id="pdf-page-(\d+)"></a>')
ANY_ID = re.compile(r'\bid="([^"]+)"')
TAG = re.compile(r"<[^>]+>")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
NUMERIC_LINE = re.compile(r"^[\s\-–—(){}\[\].ـ]*([0-9٠-٩۰-۹]{1,4})[\s\-–—(){}\[\].ـ]*$")
FOOTNOTE_MARK = re.compile(r"\(\s?[0-9٠-٩]{1,3}\s?\)")
FOOTNOTE_BODY = re.compile(r"^\s*\(\s?[0-9٠-٩]{1,3}\s?\)")
HEADING_WORDS = re.compile(
    r"(الفصل|المبحث|المطلب|الفرع|المقدمة|مقدمة|الخاتمة|خاتمة|تمهيد|التمهيد|الباب|"
    r"المصادر|المراجع|فهرس|الفهرس|ملخص|المستخلص|النتائج|التوصيات|أولا|أولاً|ثانيا|ثانياً)"
)
BOLD_ONLY = re.compile(r'^<span dir="auto"><strong>(.*)</strong></span>\s*$')
ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def eol(data: bytes) -> dict:
    crlf = data.count(b"\r\n")
    lone_cr = data.count(b"\r") - crlf
    lone_lf = data.count(b"\n") - crlf
    kinds = [name for name, n in (("CRLF", crlf), ("LF", lone_lf), ("CR", lone_cr)) if n]
    style = "none" if not kinds else kinds[0] if len(kinds) == 1 else "mixed:" + "+".join(kinds)
    return {"style": style, "crlf": crlf, "lone_lf": lone_lf, "lone_cr": lone_cr,
            "utf8_bom": data.startswith(b"\xef\xbb\xbf"), "ends_with_newline": data.endswith(b"\n")}


def git_text_auto_is_binary(data: bytes) -> bool:
    """Mirror git convert.c gather_stats/convert_is_binary for text=auto."""
    crlf = data.count(b"\r\n")
    lone_cr = data.count(b"\r") - crlf
    nul = data.count(b"\x00")
    ctrl = sum(data.count(bytes([c])) for c in range(32) if c not in (8, 9, 10, 12, 13, 27)) + data.count(b"\x7f")
    if data.endswith(b"\x1a"):
        ctrl -= 1
    printable = len(data) - ctrl - data.count(b"\r") - data.count(b"\n")
    return bool(lone_cr or nul or (printable >> 7) < ctrl)


def git_checkout_bytes(data: bytes) -> bytes:
    """Bytes after commit+checkout with '* text=auto eol=lf' (CRLF -> LF for text files)."""
    if git_text_auto_is_binary(data):
        return data
    return data.replace(b"\r\n", b"\n")


def file_eol_report(path: Path, recorded_sha: str | None = None) -> dict:
    data = path.read_bytes()
    info = {"file": str(path.relative_to(OUT)), "bytes": len(data), **eol(data),
            "git_text_auto_binary": git_text_auto_is_binary(data)}
    after = git_checkout_bytes(data)
    info["changes_after_git_eol_lf"] = after != data
    if recorded_sha is not None:
        info["recorded_sha256"] = recorded_sha
        info["sha_matches_now"] = sha(data) == recorded_sha
        info["sha_matches_after_git_eol_lf"] = sha(after) == recorded_sha
    return info


def md_lines(raw: bytes) -> list[str]:
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def plain(line: str) -> str:
    return html.unescape(TAG.sub("", line)).strip()


def numeric_value(text: str) -> int | None:
    m = NUMERIC_LINE.match(text)
    return int(m[1].translate(DIGITS)) if m else None


def label_value(label) -> int | None:
    if label is None:
        return None
    s = str(label).translate(DIGITS)
    return int(s) if s.isdigit() else None


def pdf_band_numbers(page) -> dict:
    """Numeric words in the top 12% and bottom 12% of the page from the PDF text layer."""
    h = page.rect.height
    top, bottom = [], []
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        value = numeric_value(word)
        if value is None:
            continue
        if y1 <= h * 0.12:
            top.append(value)
        elif y0 >= h * 0.88:
            bottom.append(value)
    return {"top": top, "bottom": bottom}


def audit_v2(bundle: Path, s: dict, rep: dict, inputs: dict) -> None:
    md_path = bundle / s["markdown"]["file"]
    raw = md_path.read_bytes()
    lines = md_lines(raw)
    text_all = "\n".join(lines)
    pages = s["pages"]
    errors, warnings = rep["errors"], rep["warnings"]
    n = len(pages)

    # --- source PDF identity and page count
    pdf_path = bundle / "_support" / "source.pdf"
    pdf_bytes = pdf_path.read_bytes()
    pdf_sha = sha(pdf_bytes)
    doc = pymupdf.open(pdf_path)
    rep["pdf"] = {"sha256_actual": pdf_sha, "sha256_recorded": s["source_pdf"]["sha256"],
                  "sha_match": pdf_sha == s["source_pdf"]["sha256"],
                  "pymupdf_page_count": doc.page_count, "recorded_page_count": s["source_pdf"]["page_count"],
                  "pages_len": n, "toc_entries": len(doc.get_toc()),
                  "page_label_rules": doc.get_page_labels(),
                  "metadata": {k: v for k, v in (doc.metadata or {}).items() if v}}
    if not rep["pdf"]["sha_match"]:
        errors.append("source_pdf.sha256 != sha256(_support/source.pdf)")
    if not (doc.page_count == s["source_pdf"]["page_count"] == n):
        errors.append(f"page count mismatch: pdf={doc.page_count} recorded={s['source_pdf']['page_count']} pages[]={n}")
    numbers = [p["pdf_page"] for p in pages]
    if numbers != list(range(1, n + 1)):
        errors.append("pdf_page values are not 1..N contiguous")

    # --- Markdown structure: H1, anchors, ranges
    rep["markdown_line_count"] = len(lines)
    rep["h1"] = lines[0] if lines else None
    if not lines or not lines[0].startswith("# "):
        errors.append("line 1 is not an H1")
    if len(lines) > 1 and lines[1] != "":
        warnings.append("line 2 is not blank")
    anchor_lines = collections.defaultdict(list)
    for i, line in enumerate(lines, 1):
        for m in PAGE_ANCHOR.finditer(line):
            anchor_lines[int(m[1])].append(i)
    all_ids = collections.Counter(m[1] for m in ANY_ID.finditer(text_all))
    rep["duplicate_ids_in_md"] = {k: v for k, v in all_ids.items() if v > 1}
    if rep["duplicate_ids_in_md"]:
        errors.append(f"duplicate id attributes in Markdown: {list(rep['duplicate_ids_in_md'])[:5]}")
    stray = sorted(set(anchor_lines) - set(numbers))
    if stray:
        errors.append(f"page anchors in Markdown with no pages[] entry: {stray[:10]}")

    range_errors, anchor_errors, target_errors, heading_errors = [], [], [], []
    prev_end = None
    covered = 0
    for p in pages:
        num = p["pdf_page"]
        start, end = p["markdown_lines"]
        if not (1 <= start <= end <= len(lines)):
            range_errors.append(f"p{num}: invalid range {start}-{end}")
            continue
        if prev_end is not None and start != prev_end + 1:
            range_errors.append(f"p{num}: start {start} != previous end+1 {prev_end + 1} (gap/overlap)")
        prev_end = end
        covered += end - start + 1
        if lines[start - 1] != f'<a id="pdf-page-{num}"></a>':
            anchor_errors.append(f"p{num}: line {start} is {lines[start - 1][:60]!r}")
        if start + 1 < len(lines) and lines[start + 1] != f"## صفحة PDF {num}":
            heading_errors.append(f"p{num}: line {start + 2} is not the generated page heading")
        if len(anchor_lines.get(num, [])) != 1:
            anchor_errors.append(f"p{num}: anchor occurs {len(anchor_lines.get(num, []))} times")
        target = p["target"]
        file_part, _, frag = target.partition("#")
        if unquote(file_part) != s["markdown"]["file"] or quote(s["markdown"]["file"], safe="") != file_part:
            target_errors.append(f"p{num}: target file part {file_part!r} does not encode markdown.file")
        if frag != f"pdf-page-{num}" or all_ids.get(frag, 0) != 1:
            target_errors.append(f"p{num}: fragment {frag!r} present {all_ids.get(frag, 0)} times as id")
    first_start = pages[0]["markdown_lines"][0] if pages else None
    last_end = pages[-1]["markdown_lines"][1] if pages else None
    rep["coverage"] = {"first_start": first_start, "last_end": last_end, "line_count": len(lines),
                       "lines_covered": covered,
                       "uncovered_after_h1": [i for i in range(2, (first_start or 1)) if lines[i - 1] != ""]
                       + ([f"{last_end + 1}..{len(lines)}"] if last_end and last_end < len(lines) else [])}
    if first_start != 3:
        warnings.append(f"first page starts at line {first_start}, expected 3")
    if last_end != len(lines):
        errors.append(f"last page ends at {last_end}, Markdown has {len(lines)} lines")
    for bucket, name in ((range_errors, "range"), (anchor_errors, "anchor"), (target_errors, "target"),
                         (heading_errors, "page-heading")):
        if bucket:
            errors.append(f"{len(bucket)} {name} problems, e.g. {bucket[:3]}")
    rep["range_anchor_target_ok"] = not (range_errors or anchor_errors or target_errors)

    # --- page images
    missing_images = [p["pdf_page"] for p in pages
                      if not (bundle / "_support" / "pages" / f"page-{p['pdf_page']:04d}.png").is_file()]
    extra = sorted({f.name for f in (bundle / "_support" / "pages").glob("*.png")}
                   - {f"page-{p['pdf_page']:04d}.png" for p in pages})
    rep["page_images"] = {"missing": missing_images, "extra": extra}
    if missing_images:
        errors.append(f"missing page images for {missing_images[:10]}")

    # --- review.json agreement
    review_path = bundle / "_support" / "review.json"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    rev_status = {p["page"]: p["status"] for p in review["pages"]}
    expected = dict(rev_status)
    corrections_path = bundle / "_support" / "corrections.json"
    if corrections_path.exists():
        corr = json.loads(corrections_path.read_text(encoding="utf-8"))
        draft = bundle / "_support" / "automatic-draft.md"
        draft_bytes = draft.read_bytes()
        rep["corrections"] = {
            "pages": corr["pages"], "notes": corr.get("notes"),
            "draft_sha_actual": sha(draft_bytes), "draft_sha_recorded": corr["draft_markdown_sha256"],
            "draft_sha_match": sha(draft_bytes) == corr["draft_markdown_sha256"],
            "final_sha_match_structure": corr["final_markdown_sha256"] == s["markdown"]["sha256"],
            "final_sha_match_file": corr["final_markdown_sha256"] == sha(raw),
            "source_sha_match": corr["source_sha256"] == pdf_sha,
            "review_yaml_sha256": corr["review_sha256"],
            "review_yaml_in_bundle": any(sha(f.read_bytes()) == corr["review_sha256"]
                                         for f in bundle.rglob("*") if f.is_file() and f.stat().st_size < 5_000_000),
            "review_json_status_for_corrected_pages": {c["pdf_page"]: rev_status.get(c["pdf_page"]) for c in corr["pages"]},
        }
        for c in corr["pages"]:
            expected[c["pdf_page"]] = c["text_status"]
        for key in ("draft_sha_match", "final_sha_match_structure", "final_sha_match_file", "source_sha_match"):
            if not rep["corrections"][key]:
                errors.append(f"corrections.json {key} is False")
        # page-by-page diff between draft and final using each file's own page ranges
        draft_lines = md_lines(draft_bytes)
        draft_ranges = {}
        cur = None
        for i, line in enumerate(draft_lines):
            m = PAGE_ANCHOR.fullmatch(line)
            if m:
                cur = int(m[1])
                draft_ranges[cur] = [i, i]
            if cur:
                draft_ranges[cur][1] = i
        changed = []
        for p in pages:
            a, b = p["markdown_lines"]
            da, db = draft_ranges[p["pdf_page"]]
            final_body = [l for l in lines[a - 1:b] if l.strip()]
            draft_body = [l for l in draft_lines[da:db + 1] if l.strip()]
            if final_body != draft_body:
                changed.append({"pdf_page": p["pdf_page"], "draft_nonblank_lines": len(draft_body) - 2,
                                "final_nonblank_lines": len(final_body) - 2,
                                "final_body_preview": [plain(l)[:80] for l in final_body[2:7] if plain(l)]})
        rep["corrections"]["pages_changed_vs_draft"] = changed
        changed_set = {c["pdf_page"] for c in changed}
        corr_set = {c["pdf_page"] for c in corr["pages"]}
        if changed_set - corr_set:
            errors.append(f"pages changed vs automatic draft but absent from corrections.json: {sorted(changed_set - corr_set)}")
        status_only = sorted(corr_set - changed_set)
        rep["corrections"]["status_only_pages(draft_already_blank)"] = status_only
        for num in status_only:
            da, db = draft_ranges[num]
            if any(l.strip() for l in draft_lines[da + 3:db + 1]) or expected.get(num) != "visually-blank":
                errors.append(f"corrections page {num} unchanged but draft not blank or status not visually-blank")
    status_mismatch = [(p["pdf_page"], p.get("text_status"), expected.get(p["pdf_page"])) for p in pages
                       if p.get("text_status") != expected.get(p["pdf_page"])]
    rep["text_status_counts"] = dict(collections.Counter(p.get("text_status") for p in pages))
    rep["review_json_status_counts"] = dict(collections.Counter(rev_status.values()))
    rep["text_status_mismatch"] = status_mismatch
    if status_mismatch:
        errors.append(f"text_status disagrees with review.json/corrections for {len(status_mismatch)} pages: {status_mismatch[:5]}")
    rep["review_json"] = {"bytes": review_path.stat().st_size, "source_name": review.get("source_name"),
                          "sha_match_source": review.get("sha256") == pdf_sha,
                          "primary_reader_error": review.get("primary_reader_error"),
                          "document_issues": review.get("document_issues"),
                          "forced_ocr_pages": sum(1 for p in review["pages"] if p.get("forced_ocr")),
                          "pages_with_ocr_regions": sum(1 for p in review["pages"] if p.get("ocr")),
                          "native_readers_agree_pages": sum(1 for p in review["pages"] if p.get("native_readers_agree")),
                          "issue_kinds": dict(sum((collections.Counter(p.get("issues") or {}) for p in review["pages"]),
                                                  collections.Counter())),
                          "pages_with_tables": sum(1 for p in review["pages"] if p.get("table_rows")),
                          "table_count": sum(len(p.get("table_rows") or []) for p in review["pages"]),
                          "image_regions": sum(len(p.get("images") or []) for p in review["pages"])}
    if not rep["review_json"]["sha_match_source"]:
        errors.append("review.json sha256 != source.pdf sha256")

    # --- printed labels
    labels = [p["printed_label"] for p in pages]
    pdf_labels = [doc[i].get_label() or None for i in range(doc.page_count)]
    rep["printed_labels"] = {
        "non_null": sum(l is not None for l in labels), "total": n,
        "first_non_null": next((l for l in labels if l is not None), None),
        "last_non_null": next((l for l in reversed(labels) if l is not None), None),
        "equal_to_pymupdf_get_label": labels == pdf_labels,
    }
    md_candidates, pdf_candidates, agree, disagree, missing_but_found = {}, {}, 0, [], []
    for i, p in enumerate(pages):
        a, b = p["markdown_lines"]
        body = [plain(l) for l in lines[a + 2:b] if plain(l)]
        cands = [numeric_value(x) for x in (body[:1] + body[-1:]) if numeric_value(x) is not None]
        band = pdf_band_numbers(doc[i])
        md_candidates[p["pdf_page"]] = cands
        pdf_candidates[p["pdf_page"]] = band
        found = cands + band["top"] + band["bottom"]
        lv = label_value(p["printed_label"])
        if lv is not None:
            if lv in found:
                agree += 1
            elif found:
                disagree.append((p["pdf_page"], p["printed_label"], sorted(set(found))))
        elif found:
            missing_but_found.append((p["pdf_page"], sorted(set(found))))
    rep["printed_labels"].update({
        "label_confirmed_by_page_text": agree,
        "label_vs_page_text_disagreements": disagree[:15],
        "null_label_but_page_number_found": len(missing_but_found),
        "null_label_examples": missing_but_found[:12],
    })
    # sequence check of found numbers (offset pdf_page -> printed)
    offsets = collections.Counter()
    for num, found in missing_but_found:
        for v in found:
            offsets[v - num] += 1
    rep["printed_labels"]["dominant_offset_printed_minus_pdf"] = offsets.most_common(3)

    # --- sections / objects / outline evidence
    heading_lines = [(i, l) for i, l in enumerate(lines, 1) if ATX.match(l)]
    generated = [(i, l) for i, l in heading_lines if re.fullmatch(r"## صفحة PDF \d+", l)]
    explicit = [(i, l) for i, l in heading_lines if (i, l) not in generated and i != 1]
    bold_only = []
    keyword_heads = []
    for i, l in enumerate(lines, 1):
        m = BOLD_ONLY.match(l.rstrip())
        if m:
            t = plain(m[1])
            bold_only.append((i, t))
            if len(t) <= 80 and HEADING_WORDS.search(t):
                keyword_heads.append((i, t))
    footnote_marks = sum(len(FOOTNOTE_MARK.findall(plain(l))) for l in lines)
    footnote_bodies = [(i, plain(l)[:70]) for i, l in enumerate(lines, 1) if FOOTNOTE_BODY.match(plain(l))]
    tables_md = sum(1 for l in lines if re.match(r"\s*<table\b", l, re.I))
    # running headers/footers: digit-free plain lines repeated on more than 40% of pages
    per_page = collections.Counter()
    for p in pages:
        a, b = p["markdown_lines"]
        keys = {re.sub(r"[0-9٠-٩]+", "#", plain(l)) for l in lines[a + 2:b] if plain(l)}
        per_page.update(k for k in keys if len(k) >= 4)
    furniture = [(k[:60], c) for k, c in per_page.most_common() if c > max(2, 0.4 * n)]
    rep["structure_evidence"] = {
        "sections": len(s["sections"]), "objects": len(s["objects"]), "pdf_outline": len(s["pdf_outline"]),
        "pdf_toc_entries_pymupdf": len(doc.get_toc()),
        "explicit_md_headings_besides_h1_and_page_headings": len(explicit),
        "generated_page_headings": len(generated),
        "bold_only_lines": len(bold_only),
        "heading_keyword_bold_lines": len(keyword_heads),
        "heading_keyword_examples": keyword_heads[:12],
        "inline_footnote_markers_(n)": footnote_marks,
        "lines_starting_with_(n)_footnote_bodies": len(footnote_bodies),
        "footnote_body_examples": footnote_bodies[:6],
        "html_tables_in_md": tables_md,
        "object_kinds": dict(collections.Counter(o.get("kind") for o in s["objects"])),
        "running_furniture_lines_(text,pages)": furniture[:6],
    }
    if furniture:
        warnings.append(f"{len(furniture)} running header/footer lines are inside page text, unmarked in JSON")
    if len(s["pdf_outline"]) != len(doc.get_toc()):
        errors.append(f"pdf_outline has {len(s['pdf_outline'])} entries, PDF has {len(doc.get_toc())} bookmarks")
    if tables_md != rep["structure_evidence"]["object_kinds"].get("table", 0):
        errors.append(f"Markdown has {tables_md} <table> blocks but objects lists "
                      f"{rep['structure_evidence']['object_kinds'].get('table', 0)} tables")
    if not s["sections"] and keyword_heads:
        warnings.append(f"sections[] empty although {len(keyword_heads)} bold heading-like lines exist")
    if not s["objects"] and (footnote_marks or footnote_bodies):
        warnings.append(f"objects[] empty although {footnote_marks} inline (n) footnote markers and "
                        f"{len(footnote_bodies)} (n)-led lines exist")
    doc.close()


def audit_v1(bundle: Path, s: dict, rep: dict) -> None:
    errors, warnings = rep["errors"], rep["warnings"]
    md_path = bundle / s["markdown"]["file"]
    raw = md_path.read_bytes()
    lines = md_lines(raw)
    src = sorted((bundle / "_support").glob("source.*"))
    rep["source_files"] = [f.name for f in src]
    if len(src) != 1:
        errors.append(f"expected exactly one _support/source.*, found {[f.name for f in src]}")
    else:
        actual = sha(src[0].read_bytes())
        rep["source"] = {"sha256_actual": actual, "sha256_recorded": s["source"]["sha256"],
                         "match": actual == s["source"]["sha256"], "name": s["source"]["name"]}
        if actual != s["source"]["sha256"]:
            errors.append("source.sha256 != sha256(_support/source.*)")
        if src[0].suffix == ".md":
            rep["md_identical_to_source"] = src[0].read_bytes() == raw
    bad = []
    for sec in s["sections"]:
        ln = sec["markdown_line"]
        line = lines[ln - 1] if 1 <= ln <= len(lines) else None
        m = ATX.match(line) if line is not None else None
        if not m:
            nxt = lines[ln] if ln < len(lines) else ""
            if line is not None and re.fullmatch(r" {0,3}(=+|-+)\s*", nxt or ""):
                ok = line.strip() == sec["title"] and (sec["level"] == (1 if nxt.strip()[0] == "=" else 2))
                if not ok:
                    bad.append((ln, sec["title"], line))
                continue
            bad.append((ln, sec["title"], line))
            continue
        if len(m[1]) != sec["level"] or (m[2] or "").strip() != sec["title"]:
            bad.append((ln, sec["title"], line))
    rep["sections_checked"] = len(s["sections"])
    rep["section_mismatches"] = bad
    if bad:
        errors.append(f"{len(bad)} sections do not point at a matching heading line: {bad[:3]}")
    tokens = MarkdownIt("commonmark", {"html": True}).enable("table").parse(raw.decode("utf-8-sig"))
    md_heads = [t.map[0] + 1 for t in tokens if t.type == "heading_open"]
    rep["markdown_heading_count"] = len(md_heads)
    if md_heads != [x["markdown_line"] for x in s["sections"]]:
        errors.append("sections[] does not list exactly the Markdown headings in order")
    rep["markdown_line_count"] = len(lines)
    # section spans: how long is each section (no end line recorded)
    starts = [x["markdown_line"] for x in s["sections"]]
    spans = [(b - a) for a, b in zip(starts, starts[1:] + [len(lines) + 1])]
    rep["section_span_lines"] = {"min": min(spans) if spans else None, "max": max(spans) if spans else None}
    rep["lines_before_first_section"] = (starts[0] - 1) if starts else len(lines)
    titles = [x["title"] for x in s["sections"]]
    dup = [t for t, c in collections.Counter(titles).items() if c > 1]
    rep["duplicate_section_titles"] = dup
    if dup:
        warnings.append(f"{len(dup)} section titles repeat (no ids/parents to disambiguate): {dup[:4]}")
    markup = [t for t in titles if re.search(r"[*_`\[\]\\]", t)]
    if markup:
        warnings.append(f"{len(markup)} titles keep raw Markdown markup: {markup[:3]}")
    # front matter / review.json
    rv = bundle / "_support" / "review.json"
    if rv.exists():
        rep["review_json"] = {"bytes": rv.stat().st_size, "content": json.loads(rv.read_text(encoding="utf-8"))}


LEAK_PATTERNS = {
    "C:\\": re.compile(rb"[A-Za-z]:\\\\?"),
    "C:/": re.compile(rb"\b[A-Za-z]:/"),
    "Users": re.compile(rb"Users"),
    "rubaie": re.compile(rb"rubaie", re.I),
    "AppData": re.compile(rb"AppData"),
    "home-path": re.compile(rb"/home/|/Users/|~/"),
}


def leak_scan(bundle: Path) -> dict:
    hits = {}
    for f in sorted(bundle.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in {".md", ".json", ".yaml", ".yml", ".txt"}:
            continue
        data = f.read_bytes()
        for name, rx in LEAK_PATTERNS.items():
            found = [m.start() for m in rx.finditer(data)]
            if found:
                ctx = [data[max(0, i - 40):i + 60].decode("utf-8", "replace").replace("\n", " ").replace("\r", "")
                       for i in found[:3]]
                hits.setdefault(str(f.relative_to(OUT)), {})[name] = {"count": len(found), "contexts": ctx}
    return hits


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    inputs = {}
    for f in sorted(INPUT.iterdir()):
        if f.is_file():
            inputs[sha(f.read_bytes())] = {"name": f.name, "bytes": f.stat().st_size}
    yaml_hashes = {}
    for top in ("samples", "work", "config", "input", "output", "tests", "Reviewed-output"):
        for f in (ROOT / top).rglob("*"):
            if f.suffix.lower() in {".yaml", ".yml"} and f.is_file():
                yaml_hashes[sha(f.read_bytes())] = str(f.relative_to(ROOT))
    report = {"inputs": inputs, "bundles": {}}
    for bundle in sorted(p for p in OUT.iterdir() if p.is_dir() and not p.name.startswith(".")):
        rep = {"errors": [], "warnings": []}
        report["bundles"][bundle.name] = rep
        sj = bundle / "structure.json"
        s = json.loads(sj.read_text(encoding="utf-8"))
        rep["schema_version"] = s.get("schema_version")
        rep["top_level_keys"] = list(s)
        md_path = bundle / s["markdown"]["file"]
        rep["markdown_file"] = s["markdown"]["file"]
        rep["markdown_exists"] = md_path.is_file()
        if not md_path.is_file():
            rep["errors"].append("markdown.file missing")
            continue
        md_info = file_eol_report(md_path, s["markdown"]["sha256"])
        rep["markdown_sha"] = md_info
        if not md_info["sha_matches_now"]:
            rep["errors"].append("markdown.sha256 != sha256(md bytes)")
        if md_info["sha_matches_now"] and not md_info["sha_matches_after_git_eol_lf"]:
            rep["warnings"].append("markdown.sha256 would NOT match after git text=auto eol=lf checkout")
        rep["eol_all_text_files"] = [file_eol_report(f) for f in sorted(bundle.rglob("*"))
                                     if f.is_file() and f.suffix.lower() in {".md", ".json"}]
        src_sha = s.get("source_pdf", {}).get("sha256") or s.get("source", {}).get("sha256")
        rep["source_sha256"] = src_sha
        rep["matches_current_input"] = inputs.get(src_sha, {}).get("name")
        if src_sha not in inputs:
            rep["warnings"].append("STALE: source hash matches no file currently in input/")
        if s.get("schema_version") == 2:
            audit_v2(bundle, s, rep, inputs)
            if "corrections" in rep:
                rep["corrections"]["review_yaml_found_in_project"] = yaml_hashes.get(rep["corrections"]["review_yaml_sha256"])
        elif s.get("schema_version") == 1:
            audit_v1(bundle, s, rep)
        else:
            rep["errors"].append(f"unknown schema_version {s.get('schema_version')}")
        rep["path_or_user_leaks"] = leak_scan(bundle)
        rep["support_sizes"] = {str(f.relative_to(bundle)): f.stat().st_size for f in sorted((bundle / "_support").glob("*"))
                                if f.is_file()}
    matched = {r["source_sha256"] for r in report["bundles"].values()}
    report["inputs_without_bundle"] = [v["name"] for k, v in inputs.items() if k not in matched]
    # cross-bundle: reviewed vs automatic
    names = list(report["bundles"])
    for name in names:
        if name.endswith("-reviewed"):
            base = name[: -len("-reviewed")]
            if base in report["bundles"]:
                a = OUT / base
                b = OUT / name
                sa = json.loads((a / "structure.json").read_text(encoding="utf-8"))
                draft_same = (b / "_support" / "automatic-draft.md").read_bytes() == (a / sa["markdown"]["file"]).read_bytes()
                review_same = (b / "_support" / "review.json").read_bytes() == (a / "_support" / "review.json").read_bytes()
                pdf_same = (b / "_support" / "source.pdf").read_bytes() == (a / "_support" / "source.pdf").read_bytes()
                report["bundles"][name]["vs_automatic_bundle"] = {
                    "automatic_draft_identical_to_base_md": draft_same,
                    "review_json_identical_to_base": review_same, "source_pdf_identical": pdf_same}
    out_json = HERE / "report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
    # compact text summary
    lines = []
    for name, rep in report["bundles"].items():
        lines.append(f"=== {name}  (schema v{rep.get('schema_version')})")
        lines.append(f"  md sha now={rep['markdown_sha']['sha_matches_now']} after-git-lf={rep['markdown_sha']['sha_matches_after_git_eol_lf']} "
                     f"eol={rep['markdown_sha']['style']} binary-to-git={rep['markdown_sha']['git_text_auto_binary']}")
        lines.append("  eol: " + ", ".join(f"{e['file'].split(chr(92))[-1]}={e['style']}" for e in rep["eol_all_text_files"]))
        lines.append(f"  input match: {rep['matches_current_input']}")
        for key in ("pdf", "coverage", "text_status_counts", "review_json_status_counts", "printed_labels",
                    "structure_evidence", "corrections", "vs_automatic_bundle", "source", "sections_checked",
                    "section_mismatches", "markdown_heading_count", "section_span_lines", "lines_before_first_section",
                    "duplicate_section_titles", "md_identical_to_source", "support_sizes"):
            if key in rep:
                lines.append(f"  {key}: {json.dumps(rep[key], ensure_ascii=False, default=str)[:1500]}")
        if "review_json" in rep:
            rj = dict(rep["review_json"])
            lines.append(f"  review_json: {json.dumps(rj, ensure_ascii=False, default=str)[:900]}")
        lines.append(f"  leaks: {json.dumps(rep['path_or_user_leaks'], ensure_ascii=False)[:800]}")
        lines.append(f"  ERRORS ({len(rep['errors'])}): " + json.dumps(rep["errors"], ensure_ascii=False)[:1500])
        lines.append(f"  WARNINGS ({len(rep['warnings'])}): " + json.dumps(rep["warnings"], ensure_ascii=False)[:1500])
    lines.append(f"inputs: {json.dumps(report['inputs'], ensure_ascii=False)}")
    lines.append(f"inputs_without_bundle: {report['inputs_without_bundle']}")
    (HERE / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
