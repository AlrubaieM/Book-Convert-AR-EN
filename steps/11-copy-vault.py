# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Step 11: copy the vault (output/) into your law project folder, as an exact, clean mirror.

    uv run steps/11-copy-vault.py "<vault folder>"          # copy or update the vault there
    uv run steps/11-copy-vault.py "<vault folder>" --dry-run

The vault is the project's output/ folder: the books (<Title>/<Title>.md + structure.json, README.md,
parts/), catalog.json, index.json, chunks.jsonl, vault.db, vault.py, vault_mcp.py, START-HERE.md, AGENTS.md,
CLAUDE.md, AI-INSTRUCTIONS.md, CASE-ANALYSIS.md, INDEX.md, llms.txt and VAULT-GUIDE.pdf. This step
copies it to TARGET so that TARGET holds exactly the vault and nothing else (files the vault no
longer has are removed), then runs the vault's own check there, refreshes the supporting guides
(PLUG-IN-GUIDE.pdf/.md, PLUG-IN-AI.md, a Claude Desktop config snippet with a placeholder path) in a
`guides` folder next to TARGET, and prints the settings to plug it into an AI app (MCP) by hand.
It never plugs anything in. Run it again after adding or fixing a book.

Safety: TARGET must be empty, new, or an earlier copy of the vault (it has catalog.json and
vault.py); any other folder is refused, so nothing of yours is ever deleted. TARGET may not be inside
the project or the vault.
"""

import argparse
import filecmp
import json
import os
import shutil
import subprocess
from pathlib import Path

import _common as c


def plan(source: Path, target: Path) -> tuple[list[Path], list[Path]]:
    """(files to copy, files to remove), as paths relative to the vault."""
    wanted = {p.relative_to(source) for p in source.rglob("*") if p.is_file()}
    present = {p.relative_to(target) for p in target.rglob("*") if p.is_file()} if target.is_dir() else set()
    copy = sorted(rel for rel in wanted
                  if not (target / rel).is_file() or not filecmp.cmp(source / rel, target / rel, shallow=False))
    remove = sorted(present - wanted)
    return copy, remove


def mcp_settings(target: Path) -> str:
    uv = shutil.which("uv") or "uv"
    server = str(target / "vault_mcp.py")
    desktop = {"mcpServers": {"law-vault": {"command": uv, "args": ["run", "--script", server]}}}
    return (f"Claude Desktop ({Path(os.environ.get('APPDATA', '~')) / 'Claude' / 'claude_desktop_config.json'}):\n"
            + json.dumps(desktop, indent=2) + "\n\n"
            + f"Claude Code:  claude mcp add law-vault -- \"{uv}\" run --script \"{server}\"\n"
            + f"Other MCP apps (Cursor, VS Code, …): command \"{uv}\", arguments run --script \"{server}\"\n"
            + f"File access only (Filesystem MCP): allow the folder {target}")


def main(argv=None) -> int:
    c.setup_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", type=Path, help="the vault folder in your law project, e.g. <your law project>/law-books-vault")
    parser.add_argument("-o", "--output", type=Path, default=c.OUTPUT, help="the vault to copy (default: output/)")
    parser.add_argument("--dry-run", action="store_true", help="show what would change; copy nothing")
    parser.add_argument("--no-guides", action="store_true",
                        help="do not refresh the supporting guides in a `guides` folder next to the vault")
    args = parser.parse_args(argv)
    source, target = args.output.resolve(), args.target.resolve()
    if not str(args.target).strip() or str(args.target) == ".":
        print("give the target folder (your law project's vault folder)")
        return 1
    if not (source / "catalog.json").is_file() or not (source / "vault.py").is_file():
        print(f"no vault in {source}: build it first (uv run steps/7-build-vault.py)")
        return 1
    if target == source or c.ROOT in (target, *target.parents) or source in target.parents:
        print(f"refusing {target}: the copy must be outside the project and the vault")
        return 1
    if target.is_dir() and any(target.iterdir()) and not ((target / "catalog.json").is_file() and (target / "vault.py").is_file()):
        print(f"refusing {target}: it is not empty and is not a copy of the vault (nothing was changed)")
        return 1
    copy, remove = plan(source, target)
    c.heading(f"11 copy the vault → {target}")
    print(f"  {len(copy)} file(s) to copy, {len(remove)} old file(s) to remove")
    if args.dry_run:
        for rel in copy[:20]:
            print(f"    copy   {rel}")
        for rel in remove[:20]:
            print(f"    remove {rel}")
        return 0
    for rel in remove:
        (target / rel).unlink()
    for folder in sorted((p for p in target.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True) \
            if target.is_dir() else []:
        if not any(folder.iterdir()):
            folder.rmdir()
    for rel in copy:
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / rel, target / rel)
    check = subprocess.run([c.uv(), "run", "--script", str(target / "vault.py"), "--vault", str(target), "check"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("  " + (check.stdout.strip() or check.stderr.strip()))
    if check.returncode:
        return 1
    if not args.no_guides:
        guides = copy_guides(target.parent / "guides")
        print(f"  supporting guides (outside the vault): {guides}")
    c.heading("plug it into an AI app (by hand; nothing was plugged in)")
    print(mcp_settings(target))
    print("\nThe full guide: guides/PLUG-IN-GUIDE.pdf (people) and guides/PLUG-IN-AI.md (give it to the AI).")
    return 0


GUIDES = ("PLUG-IN-GUIDE.pdf", "PLUG-IN-GUIDE.md", "PLUG-IN-AI.md")
SNIPPET = {"mcpServers": {"law-vault": {"command": "uv",
                                        "args": ["run", "--script", "<full path to the vault folder>\\vault_mcp.py"]}}}


def copy_guides(folder: Path) -> Path:
    """The supporting files for people, next to the vault (never inside it): the plug-in guides and a
    Claude Desktop config snippet with a placeholder path. Only these files are written."""
    folder.mkdir(exist_ok=True)
    for name in GUIDES:
        shutil.copy2(c.ROOT / "plug-in" / name, folder / name)
    (folder / "claude_desktop_config-snippet.json").write_text(json.dumps(SNIPPET, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    raise SystemExit(main())
