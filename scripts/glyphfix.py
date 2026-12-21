# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pymupdf==1.28.2", "pdfplumber==0.11.10", "fonttools==4.67.0", "python-bidi==0.6.11",
#   "pillow>=11", "pyyaml==6.0.3", "regex==2026.9.29",
# ]
# ///
"""Fix the glyphs of one PDF book whose text layer maps them wrongly: digits read as other digits, and
letters read as a space (so they vanish: «لنجا» for «لنجاح», «ويحتا» for «ويحتاج»).

    uv run --script scripts/glyphfix.py scan  "output/<Title>"     # list the glyphs read wrongly
    uv run --script scripts/glyphfix.py write "output/<Title>"     # write config/corrections/<slug>-glyphs.yaml

A Word export can embed the number font twice under one name (a Type0 «Times New Roman» with a broken
ToUnicode map and a simple «Times New Roman» whose text is right). The converter tells them apart: the
Type0 one is named «<font>#type0». This script reads the book's PDF with the converter's own reader and
lists every digit glyph whose ToUnicode text differs from the digit its embedded font program draws
(the program's cmap), and every glyph the ToUnicode map gives as a space while the program draws an
Arabic letter there. `write` records each as a glyph reading for that font and glyph id only, so the
other font, and every other book, is untouched. Then run `uv run steps/8-add-book.py "<pdf>" --again`.
"""

import argparse
import collections
import re
import sys
import unicodedata as ud
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import primaryreader  # noqa: E402
from pagecheck import load, source_pdf  # noqa: E402

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def digit(text: str) -> str | None:
    text = (text or "").translate(DIGITS)
    return text if len(text) == 1 and text.isdigit() else None


def letter(text: str) -> str | None:
    text = ud.normalize("NFKC", text or "")
    return text if re.fullmatch("[ء-ي]{1,2}", text) else None


def read(pdf: Path, decisions: dict) -> dict:
    """The converter's primary reader; pages whose font it cannot resolve are left out, as the converter
    hands them to its second reader."""
    import pymupdf
    import pdfbook
    forced: set[int] = set()
    with pymupdf.open(pdf) as doc:
        while True:
            try:
                return primaryreader.read_pdf(pdf, {"settings": {"pages": {n: {"force_ocr": True} for n in sorted(forced)}},
                                                    **decisions})
            except ValueError as exc:
                match = pdfbook.FONT_ERROR.search(str(exc))
                new = (pdfbook._font_pages(doc, match[2]) | {int(match[1])}) - forced if match else set()
                if not new:
                    raise
                forced |= new


def wrong_glyphs(pdf: Path, known: list[dict] | None = None) -> list[dict]:
    """Digit glyphs whose text-layer digit is not the digit the embedded font program draws, and glyphs
    whose text layer is a space where the program draws an Arabic letter. Glyphs that the book's
    correction files already read (`known`) are left out."""
    import pdfbook
    decisions = pdfbook.glyph_decisions(known)
    result = read(pdf, decisions)
    done = {f"{g['font']}:{g['gid']}" for g in known or []}
    found = []
    for g in result["glyph_audit"]:
        identity = (g.get("font_identity") or g["font"]).split("+")[-1]
        if f"{identity}:{g['gid']}" in done or f"{g['font'].split('+')[-1]}:{g['gid']}" in done:
            continue
        cmap = g.get("cmap") or []
        raw, drawn = digit(g["text"]), {digit(v) for v in cmap}
        text = None
        if raw and len(drawn) == 1 and None not in drawn and drawn != {raw}:
            text = drawn.pop()
        elif g["text"] == " " and len({letter(v) for v in cmap}) == 1 and letter(cmap[0]):
            raw, text = "space", letter(cmap[0])
        if text:
            font = (g.get("font_identity") or g["font"]).split("+")[-1]
            found.append({"font": font, "gid": g["gid"], "text": text, "raw": raw, "page": g["page"]})
    return sorted(found, key=lambda f: (f["font"], f["gid"]))


def q(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def book(args) -> Path:
    return Path(args.book) if Path(args.book).is_absolute() else ROOT / args.book


def known_glyphs(data: dict, skip: str | None = None) -> list[dict]:
    import textfix
    glyphs = textfix.load_book_data(ROOT / "config" / "corrections", data["document"]["source"]["sha256"])["glyphs"]
    return [g for g in glyphs if g.get("file") != skip]


def cmd_scan(args) -> int:
    data, _ = load(book(args))
    found = wrong_glyphs(source_pdf(data), known_glyphs(data))
    for f in found:
        print(f"{f['font']} gid {f['gid']}: text layer «{f['raw']}», font draws «{f['text']}» (first p. {f['page']})")
    print(f"{len(found)} glyph(s) read wrongly")
    return 0


def cmd_write(args) -> int:
    folder = book(args)
    data, _ = load(folder)
    source = data["document"]["source"]
    slug = re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-")[:60]
    path = ROOT / "config" / "corrections" / f"{slug}-glyphs.yaml"
    found = wrong_glyphs(source_pdf(data), known_glyphs(data, skip=path.name))  # this file is written again
    lines = [f"# «{data['document'].get('title', folder.name)}»: glyphs whose text layer gives another digit or a space",
             "# (scripts/glyphfix.py: what each embedded font program draws).", "",
             f"source_sha256: {source['sha256']}", f"source_file: {q(source['file_name'])}", "glyphs:"]
    for f in found:
        basis = f"ToUnicode gives «{f['raw']}», the embedded font draws «{f['text']}» (first use p. {f['page']})"
        lines += [f"- font: {q(f['font'])}", f"  gid: {f['gid']}", f"  text: {q(f['text'])}", f"  basis: {q(basis)}"]
    if not found:
        lines[-1] = "glyphs: []"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{folder.name}: {len(found)} glyph reading(s) → {path.relative_to(ROOT)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, fn in (("scan", cmd_scan), ("write", cmd_write)):
        p = sub.add_parser(name)
        p.add_argument("book", help="the book's folder in output/")
        p.set_defaults(fn=fn)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
