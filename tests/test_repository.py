"""Conventions of the repository: licence headers, layers, translations."""

import ast
import re
import unittest
from pathlib import Path

from film_library.gui.french import FRENCH

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "film_library"
SPDX = ("SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet", "SPDX-License-Identifier: MIT")
# layer -> the layers it must not import
FORBIDDEN = {"core": {"web", "commands", "gui"}, "web": {"commands", "gui"}, "commands": {"gui"}}


class RepositoryTests(unittest.TestCase):
    def test_every_source_file_carries_the_licence_header(self):
        sources = [*ROOT.glob("*.bat"), *ROOT.glob("packaging/*.spec"), *ROOT.glob(".github/**/*.yml")]
        sources += [*PACKAGE.rglob("*.py"), *(ROOT / "tests").rglob("*.py")]
        for path in sources:
            with self.subTest(path=path.relative_to(ROOT)):
                head = path.read_text(encoding="utf-8")[:400]
                for line in SPDX:
                    self.assertIn(line, head)

    def test_layers_only_depend_downwards(self):
        for layer, forbidden in FORBIDDEN.items():
            for path in (PACKAGE / layer).rglob("*.py"):
                imported = set(re.findall(r"^\s*from film_library\.(\w+)", path.read_text(encoding="utf-8"), re.M))
                self.assertFalse(imported & forbidden, f"{path.relative_to(ROOT)} imports {imported & forbidden}")

    def test_literal_texts_of_the_interface_have_a_french_translation(self):
        missing = set()
        for path in (PACKAGE / "gui").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args:
                    text = node.args[0]
                    if isinstance(text, ast.Constant) and text.value not in FRENCH:
                        missing.add(text.value)
        self.assertEqual(missing, set())


if __name__ == "__main__":
    unittest.main()
