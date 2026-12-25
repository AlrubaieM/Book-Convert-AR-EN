# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 12: make (or refresh) a ready workspace for the vault in another folder, for example next to
your law projects: the vault, its upload packs, and guides with that folder's real paths filled in.

    uv run steps/12-make-workspace.py "<workspace folder>"
    uv run steps/12-make-workspace.py "<workspace folder>" --mcp       # also start its MCP server once
    uv run steps/12-make-workspace.py "<workspace folder>" --dry-run

What it writes there, and nothing else:

    START-HERE.md, START-HERE.pdf   how strong the source is, how to quote it, what is here, the path to
                                    connect, and the settings to add on the AI side (paths filled in)
    law-books-vault/                the vault: an exact mirror of output/, checked (step 11)
    Upload-packs/                   the books as upload files for chat projects (step 10)
    HOWTOUSE/                       README.md, AI-instructions-without-embeddings.md,
                                    AI-instructions-with-embeddings.md, Manual-steps-without-embeddings.pdf,
                                    Manual-steps-with-embeddings.pdf

The guides come from the templates in plug-in/workspace/ ({{NAME}} placeholders), and every JSON and
TOML setting in them is parsed after filling, so it can be pasted as it is. It never plugs anything
in: it writes no app setting, .mcp.json or .claude folder. Run it again after the vault changes, or
with the new folder after moving the workspace.

Safety: the folder must be empty, new, or a workspace made before (it holds law-books-vault/catalog.json);
any other folder is refused, and it may not be inside the project. Files of your own at the top of the
workspace are left alone.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
import subprocess
import tempfile
import tomllib

import _common as c

TEMPLATES = c.ROOT / "plug-in" / "workspace"
VAULT_NAME = "law-books-vault"
PACKS_NAME = "Upload-packs"
GUIDES = "HOWTOUSE"
# placeholder → template fragment, the same text in every guide that uses it
FRAGMENTS = {"SOURCE_AND_QUOTING": "_source-and-quoting.md", "RULES": "_rules.md"}
# template → (Markdown file kept in the workspace, PDF rendered from it); None = not written
DOCS = {
    "START-HERE.md": ("START-HERE.md", "START-HERE.pdf"),
    "HOWTOUSE-README.md": (f"{GUIDES}/README.md", None),
    "AI-instructions-without-embeddings.md": (f"{GUIDES}/AI-instructions-without-embeddings.md", None),
    "AI-instructions-with-embeddings.md": (f"{GUIDES}/AI-instructions-with-embeddings.md", None),
    "Manual-steps-without-embeddings.md": (None, f"{GUIDES}/Manual-steps-without-embeddings.pdf"),
    "Manual-steps-with-embeddings.md": (None, f"{GUIDES}/Manual-steps-with-embeddings.pdf"),
}
PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")
SETTING = re.compile(r"^[ \t]*```(json|toml)[ \t]*\n(.*?)^[ \t]*```", re.M | re.S)
EXAMPLE_WORDS = "الضرر المعنوي"  # the guides' example citation: the first sure passage with these words


def inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def refusal(target: Path, source: Path) -> str | None:
    """Why TARGET may not be used as the workspace, or None."""
    if inside(target, c.ROOT) or inside(target, source) or inside(source, target):
        return f"refusing {target}: the workspace must be outside the project and the vault"
    if target.exists() and not target.is_dir():
        return f"refusing {target}: it is a file"
    if target.is_dir() and any(target.iterdir()) and not (target / VAULT_NAME / "catalog.json").is_file():
        return f"refusing {target}: it is not empty and holds no copy of the vault (nothing was changed)"
    return None


def rule_path(path: str | Path) -> str:
    """An absolute path as Claude Code permission rules write it: //c/Users/… on Windows."""
    win = PureWindowsPath(str(path))
    if len(win.drive) == 2 and win.drive[1] == ":":
        return "//" + win.drive[0].lower() + "/" + "/".join(win.parts[1:])
    return "/" + Path(path).as_posix()


