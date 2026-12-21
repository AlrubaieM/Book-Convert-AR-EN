# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "pymupdf==1.28.2", "pdfplumber==0.11.10", "fonttools==4.67.0", "python-bidi==0.6.11",
#   "pillow>=11", "pyyaml==6.0.3", "regex==2026.9.29",
# ]
# ///
"""Cross-check a converted PDF book against OCR of its page images, word by word, for two faults that a
letters-only page check cannot see:

  1. swapped «را»: Word draws «ر» + «ا» overlapped, so the reader orders them «ار» («القارر» for
     «القرار», «إاردة» for «إرادة»);
  2. reversed numbers: a number whose digits come out in reverse order («المادة74» for «المادة 47»);
  3. a dropped letter: a glyph the text layer lost («الخرو» for «الخروج»; only a final ج, ح or خ), proposed only when the
     page's OCR has the full word and not the short one;
  4. wrong digits: a font whose ToUnicode map gives one digit while the font's own cmap gives another
     (Word exports: «0211» for «2016»). These become glyph readings (font + glyph id → the cmap digit),
     so every use of the glyph is fixed; check one use of each on the page image.

    uv run --script scripts/ocrcheck.py scan  "output/<Title>"     # list the fixes the page images support
    uv run --script scripts/ocrcheck.py write "output/<Title>"     # write them to config/corrections/<slug>-ocrcheck.yaml

A fix is proposed only when the book's word is NOT among the OCR words of that page and its repaired form
IS (so a real «ار» such as «الإدارة», or a real number, is never touched). Each fix is a page-bound,
whole-word correction whose basis names the OCR evidence. Look at a few of them on the page images
(scripts/pagecheck.py show) before running `uv run steps/6-apply-corrections.py`.
OCR results are cached in work/cache/ocrcheck/.
"""

import argparse
import json
import collections
import re
import sys
import unicodedata as ud
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import booktools  # noqa: E402
import ocrwords  # noqa: E402
from pagecheck import load, page_text, source_pdf  # noqa: E402

HARAKAT = re.compile(r"[ً-ْٰـ]")
MARKERS = re.compile(r"⟦/?(?:OCR|TRANSCRIBED)⟧|⟦\?⟧|\[\^[^\]]*\]:?|<[^>]+>|[#>*_`]")
TOKEN = re.compile(r"[ء-ي]+|[٠-٩۰-۹0-9]+")  # letters and digits apart: «المادة74» gives «المادة», «74»
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def norm(word: str) -> str:
    return ud.normalize("NFC", HARAKAT.sub("", word)).translate(DIGITS)


def swaps(word: str):
    """Each «ار» in the word turned back into «را», one at a time and all together."""
    spots = [m.start() for m in re.finditer("ار", word)]
    out = set()
    for i in spots:
        out.add(word[:i] + "را" + word[i + 2:])
    if len(spots) > 1:
        out.add(word.replace("ار", "را"))
    return out


DROPPED = "جحخ"  # final forms some Word fonts draw without a text-layer letter


def dropped_letter(word: str):
    """The word with a final «ج», «ح» or «خ» put back (a final glyph the text layer lost: «الخرو» for
    «الخروج», «الوضو» for «الوضوح»). Only for words of 2+ letters."""
    if len(word) < 2 or not re.fullmatch("[ء-ي]+", word):
        return set()
    return {word + c for c in DROPPED}


def reversed_numbers(word: str):
    """The word with each run of 2+ digits reversed (a run that reads the same both ways gives nothing)."""
    runs = [m for m in re.finditer(r"\d{2,}", word) if m.group() != m.group()[::-1]]
    return {re.sub(r"\d{2,}", lambda m: m.group()[::-1], word)} if runs else set()


