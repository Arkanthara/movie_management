# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""What the tests share: a small synthetic library with its IMDb datasets."""

import contextlib
import gzip
import io
import tempfile
import unittest
from pathlib import Path

from film_library.commands import COMMANDS
from film_library.core.inventory import read_csv, write_csv

INVENTORY_COLUMNS = [
    "name", "folder", "full_path", "size_mb", "audio_languages", "other_audio_languages", "subtitles",
    "other_subtitles",
]  # fmt: skip
FILMS = [  # imdb_id, type, English title, French title, year, genres
    ("tt0000001", "movie", "Inception", "Inception", "2010", "Action,Adventure"),
    ("tt0000002", "movie", "The Godfather", "Le Parrain", "1972", "Crime,Drama"),
    ("tt0000003", "tvMovie", "Snowy Night", "Nuit de neige", "2020", "Romance"),
]


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.folder = Path(self._temporary.name).resolve()

    def command(self, *arguments) -> str:
        """Run a command of the application in this process. Returns what it printed."""
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            COMMANDS[arguments[0]].main([str(argument) for argument in arguments[1:]])
        return output.getvalue()

    def make_inventory(self, files: list[str]) -> Path:
        """Empty video files and their inventory (as if ffprobe had read them)."""
        rows = []
        for name in files:
            path = self.folder / "library" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
            row = dict.fromkeys(INVENTORY_COLUMNS, "")
            row.update(name=path.name, folder=str(path.parent), full_path=str(path), audio_languages="French")
            rows.append(row)
        inventory = self.folder / "films.csv"
        write_csv(inventory, INVENTORY_COLUMNS, rows)
        return inventory

    def make_datasets(self) -> Path:
        folder = self.folder / "imdb"
        folder.mkdir()

        def dataset(name: str, rows: list[list[str]]) -> None:
            with gzip.open(folder / f"{name}.tsv.gz", "wt", encoding="utf-8") as output:
                output.write("".join("\t".join(row) + "\n" for row in rows))

        dataset("title.basics", [["tconst", "titleType", "primaryTitle", "originalTitle", "startYear", "genres"]]
                + [[i, kind, en, en, year, genres] for i, kind, en, _, year, genres in FILMS])  # fmt: skip
        dataset("title.akas", [["titleId", "ordering", "title", "region", "language", "types"]]
                + [[i, "1", fr, "FR", "fr", "imdbDisplay"] for i, _, _, fr, _, _ in FILMS])  # fmt: skip
        dataset("title.ratings", [["tconst", "averageRating", "numVotes"]] + [[f[0], "8.0", "5000"] for f in FILMS])
        return folder

    def rows(self, path: Path) -> dict[str, dict]:
        return {row["name"]: row for row in read_csv(path)[1]}