def json_inner(text: str) -> str:
    """TEXT as it goes between the quotes of a JSON string."""
    return json.dumps(text, ensure_ascii=False)[1:-1]


def toml_string(text: str) -> str:
    """TEXT as a TOML string: literal ('…', backslashes kept) when it can be, else basic with escapes."""
    return f"'{text}'" if "'" not in text and "\n" not in text else json.dumps(text, ensure_ascii=False)


def server_name(folder: Path) -> str:
    """The MCP server's name in the settings: the workspace folder's name, in lowercase and dashes."""
    return re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-") or VAULT_NAME


def vault_facts(vault: Path) -> dict[str, str]:
    """Books, passages and a real example citation, from the vault's vault.db (opened read-only)."""
    db = sqlite3.connect(f"{(vault / 'vault.db').as_uri()}?mode=ro", uri=True)
    try:
        books = db.execute("SELECT count(*) FROM books").fetchone()[0]
        passages = db.execute("SELECT count(*) FROM passages").fetchone()[0]
        row = (db.execute("SELECT p.citation FROM passages p JOIN books b USING (book_id) "
                          "WHERE p.uncertain = 0 AND p.norm LIKE ? ORDER BY b.folder, p.first_line LIMIT 1",
                          (f"%{EXAMPLE_WORDS}%",)).fetchone()
               or db.execute("SELECT citation FROM passages WHERE uncertain = 0 ORDER BY passage_id LIMIT 1").fetchone())
    finally:
        db.close()
    return {"BOOKS": str(books), "PASSAGES": f"{passages:,}", "EXAMPLE_CITATION": row[0] if row else ""}


def values(workspace: Path, server: str, facts: dict[str, str]) -> dict[str, str]:
    """Every placeholder's text, for this workspace."""
    vault = workspace / VAULT_NAME
    found = shutil.which("uv")
    uv = str(Path(found).resolve()) if found else "uv"
    mcp, py = vault / "vault_mcp.py", vault / "vault.py"
    return {**facts, "WORKSPACE": str(workspace), "VAULT_NAME": VAULT_NAME, "PACKS_NAME": PACKS_NAME,
            "VAULT": str(vault), "VAULT_FWD": vault.as_posix(), "VAULT_RULE": rule_path(vault) + "/**",
            "VAULT_DB": str(vault / "vault.db"), "CHUNKS": str(vault / "chunks.jsonl"),
            "VAULT_PY": str(py), "VAULT_PY_FWD": py.as_posix(),
            "MCP_PATH": str(mcp), "MCP_JSON": json_inner(str(mcp)), "MCP_TOML": toml_string(str(mcp)),
            "UV": uv, "UV_JSON": json_inner(uv), "UV_TOML": toml_string(uv), "SERVER": server}


def fill(text: str, vals: dict[str, str]) -> str:
    def one(match: re.Match) -> str:
        if match.group(1) not in vals:
            raise ValueError(f"unknown placeholder {match.group(0)}")
        return vals[match.group(1)]
    return PLACEHOLDER.sub(one, text)


def with_fragments(vals: dict[str, str], templates: Path = TEMPLATES) -> dict[str, str]:
    return {**vals, **{key: fill((templates / name).read_text(encoding="utf-8").strip(), vals)
                       for key, name in FRAGMENTS.items()}}


def check_settings(text: str, name: str) -> int:
    """Parse every ```json and ```toml block, so each setting can be pasted as it is; returns how many."""
    blocks = SETTING.findall(text)
    for kind, body in blocks:
        try:
            json.loads(body) if kind == "json" else tomllib.loads(body)
        except ValueError as error:  # JSONDecodeError and TOMLDecodeError are ValueErrors
            raise ValueError(f"{name}: a {kind} setting does not parse: {error}") from error
    return len(blocks)


