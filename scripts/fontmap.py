# /// script
# requires-python = ">=3.12"
# dependencies = ["pymupdf==1.28.2"]
# ///
"""Decode a PDF whose Arabic text layer is a legacy cipher (old DTP fonts: every glyph code stands for a
letter form, so the text layer reads «@LôìÇ†Ûbi» and the book was read by OCR).

    uv run --script scripts/fontmap.py learn  BOOK.pdf map.json [--fonts REGEX] [--pages 1-40]
    uv run --script scripts/fontmap.py sheet  BOOK.pdf FONT GID,GID,... sheet.png
    uv run --script scripts/fontmap.py write  BOOK.pdf map.json overrides.json config/corrections/<book>.yaml [extra.yaml]

learn   renders every page (300 dpi), reads it with Tesseract (best Arabic model) and aligns each word's
        glyphs with the OCR letters, so every glyph id of the cipher fonts gets its most likely reading
        (with the number of observations and how many agree).
sheet   makes a contact sheet: three page crops per glyph id, the glyph boxed in red, to check a reading
        by eye (digits, punctuation, marks, ligatures and every reading with low agreement).
write   writes the book's correction file with one `glyphs` entry per glyph: the learned reading, or the
        checked reading from overrides.json ({font: {gid: text}}; {"*": text, "*basis": why} maps every
        glyph of a font, e.g. "" to drop a running header or a Quran-page font; {"skip": true} leaves a font
        whose text layer is right alone). An empty reading drops the
        glyph. extra.yaml (optional) is copied under `corrections:` (e.g. Quran verses typed from the page
        images). Then convert the book again (steps/6-apply-corrections.py).
splits  after a trial conversion: corrections for words the reader split before their last letters
        («تعا لى»), checked against a reference reading of the book (its earlier OCR text).

Check the result against the page images before trusting it: the learned readings are only as good
as the OCR they were aligned with.
"""

import argparse
import json
import math
import re
import shutil
import subprocess
import tempfile
import unicodedata as ud
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

DPI = 300
MARKS = set(chr(c) for c in range(0x064B, 0x0653)) | {"\u0670"}


def tesseract() -> tuple[str, str]:
    exe = shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    root = Path(exe).parent / "tessdata"
    data = root / "best" if (root / "best" / "ara.traineddata").is_file() else root
    return exe, str(data)


def page_glyphs(page, fonts_re):
    out = []
    for span in page.get_texttrace():
        font = span.get("font", "")
        if not fonts_re.search(font):
            continue
        for code, gid, origin, box in span.get("chars", ()):
            if gid is not None and gid >= 0:
                out.append({"font": font, "gid": gid, "cx": (box[0] + box[2]) / 2, "cy": (box[1] + box[3]) / 2})
    return out


