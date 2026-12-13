# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml==6.0.3"]
# ///
"""Turn full page transcriptions (JSON) into a book's correction file, replacing those pages' text.

    uv run --script scripts/transcribe-merge.py r2-book.json [r2-other.json ...]

Each JSON is {"book": "<Title>", "pages": [{"page": N, "lines": [{"text": "...", "heading": null|2..5}],
"note": "..."}]}: a page typed word for word from its page image (used when the converted text of a page
is too scrambled for find/replace fixes: mind maps, forms, tables with lost cells). For every book this
writes config/corrections/<slug>-transcribed.yaml with one `supplied` entry (replace_page) per page and a
`headings` entry for each line marked as a heading, and removes the now superseded page-check entries
for those pages from <slug>-pagecheck.yaml. The text is marked ⟦TRANSCRIBED⟧ in the book. Run step 6
afterwards.
"""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def q(text) -> str:
    return "'" + str(text).replace("'", "''") + "'"


HARAKAT = re.compile("[\u064B-\u0652\u0670\u06D6-\u06ED]")


def plain_verses(text: str) -> str:
    """Quran verses typed from the page are kept as letters only (the vault's rule for ⟦TRANSCRIBED⟧ verses):
    harakat read off Uthmani script are not reliable enough to quote."""
    return re.sub(r"﴿[^﴾]*﴾", lambda m: HARAKAT.sub("", m.group(0)), text)


def main(argv: list[str]) -> int:
    books: dict[str, list[dict]] = {}
    for name in argv:
        data = json.loads(Path(name).read_text(encoding="utf-8"))
        books.setdefault(data["book"].replace("output/", "").strip("/"), []).extend(data.get("pages", []))
    for title, pages in books.items():
        structure = json.loads((ROOT / "output" / title / "structure.json").read_text(encoding="utf-8"))
        source = structure["document"]["source"]
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
        done = {p["page"] for p in pages if any(l.get("text", "").strip() for l in p["lines"])}
        lines = [f"# «{structure['document'].get('title', title)}»: pages typed word for word from the page images, where",
                 "# the converted text could not be fixed by find/replace (scripts/transcribe-merge.py).", "",
                 f"source_sha256: {source['sha256']}", f"source_file: {q(source['file_name'])}", "supplied:"]
        heads = []
        for page in sorted(pages, key=lambda p: p["page"]):
            texts = [plain_verses(l["text"].strip()) for l in page["lines"] if l.get("text", "").strip()]
            if not texts:
                continue
            note = f": {page['note']}" if page.get("note") else ""
            lines += [f"- page: {page['page']}", "  replace_page: true", "  lines:"]
            lines += [f"  - {q(t)}" for t in texts]
            lines += [f"  basis: {q('typed word for word from the page image' + note)}"]
            for l in page["lines"]:
                if l.get("heading") and l.get("text", "").strip():
                    heads += [f"- page: {page['page']}", f"  text: {q(l['text'].strip()[:40])}", "  role: heading",
                              f"  level: {int(l['heading'])}", "  basis: 'a heading on the page image'"]
        lines += ["headings:" + ("" if heads else " []")] + heads
        out = ROOT / "config" / "corrections" / f"{slug}-transcribed.yaml"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        check = ROOT / "config" / "corrections" / f"{slug}-pagecheck.yaml"
        removed = 0
        if check.is_file():
            data = yaml.safe_load(check.read_text(encoding="utf-8")) or {}
            text = check.read_text(encoding="utf-8")
            blocks = re.split(r"(?m)^(?=- page: |[a-z_]+:)", text)
            kept = []
            for block in blocks:
                m = re.match(r"- page: (\d+)", block)
                if m and int(m.group(1)) in done:
                    removed += 1
                    continue
                kept.append(block)
            new = "".join(kept)
            new = re.sub(r"(?m)^corrections:\n(?=checked_pages:|\Z)", "corrections: []\n", new)
            new = re.sub(r"(?m)^checked_pages:\n?\Z", "checked_pages: []\n", new)
            check.write_text(new, encoding="utf-8", newline="\n")
            yaml.safe_load(check.read_text(encoding="utf-8"))
        print(f"{title}: {len(done)} page(s) → {out.relative_to(ROOT)}; {removed} superseded page-check entries removed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