def write_guides(target: Path, vals: dict[str, str], templates: Path = TEMPLATES) -> list[Path]:
    """Fill the templates and write the guides (Markdown, and PDFs through scripts/vault-guide.py)."""
    vals = with_fragments(vals, templates)
    texts = {name: fill((templates / name).read_text(encoding="utf-8"), vals) for name in DOCS}
    for name, text in texts.items():  # all checked before anything is written
        check_settings(text, name)
    written = []
    with tempfile.TemporaryDirectory() as temp:
        for name, (keep, pdf) in DOCS.items():
            md = target / keep if keep else Path(temp) / name
            md.parent.mkdir(parents=True, exist_ok=True)
            md.write_text(texts[name], encoding="utf-8", newline="\n")
            written += [md] if keep else []
            if pdf:
                (target / pdf).parent.mkdir(parents=True, exist_ok=True)
                result = c.run_script("vault-guide.py", md, target / pdf, capture=True)
                if result.returncode:
                    raise RuntimeError(f"{pdf} was not rendered: {c.last_error(result)}")
                written.append(target / pdf)
    return written


def run_step(name: str, *args) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([c.uv(), "run", "--script", str(c.ROOT / "steps" / name), *map(str, args)],
                          cwd=c.ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")


def show(result: subprocess.CompletedProcess, *, until: str | None = None) -> None:
    for line in result.stdout.splitlines():
        if until and until in line:
            break
        if line.strip() and not line.startswith("==="):
            print(line)


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workspace", type=Path, help="the workspace folder, e.g. <your law projects>/Books-Pro-Laws-Memory-Vault")
    parser.add_argument("-o", "--output", type=Path, default=c.OUTPUT, help="the vault to copy (default: output/)")
    parser.add_argument("--server", help="the MCP server's name in the settings (default: the folder's name)")
    parser.add_argument("--mcp", action="store_true", help="also start the workspace's MCP server once and call each tool")
    parser.add_argument("--dry-run", action="store_true", help="show what would change; write nothing")
    args = parser.parse_args(argv)
    if not str(args.workspace).strip() or str(args.workspace) == ".":
        print("give the workspace folder")
        return 1
    source, target = args.output.resolve(), args.workspace.resolve()
    if not (source / "catalog.json").is_file() or not (source / "vault.db").is_file():
        print(f"no vault in {source}: build it first (uv run steps/7-build-vault.py)")
        return 1
    if problem := refusal(target, source):
        print(problem)
        return 1
    server = args.server or server_name(target)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", server):
        print(f"--server {server!r}: use only letters, digits, - and _")
        return 1
    vault = target / VAULT_NAME
    c.heading(f"12 make the workspace → {target}")
    if args.dry_run:
        show(run_step("11-copy-vault.py", vault, "-o", source, "--dry-run"))
        print(f"  then: {PACKS_NAME}/ (step 10) and the guides: "
              + ", ".join(path for pair in DOCS.values() for path in pair if path))
        return 0
    copied = run_step("11-copy-vault.py", vault, "-o", source, "--no-guides")
    show(copied, until="plug it into")
    if copied.returncode:
        print(f"  the vault was not copied: {c.last_error(copied)}")
        return 1
    packs = run_step("10-export-packs.py", "-o", source, "--out", target / PACKS_NAME)
    show(packs)
    if packs.returncode:
        print(f"  the upload packs were not written: {c.last_error(packs)}")
        return 1
    try:
        written = write_guides(target, values(target, server, vault_facts(vault)))
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as error:
        print(f"  the guides were not written: {error}")
        return 1
    print(f"  guides: {', '.join(path.relative_to(target).as_posix() for path in written)}")
    if args.mcp:
        probe = run_step("_mcp_probe.py", vault / "vault_mcp.py")
        show(probe)
        if probe.returncode:
            print(f"  the MCP server failed: {c.last_error(probe)}")
            return 1
    check = subprocess.run([c.uv(), "run", "--script", str(vault / "vault.py"), "--vault", str(vault), "check"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("  " + (check.stdout.strip() or check.stderr.strip()))
    if check.returncode:
        return 1
    c.heading("ready: nothing was plugged in")
    print(f"  start at {target / 'START-HERE.md'}; connect only {vault}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
