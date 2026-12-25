"""steps/12-make-workspace.py: the workspace guides get real paths, and every setting in them parses."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
from tempfile import TemporaryDirectory
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "steps"))
spec = importlib.util.spec_from_file_location("makeworkspace", ROOT / "steps" / "12-make-workspace.py")
ws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ws)

FACTS = {"BOOKS": "31", "PASSAGES": "16,927",
         "EXAMPLE_CITATION": "«كتاب» (Book), PDF p. 1 (printed p. 1), [Book/Book.md: line 1]"}
FENCE = re.compile(r"^[ \t]*```(json|toml)[ \t]*\n(.*?)^[ \t]*```", re.M | re.S)


class Guides(unittest.TestCase):
    def filled(self, workspace: Path) -> tuple[dict[str, str], dict[str, str]]:
        vals = ws.with_fragments(ws.values(workspace, ws.server_name(workspace), FACTS))
        return vals, {name: ws.fill((ws.TEMPLATES / name).read_text(encoding="utf-8"), vals) for name in ws.DOCS}

    def test_every_placeholder_is_filled_and_every_setting_points_at_the_real_files(self):
        # a space, a quote and Arabic letters in the path: JSON and TOML must still hold it exactly
        workspace = Path(tempfile.gettempdir()) / "مكتبة 'قانونية' Books-Pro"
        vault = workspace / ws.VAULT_NAME
        vals, texts = self.filled(workspace)
        settings = 0
        for name, text in texts.items():
            self.assertNotIn("{{", text, name)
            for kind, body in FENCE.findall(text):
                settings += 1
                data = json.loads(body) if kind == "json" else tomllib.loads(body)
                servers = data.get("mcpServers") or data.get("mcp_servers")
                if servers:
                    entry = servers[vals["SERVER"]]
                    self.assertEqual(entry["args"], ["run", "--script", str(vault / "vault_mcp.py")])
                    self.assertEqual(entry["command"], vals["UV"])
                else:
                    self.assertEqual(data["permissions"]["additionalDirectories"], [vault.as_posix()])
                    self.assertEqual(data["permissions"]["deny"], [f"Edit({ws.rule_path(vault)}/**)"])
        self.assertEqual(settings, 3)  # START-HERE: Claude Code permissions, the mcpServers entry, Codex
        self.assertEqual(vals["SERVER"], "books-pro")

    def test_the_source_and_quoting_rules_are_the_same_in_every_guide_that_has_them(self):
        vals, texts = self.filled(Path(tempfile.gettempdir()) / "Books-Pro-Laws-Memory-Vault")
        rules = vals["SOURCE_AND_QUOTING"]
        self.assertIn("### Strength of the source", rules)
        self.assertIn("### Rule for quoting", rules)
        self.assertEqual(rules.count("\n- "), 4)  # two lines on its strength, two on quoting
        for name in ("START-HERE.md", "AI-instructions-without-embeddings.md", "AI-instructions-with-embeddings.md"):
            self.assertIn(rules, texts[name], name)
        for name in ("AI-instructions-without-embeddings.md", "AI-instructions-with-embeddings.md"):
            self.assertIn(vals["RULES"], texts[name], name)
            self.assertIn(FACTS["EXAMPLE_CITATION"], texts[name], name)

    def test_templates_hold_no_machine_path(self):
        for path in ws.TEMPLATES.glob("*.md"):
            self.assertIsNone(re.search(r"\b[A-Za-z]:[\\/]", path.read_text(encoding="utf-8")), path.name)

    def test_the_folder_tree_names_the_folders_the_step_writes(self):
        tree = (ws.TEMPLATES / "START-HERE.md").read_text(encoding="utf-8")
        for folder in (ws.VAULT_NAME, ws.PACKS_NAME, ws.GUIDES):
            self.assertRegex(tree, rf"(?m)^{re.escape(folder)}/ +\S")

    def test_a_broken_setting_is_caught(self):
        with self.assertRaises(ValueError):
            ws.check_settings('```json\n{"command": "C:\\uv.exe"}\n```\n', "test")
        self.assertEqual(ws.check_settings("```toml\ncommand = 'C:\\uv.exe'\n```\n", "test"), 1)

    def test_rule_paths_are_posix_with_the_drive_as_a_folder(self):
        self.assertEqual(ws.rule_path("C:\\Users\\a b\\vault"), "//c/Users/a b/vault")
        self.assertEqual(ws.rule_path("/home/a/vault"), "//home/a/vault")


class PdfCode(unittest.TestCase):
    """scripts/vault-guide.py breaks long code lines (a path, a setting) instead of cutting them off."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("vaultguide", ROOT / "scripts" / "vault-guide.py")
        cls.guide = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.guide)

    def test_long_code_lines_are_broken_and_nothing_is_lost(self):
        path = "C:\\Users\\someone\\" + "\\".join(["Laws-Memory-Vault"] * 6) + "\\vault_mcp.py"
        first = f'claude mcp add law -- "uv" run --script "{path}"'
        lines = self.guide.wrap_code(f"{first}\nshort line\n{'x' * 130}", 60).split("\n")
        self.assertTrue(all(len(line) <= 60 for line in lines))
        broken = [line for line in lines if "x" not in line and line != "short line"]
        self.assertEqual("".join(broken).replace(" ", ""), first.replace(" ", ""))
        self.assertIn("short line", lines)
        self.assertEqual("".join(line.strip() for line in lines if "x" in line), "x" * 130)

    def test_shaded_boxes_leave_no_strips_on_later_pages(self):
        # MuPDF paints the vertical padding of code boxes and table headers from earlier pages again
        # on later pages, as thin gray strips (over text, or at the top of the page)
        import pymupdf
        shaded = {(0.95, 0.96, 0.97), (0.9, 0.93, 0.95)}  # code box, table header
        part = "| Problem | What to do |\n|---|---|\n| a | b |\n\n```text\ncode line\n```\n\n" + "Text.\n\n" * 6
        with TemporaryDirectory() as temp:
            pdf = Path(temp) / "guide.pdf"
            self.assertGreater(self.guide.render(part * 12, pdf), 2)
            strips = []
            with pymupdf.open(pdf) as doc:
                for page in doc:
                    for drawing in page.get_drawings():
                        rect, fill = drawing["rect"], drawing.get("fill")
                        colour = fill and tuple(round(c, 2) for c in fill)
                        if (colour in shaded and 0.2 < rect.height < 12 and rect.width > 60) or rect.y1 <= 50.5:
                            strips.append((page.number + 1, tuple(round(v) for v in rect)))
        self.assertEqual(strips, [])


class Safety(unittest.TestCase):
    def test_only_an_empty_folder_or_an_earlier_workspace_is_used(self):
        source = ROOT / "output"
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.assertIsNone(ws.refusal(folder / "new", source))
            self.assertIsNone(ws.refusal(folder, source))
            (folder / "notes.txt").write_text("mine", encoding="utf-8")
            self.assertIn("not empty", ws.refusal(folder, source))
            (folder / ws.VAULT_NAME).mkdir()
            (folder / ws.VAULT_NAME / "catalog.json").write_text("{}", encoding="utf-8")
            self.assertIsNone(ws.refusal(folder, source))
            self.assertIn("is a file", ws.refusal(folder / "notes.txt", source))
        self.assertIn("outside the project", ws.refusal(ROOT / "work" / "workspace", source))
        self.assertIn("outside the project", ws.refusal(ROOT.parent, source))

    def test_nothing_that_plugs_the_vault_in_is_ever_written(self):
        names = [part for pair in ws.DOCS.values() for path in pair if path for part in Path(path).parts]
        self.assertFalse({".mcp.json", ".claude", ".cursor", ".vscode", ".codex"} & set(names))


if __name__ == "__main__":
    unittest.main()
