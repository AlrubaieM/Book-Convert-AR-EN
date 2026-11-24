# /// script
# requires-python = ">=3.12"
# dependencies = ["pypandoc-binary==1.17", "markdown-it-py==4.2.0"]
# ///
"""Run the project's unchanged convert-text.py package(), redirecting only its output root.

convert-text.py always writes to <project>/output/<title> and has no --output option, so this
wrapper loads the module, points ROOT at a temporary folder, and moves the finished bundle.
Usage: run_convert_text.py <project> <source> <title> <destination-parent> [maxims]
"""

import importlib.util
import re
import shutil
import sys
import tempfile
from pathlib import Path

PATTERNS = {"maxims": "القاعدة [^:]+:"}  # "القاعدة [^:]+:"


def main() -> int:
    project = Path(sys.argv[1]).resolve()
    source = Path(sys.argv[2]).resolve()
    title = sys.argv[3]
    destination_parent = Path(sys.argv[4]).resolve()
    key = sys.argv[5] if len(sys.argv) > 5 else None
    spec = importlib.util.spec_from_file_location("convert_text", project / "scripts" / "convert-text.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    destination_parent.mkdir(parents=True, exist_ok=True)
    final = destination_parent / title
    if final.exists():
        print(f"Refusing to overwrite {final}", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix=".ct-root-", dir=destination_parent) as temp:
        module.ROOT = Path(temp)
        pattern = re.compile(PATTERNS[key]) if key else None
        book = module.package(source, title, pattern)
        shutil.move(str(book.parent), str(final))
    print(final / book.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