def ocr_words(page, workdir):
    exe, data = tesseract()
    img = Path(workdir) / f"p{page.number + 1}.png"
    page.get_pixmap(dpi=DPI).save(img)
    res = subprocess.run([exe, str(img), "stdout", "-l", "ara", "--tessdata-dir", data, "--psm", "6", "tsv"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    words, scale = [], 72 / DPI
    for line in res.stdout.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) < 12 or parts[0] != "5":
            continue
        text = ud.normalize("NFC", parts[11].strip()).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
        if not text or float(parts[10]) < 50:
            continue
        x, y, w, h = (int(v) * scale for v in parts[6:10])
        words.append({"text": text.replace("ـ", ""), "x0": x, "y0": y, "x1": x + w, "y1": y + h})
    return words


def align(glyphs, target, model, alpha=0.1, K=400):
    """Monotone alignment: each glyph emits '' or 1-2 characters of the OCR word."""
    n, m = len(glyphs), len(target)
    best = [[-1e18] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    best[0][0] = 0.0
    for i in range(n):
        counts = model.get(glyphs[i], {})
        total = sum(counts.values())
        for j in range(m + 1):
            if best[i][j] <= -1e17:
                continue
            for k in (0, 1, 2):
                if j + k > m:
                    break
                s = "".join(target[j:j + k])
                p = (counts.get(s, 0) + alpha * (0.2 if k != 1 else 1.0)) / (total + alpha * K)
                score = best[i][j] + math.log(p)
                if score > best[i + 1][j + k]:
                    best[i + 1][j + k], back[i + 1][j + k] = score, (j, s)
    if best[n][m] <= -1e17:
        return None
    out, j = [], m
    for i in range(n, 0, -1):
        j, s = back[i][j]
        out.append(s)
    return out[::-1]


def learn(args):
    doc = pymupdf.open(args.pdf)
    fonts_re = re.compile(args.fonts)
    a, b = (map(int, args.pages.split("-")) if args.pages else (1, len(doc)))
    pairs, inside, outside = [], Counter(), Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for pno in range(a - 1, min(b, len(doc))):
            page = doc[pno]
            gl = page_glyphs(page, fonts_re)
            if not gl:
                continue
            used = set()
            for w in ocr_words(page, tmp):
                inner = [g for g in gl if w["x0"] - 1 <= g["cx"] <= w["x1"] + 1 and w["y0"] - 2 <= g["cy"] <= w["y1"] + 2]
                if inner:
                    used.update(id(g) for g in inner)
                    inner.sort(key=lambda g: -g["cx"])  # right to left
                    pairs.append(([(g["font"], g["gid"]) for g in inner], list(w["text"])))
            for g in gl:
                (inside if id(g) in used else outside)[(g["font"], g["gid"])] += 1
            print(f"page {pno + 1}: {len(gl)} glyphs", flush=True)
    model = defaultdict(Counter)
    for gs, t in pairs:
        letters = [c for c in t if c not in MARKS]
        if len(gs) == len(letters):
            for g, c in zip(gs, letters):
                model[g][c] += 1
    for it in range(6):
        new = defaultdict(Counter)
        for gs, t in pairs:
            em = align(gs, t, model)
            if em is not None:
                for g, s in zip(gs, em):
                    new[g][s] += 1
        model = new
        print(f"alignment round {it + 1} done", flush=True)
    result = defaultdict(dict)
    for key in set(model) | set(outside):
        font, gid = key
        counts, out_n, in_n = model.get(key, Counter()), outside[key], inside[key]
        if out_n >= 20 and out_n > 4 * in_n:
            result[font][str(gid)] = [" ", out_n, round(out_n / max(1, out_n + in_n), 2)]
        elif counts:
            reading, c = counts.most_common(1)[0]
            total = sum(counts.values())
            result[font][str(gid)] = [reading, total, round(c / total, 2), dict(counts.most_common(3))]
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("glyph readings per font:", {f: len(v) for f, v in result.items()})


def sheet(args):
    doc = pymupdf.open(args.pdf)
    gids = [int(g) for g in args.gids.split(",")]
    found = {g: [] for g in gids}
    for page in doc:
        if all(len(v) >= 3 for v in found.values()):
            break
        for span in page.get_texttrace():
            if span.get("font") == args.font:
                for code, gid, origin, box in span["chars"]:
                    if gid in found and len(found[gid]) < 3:
                        found[gid].append((page.number, pymupdf.Rect(box)))
    out = pymupdf.open()
    rowh = 70
    canvas = out.new_page(width=900, height=rowh * len(gids) + 20)
    y = 10
    for g in gids:
        canvas.insert_text((5, y + 35), str(g), fontsize=14)
        x = 60
        for pno, r in found[g]:
            clip = pymupdf.Rect(r.x0 - 40, r.y0 - 6, r.x1 + 40, r.y1 + 6)
            pix = doc[pno].get_pixmap(dpi=200, clip=clip)
            w, h = min(260, pix.width * 0.5), min(rowh - 6, pix.height * 0.5)
            canvas.insert_image(pymupdf.Rect(x, y, x + w, y + h), pixmap=pix)
            sx, sy = w / clip.width, h / clip.height
            canvas.draw_rect(pymupdf.Rect(x + (r.x0 - clip.x0) * sx, y + (r.y0 - clip.y0) * sy,
                                          x + (r.x1 - clip.x0) * sx, y + (r.y1 - clip.y0) * sy), color=(1, 0, 0), width=0.8)
            x += w + 15
        y += rowh
    out[0].get_pixmap(dpi=110).save(args.png)
    print("saved", args.png)


def write(args):
    from hashlib import sha256

    learned = json.loads(Path(args.map).read_text(encoding="utf-8"))
    overrides = json.loads(Path(args.overrides).read_text(encoding="utf-8"))
    doc = pymupdf.open(args.pdf)
    uses = defaultdict(Counter)
    for page in doc:
        for span in page.get_texttrace():
            for c in span.get("chars", ()):
                uses[span["font"]][c[1]] += 1
    q = lambda s: "'" + s.replace("'", "''") + "'"  # noqa: E731
    name = Path(args.pdf).name
    lines = [f"# «{name}»: the text layer is a legacy cipher, so the book was read by OCR. These glyph readings",
             "# decode it (scripts/fontmap.py): learned by aligning the glyphs with Tesseract words on the page images,",
             "# and the digits, punctuation, marks, ligatures and rare glyphs checked on page-crop contact sheets.",
             "# An empty reading drops the glyph (kashida filler, running header, ornament, Quran-page font).", "",
             f"source_sha256: {sha256(Path(args.pdf).read_bytes()).hexdigest()}", f"source_file: {q(name)}", "glyphs:"]
    count = 0
    for font in sorted(uses):
        fo, lm = overrides.get(font, {}), learned.get(font, {})
        if (not fo and not lm) or fo.get("skip"):
            continue  # {"skip": true}: the font's own text layer is right (Latin text, real digits)
        for gid in sorted(uses[font]):
            n = uses[font][gid]
            if "*" in fo:
                text, basis = fo["*"], f"every glyph of {font}: {fo.get('*basis', 'checked on the page images')}"
            elif str(gid) in fo:
                text, basis = fo[str(gid)], f"read on a contact sheet of page crops ({n} uses)"
            elif str(gid) in lm:
                v = lm[str(gid)]
                text = v[0]
                basis = (f"word space between the OCR words ({v[1]} of {n} uses)" if text == " " else
                         f"aligned with Tesseract words: {v[1]} observations, {int(v[2] * 100)}% agree ({n} uses)")
            else:
                continue
            lines += [f"- font: {q(font)}", f"  gid: {gid}", f"  text: {q(text)}", f"  basis: {q(basis)}"]
            count += 1
    extra = Path(args.extra).read_text(encoding="utf-8").rstrip() if args.extra else ""
    lines += ["headings: []", "paragraphs: []", "supplied: []", "corrections:" + ("" if extra else " []")]
    lines += [extra] if extra else []
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{count} glyph readings → {args.out}")


def _norm(word: str) -> str:
    word = re.sub("[\u064b-\u0652\u0670ـ]", "", word)
    return word.translate(str.maketrans("أإآٱى", "اااا\u064a"))


def splits(args):
    """Words the reader split before their last letters («تعا لى», «المظا لم», «النظا م»): a pair «X Y»
    (Y one or two letters) is joined when «XY» is a word of the reference text (the book's earlier OCR
    reading) and «X» alone is not. Writes page-scoped corrections for the book's correction file."""
    ref = Counter(_norm(w) for w in re.findall(r"[\u0621-\u064a\u064b-\u0652ـ]+", Path(args.reference).read_text(encoding="utf-8")))
    text = Path(args.markdown).read_text(encoding="utf-8")
    anchors = [(m.start(), int(m.group(1))) for m in re.finditer(r'id="page-(\d+)"', text)]
    found = Counter()
    word = r"[\u0621-\u064a][\u0621-\u064a\u064b-\u0652ـ]*"
    for m in re.finditer(rf"(?<![\u0621-\u064a\u064b-\u0652ـ])({word}) ([\u0621-\u064a][\u064b-\u0652]*(?:[\u0621-\u064a][\u064b-\u0652]*)?)(?![\u0621-\u064a\u064b-\u0652ـ])", text):
        x, y = m.group(1), m.group(2)
        joined, left = _norm(x + y), _norm(x)
        if ref[joined] and not ref[left] and len(_norm(y)) <= 2:
            page = max([p for s, p in anchors if s <= m.start()] or [0])
            found[(page, x, y)] += 1
    q = lambda s: "'" + s.replace("'", "''") + "'"  # noqa: E731
    lines = []
    for (page, x, y), n in sorted(found.items()):
        fx = x.replace("ـ", "")
        lines += [f"- page: {page}", f"  find: {q(fx + ' ' + y)}", f"  replace: {q(fx + y)}",
                  f"  basis: {q(f'a word split before its last letters; «{_norm(x + y)}» is one word in the book ({n} on this page)')}"]
    Path(args.out).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
    print(f"{len(found)} split words on {len({k[0] for k in found})} pages → {args.out}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("learn", help="learn glyph readings from OCR")
    p.add_argument("pdf")
    p.add_argument("out")
    p.add_argument("--fonts", default=".", help="regular expression on the font names to learn (default: all)")
    p.add_argument("--pages", default="", help="a page range such as 1-40 (default: all)")
    p.set_defaults(run=learn)
    p = sub.add_parser("sheet", help="contact sheet of page crops for some glyph ids")
    p.add_argument("pdf")
    p.add_argument("font")
    p.add_argument("gids")
    p.add_argument("png")
    p.set_defaults(run=sheet)
    p = sub.add_parser("write", help="write the book's correction file")
    p.add_argument("pdf")
    p.add_argument("map")
    p.add_argument("overrides")
    p.add_argument("out")
    p.add_argument("extra", nargs="?")
    p.set_defaults(run=write)
    p = sub.add_parser("splits", help="corrections for words split before their last letters")
    p.add_argument("markdown", help="the decoded book (.md)")
    p.add_argument("reference", help="a reference reading of the same book (e.g. its earlier OCR .md)")
    p.add_argument("out", help="YAML corrections to copy into the book's correction file")
    p.set_defaults(run=splits)
    args = parser.parse_args(argv)
    args.run(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
