# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The commands, end to end on a synthetic library."""

import subprocess
import sys
import unittest
from pathlib import Path

from film_library.commands import COMMANDS
from film_library.core.inventory import read_csv, write_csv
from tests.helpers import TempFolderTest

ROOT = Path(__file__).resolve().parents[1]


class CommandLineTests(unittest.TestCase):
    def run_application(self, *arguments):
        command = [sys.executable, "-m", "film_library", *arguments]
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=60)

    def test_every_command_has_working_help(self):
        for name in COMMANDS:
            with self.subTest(command=name):
                result = self.run_application(name, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"usage: film-library {name}", result.stdout)

    def test_general_help_version_and_unknown_command(self):
        self.assertIn("inventory", self.run_application("--help").stdout)
        self.assertRegex(self.run_application("--version").stdout, r"^\d+\.\d+\.\d+")
        self.assertNotEqual(self.run_application("nonsense").returncode, 0)


class WorkflowTests(TempFolderTest):
    def setUp(self):
        super().setUp()
        self.inventory = self.make_inventory(
            ["inception.mkv", "Le Parrain (1972).mkv", "other/The Godfather.mkv", "sub/Snowy Night.mkv"]
        )
        self.imdb = self.make_datasets()
        self.library = self.folder / "library"
        self.command("identify", self.inventory, "--imdb-dir", self.imdb, "--no-studio")

    def files(self) -> list[str]:
        return sorted(path.relative_to(self.library).as_posix() for path in self.library.rglob("*.mkv"))

    def test_identify_fills_the_inventory(self):
        row = self.rows(self.inventory)["Le Parrain (1972).mkv"]
        self.assertEqual((row["imdb_id"], row["imdb_status"]), ("tt0000002", "automatic"))
        self.assertEqual(
            (row["title_fr"], row["title_en"], row["genres"]), ("Le Parrain", "The Godfather", "Crime, Drama")
        )

    def test_rename_previews_then_applies_and_can_be_undone(self):
        before = self.files()
        columns, rows = read_csv(self.inventory)
        next(row for row in rows if row["name"] == "inception.mkv")["subtitles"] = "English"
        write_csv(self.inventory, columns, rows)
        arguments = ["rename", self.inventory, "--history", self.folder / "rename_history_1.csv"]
        self.assertIn("Inception (2010) [fr] [SUB en].mkv", self.command(*arguments))
        self.assertEqual(self.files(), before)

        self.command(*arguments, "--apply")
        self.assertIn("Inception (2010) [fr] [SUB en].mkv", self.files())

        undo = self.folder / "undo_history_1.csv"
        self.command("undo", arguments[-1], "--inventory", self.inventory, "--output", undo, "--apply")
        self.assertEqual(self.files(), before)
        self.assertIn("inception.mkv", self.rows(self.inventory))

    def test_duplicates_are_gathered_then_restored(self):
        report = self.folder / "duplicates_to_sort.csv"
        self.command("duplicates", "gather", self.inventory, "--root", self.library, "--report", report, "--apply")
        gathered = [name for name in self.files() if name.startswith("_Duplicates/")]
        self.assertEqual(len(gathered), 2)
        self.assertIn("being sorted", self.command("rename", self.inventory))

        (self.library / gathered[0]).unlink()
        history = self.folder / "duplicates_history_1.csv"
        output = self.command("duplicates", "restore", self.inventory, "--history", history, "--apply")
        self.assertIn("1 file(s) restored, 1 removed from the inventory", output)
        self.assertFalse((self.library / "_Duplicates").exists())
        self.assertEqual(len(self.rows(self.inventory)), 3)

    def test_organize_moves_films_into_categories_and_can_be_undone(self):
        before = self.files()
        history = self.folder / "classification_history_1.csv"
        arguments = ["organize", "run", self.inventory, "--root", self.library, "--library", self.library]
        self.command(*arguments, "--history", history, "--remove-empty-folders", "--apply")
        self.assertIn("Movies/Action-Adventure/inception.mkv", self.files())
        self.assertIn("Movies/Romance/Snowy Night.mkv", self.files())
        self.assertFalse((self.library / "sub").exists())

        self.command("undo", history, "--inventory", self.inventory, "--library", self.library,
                     "--remove-empty-folders", "--output", self.folder / "undo_history_2.csv", "--apply")  # fmt: skip
        self.assertEqual(self.files(), before)
        self.assertFalse((self.library / "Movies").exists())


if __name__ == "__main__":
    unittest.main()
