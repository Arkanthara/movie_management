# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The inventory: a CSV file with one row per film, shared by all the steps."""

import csv
import io
import re
import sys
from collections import defaultdict
from pathlib import Path

from film_library.core import legacy
from film_library.core.files import in_trash, is_inside, is_video
from film_library.core.naming import normalize

# imdb_status values. Only "automatic" and "verified" are reliable enough to rename or move a film.
STATUS_AUTO, STATUS_CHECK, STATUS_VERIFIED = "automatic", "to check", "verified"
RE_IMDB_ID = re.compile(r"tt\d{7,9}", re.IGNORECASE)


def extract_imdb_id(text: str) -> str:
    """The IMDb ID contained in a text (bare ID or IMDb URL), else ""."""
    found = RE_IMDB_ID.search(text or "")
    return found.group().lower() if found else ""


def status_usable(status: str) -> bool:
    return normalize(status) in (STATUS_AUTO, STATUS_VERIFIED)


def is_film_row(row: dict) -> bool:
    """A video file outside the recycle bins: the only rows the steps work on."""
    return (
        row.get("type", "file") == "file"  # "type" only exists in old inventories
        and is_video(Path(row.get("name", "")))
        and not in_trash(row.get("full_path", ""))
    )


def films_in(rows: list[dict], folder: Path | None) -> list[dict]:
    """The films located below `folder`; without a folder, all the rows."""
    if folder is None:
        return rows
    folder = folder.resolve()
    return [row for row in rows if is_film_row(row) and is_inside(row["full_path"], folder)]


def set_location(row: dict, path: Path) -> None:
    """Record that the file of this row is now at `path`."""
    row["full_path"], row["name"], row["folder"] = str(path), path.name, str(path.parent)


def add_columns(columns: list[str], rows: list[dict], names: list[str]) -> list[str]:
    """Add the missing columns (empty) to a CSV held in memory. Returns those just created."""
    created = [name for name in names if name not in columns]
    for name in created:
        columns.append(name)
        for row in rows:
            row[name] = ""
    return created


def find_duplicates(rows: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """{(imdb_id, episode): [films]} for the films present twice or more.

    Only reliable IDs count, and films already being sorted are ignored. Languages do not matter.
    """
    groups = defaultdict(list)
    for film in filter(is_film_row, rows):
        if film.get("origin_path") or not status_usable(film["imdb_status"]):
            continue
        if imdb_id := extract_imdb_id(film["imdb_id"]):
            groups[(imdb_id, film.get("episode", ""))].append(film)
    return {key: films for key, films in groups.items() if len(films) >= 2}


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    """(columns, rows) of a CSV, even re-saved by Excel (UTF-8 or Windows encoding, ";" or ",")."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="cp1252")
    separator = ";" if ";" in text.split("\n", 1)[0] else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=separator)
    columns = list(reader.fieldnames or [])
    return legacy.upgrade(columns, [{column: row.get(column) or "" for column in columns} for row in reader])


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write a CSV that Excel opens directly (UTF-8 with BOM, ";"), through a temporary file."""
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", newline="", encoding="utf-8-sig") as output:
        writer = csv.DictWriter(output, fieldnames=columns, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    try:
        temporary.replace(path)
    except PermissionError:
        temporary.unlink(missing_ok=True)
        sys.exit(f"Error: cannot write {path}. Is it open in Excel? Close it and try again.")