def ocr_tokens(page: pymupdf.Page, settings: dict, identity: str) -> set[str]:
    cache = ROOT / "work" / "cache" / "ocrcheck"
    found = set()
    for model in ("ara",):
        result = ocrwords.read_words(page, settings, cache, identity=identity, model=model, psm=3)
        if result.get("error"):
            raise SystemExit(f"OCR failed on page {page.number + 1}: {result['error']}")
        for w in result["words"]:
            found.update(norm(t) for t in TOKEN.findall(w["text"]))
    return found


def find_fixes(folder: Path) -> list[dict]:
    data, md = load(folder)
    settings = booktools.ocr_ready()
    if not settings:
        raise SystemExit("Tesseract with Arabic models was not found (run steps/1-check-tools.py)")
    pdf = pymupdf.open(source_pdf(data))
    sha = data["document"]["source"]["sha256"]
    fixes = []
    for entry in data["pages"]:
        number = entry["pdf_page"]
        text = MARKERS.sub(" ", page_text(data, md, number))
        words = {norm(t) for t in TOKEN.findall(text)}
        ocr = ocr_tokens(pdf[number - 1], settings, f"{sha}:{number}")
        for word in sorted(words):
            if word in ocr:
                continue
            for kind, variants in (("swapped «را»", swaps(word)), ("reversed number", reversed_numbers(word)),
                                   ("dropped letter", dropped_letter(word))):
                hits = sorted(v for v in variants if v in ocr and v not in words)
                if len(hits) == 1:
                    fixes.append({"page": number, "find": word, "replace": hits[0], "kind": kind})
                    break
    return fixes


NUMERIC = set("0123456789٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹./-:,")  # not brackets: RTL text draws «(» with the «)» glyph


def glyph_truth(entry: dict, gid: int) -> str | None:
    """What the embedded font itself says a glyph is: its own cmap (one character), else its glyph name
    («zero», «uni0661», «period»). Only digits and number punctuation are answered."""
    from fontTools import agl
    options = entry.get("cmap", {}).get(gid) or []
    if len(options) == 1 and options[0] in NUMERIC:
        return options[0]
    name = entry.get("names", {}).get(gid, "")
    char = agl.toUnicode(name) if name and not name.startswith(("glyph", "cid", ".")) else ""
    return char if len(char) == 1 and char in NUMERIC else None


def embedded_fonts(pdf_path: Path) -> list[dict]:
    """Every embedded TrueType font program in the PDF: its PDF name, glyph names and Unicode cmap. Word
    can embed several programs under one name (one per page group): all of them are read."""
    from io import BytesIO
    from fontTools.ttLib import TTFont, TTLibError
    doc, done, fonts = pymupdf.open(pdf_path), set(), []
    for page in doc:
        for xref, _ext, kind, name, *_ in page.get_fonts(full=True):
            if xref in done:
                continue
            done.add(xref)
            data = doc.extract_font(xref)[3]
            if not data:
                continue
            try:
                font = TTFont(BytesIO(data))
            except (TTLibError, ValueError, AssertionError):
                continue
            order = font.getGlyphOrder()
            cmap = {}
            for table in font["cmap"].tables if "cmap" in font else []:
                if table.isUnicode():
                    for cp, glyph in table.cmap.items():
                        cmap.setdefault(order.index(glyph), [])
                        if chr(cp) not in cmap[order.index(glyph)]:
                            cmap[order.index(glyph)].append(chr(cp))
            fonts.append({"font_name": name, "type0": kind == "Type0", "names": dict(enumerate(order)), "cmap": cmap})
    # where two resources share a name, the converter calls the Type0 one «<name>#type0»
    kinds = collections.defaultdict(set)
    for page in doc:
        for _xref, _ext, kind, name, *_ in page.get_fonts(full=True):
            kinds[name].add(kind == "Type0")
    for entry in fonts:
        if entry["type0"] and len(kinds[entry["font_name"]]) > 1:
            entry["font_name"] += "#type0"
    return fonts


