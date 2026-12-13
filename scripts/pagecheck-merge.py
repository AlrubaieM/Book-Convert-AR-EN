# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Turn page-check results (JSON, from checking pages with scripts/pagecheck.py) into a correction file.

    uv run --script scripts/pagecheck-merge.py result.json [result2.json ...]

Each result is {"book": "<Title>", "pages": [{"page", "corrections": [{"find", "replace", "basis"}],
"checked": true|false, "note"}]}. For every book this writes config/corrections/<slug>-pagecheck.yaml
(bound to the book's source SHA-256): the corrections, page-scoped, and `checked_pages` for the pages a
checker confirmed word for word against the page image. Run step 6 afterwards.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def q(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def main(argv: list[str]) -> int:
    books: dict[str, list[dict]] = {}
    for name in argv:
        data = json.loads(Path(name).read_text(encoding="utf-8"))
        books.setdefault(data["book"].replace("output/", "").strip("/"), []).extend(data.get("pages", []))
    for title, pages in books.items():
        structure = json.loads((ROOT / "output" / title / "structure.json").read_text(encoding="utf-8"))
        source = structure["document"]["source"]
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
        out = ROOT / "config" / "corrections" / f"{slug}-pagecheck.yaml"
        lines = [f"# «{structure['document'].get('title', title)}»: pages checked word for word against the page images",
                 "# (scripts/pagecheck.py). corrections: the printed text where the converted text was wrong;",
                 "# checked_pages: pages whose text then matches the image (their OCR words are confirmed).", "",
                 f"source_sha256: {source['sha256']}", f"source_file: {q(source['file_name'])}", "corrections:"]
        n_fix = 0
        for page in sorted(pages, key=lambda p: p["page"]):
            for c in page.get("corrections", []):
                if not c.get("find"):
                    continue
                lines += [f"- page: {page['page']}", f"  find: {q(c['find'])}", f"  replace: {q(c.get('replace', ''))}",
                          f"  basis: {q(c.get('basis') or 'page image')}"]
                n_fix += 1
        if not n_fix:
            lines[-1] = "corrections: []"
        checked = [p for p in pages if p.get("checked")]
        lines += ["checked_pages:" + ("" if checked else " []")]
        for page in sorted(checked, key=lambda p: p["page"]):
            lines += [f"- page: {page['page']}", f"  basis: {q('compared word for word with the page image' + (': ' + page['note'] if page.get('note') else ''))}"]
        out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"{title}: {n_fix} corrections, {len(checked)} checked pages → {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