def digit_glyphs(pdf_path: Path) -> list[dict]:
    """Digit glyphs (and the «. / -» between digits) that the text layer gives, in any use, as another
    character than the embedded font says the glyph is (its cmap or its glyph name). Word exports can map
    one glyph to several codes, so every use is looked at; fonts are told apart by their full PDF name."""
    import collections
    import primaryreader
    read = primaryreader.read_pdf(pdf_path)
    truth = collections.defaultdict(set)
    for entry in embedded_fonts(pdf_path):
        for gid in entry["names"]:
            value = glyph_truth(entry, gid)
            if value:
                truth[(entry["font_name"], gid)].add(value)
    seen = collections.defaultdict(collections.Counter)
    first = {}
    for page in read["pages"]:
        for line in page["lines"]:
            for g in line.get("glyphs", []):
                if g["text"] and all(c in NUMERIC for c in g["text"]):
                    key = (g.get("font_identity") or g["font"], g["gid"])
                    seen[key][g["text"]] += 1
                    first.setdefault(key, page["number"])
    found = []
    for key, texts in seen.items():
        values = truth.get(key, set())
        if len(values) != 1 or set(texts) == values:
            continue
        digit = next(iter(values))
        was = ", ".join(f"«{d}» ×{n}" for d, n in texts.most_common())
        found.append({"font": key[0], "gid": key[1], "text": digit, "native": digit, "was": was, "page": first[key]})
    return sorted(found, key=lambda g: (g["font"], g["gid"]))


def q(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def cmd_scan(args) -> int:
    folder = Path(args.book) if Path(args.book).is_absolute() else ROOT / args.book
    data, _ = load(folder)
    for g in digit_glyphs(source_pdf(data)):
        print(f"glyph  {g['font']} gid {g['gid']}: text layer {g['was']}, embedded font «{g['text']}» (first on p. {g['page']})")
    fixes = find_fixes(folder)
    for f in fixes:
        print(f"p. {f['page']:>3}  {f['kind']:16}  {f['find']}  →  {f['replace']}")
    print(f"{len(fixes)} fix(es)")
    return 0


def cmd_write(args) -> int:
    folder = Path(args.book) if Path(args.book).is_absolute() else ROOT / args.book
    data, _ = load(folder)
    fixes = find_fixes(folder)
    glyphs = digit_glyphs(source_pdf(data))
    source = data["document"]["source"]
    slug = re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-")[:60]
    out = ROOT / "config" / "corrections" / f"{slug}-ocrcheck.yaml"
    lines = [f"# «{data['document'].get('title', folder.name)}»: words fixed by cross-checking OCR of the page images",
             "# (scripts/ocrcheck.py): the book's word is not on the page, its repaired form is.", "",
             f"source_sha256: {source['sha256']}", f"source_file: {q(source['file_name'])}"]
    if glyphs:
        lines.append("glyphs:")
        for g in glyphs:
            lines += [f"- font: {q(g['font'])}", f"  gid: {g['gid']}", f"  text: {q(g['native'])}",
                      f"  basis: {q(f'ToUnicode gives «{g['was']}», the embedded font says «{g['text']}» (first use p. {g['page']})')}"]
    lines.append("corrections:")
    for f in fixes:
        what = {"swapped «را»": "Word drew «ر» and «ا» overlapped, so the text read «ار»",
                "reversed number": "the number's digits came out in reverse order"}[f["kind"]]
        basis = f"{what}; OCR of the page image reads «{f['replace']}» and not «{f['find']}»"
        if f["kind"] == "reversed number":  # digits may touch letters («المادة74»): match the digit run alone
            lines += [f"- page: {f['page']}", f"  find: {q(rf'(?<![0-9]){f['find']}(?![0-9])')}",
                      f"  replace: {q(f['replace'])}", "  regex: true", f"  basis: {q(basis)}"]
        else:
            lines += [f"- page: {f['page']}", f"  find: {q(f['find'])}", f"  replace: {q(f['replace'])}",
                      "  whole_word: true", f"  basis: {q(basis)}"]
    if not fixes:
        lines[-1] = "corrections: []"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{folder.name}: {len(fixes)} correction(s) → {out.relative_to(ROOT)}")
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
