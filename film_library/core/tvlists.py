# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Lists of TV movies (CSV), and how the films of the inventory are found in them."""

from collections import Counter, defaultdict
from pathlib import Path

from film_library.core.filename_parser import parse_filename
from film_library.core.inventory import extract_imdb_id, read_csv, write_csv
from film_library.core.naming import film_titles, normalize
from film_library.core.rules import DISNEY_CHANNEL, HALLMARK

LIST_COLUMNS = [
    "year", "title", "series", "seasonal_programming", "programming_code", "channel", "original_airdate", "imdb_id",
    "source_page",
]  # fmt: skip
YEAR_TOLERANCE = 1
# key -> Wikipedia page prefix, production it stands for, default file name
SOURCES = {
    "hallmark": {
        "prefix": "List of Hallmark Channel Original Movies",
        "production": HALLMARK,
        "file": "hallmark_movies.csv",
    },
    "disney": {
        "prefix": "List of Disney Channel original films",
        "production": DISNEY_CHANNEL,
        "file": "disney_channel_movies.csv",
    },
}


class TvList:
    """A list loaded in memory. Only the "title" column is mandatory."""

    def __init__(self, entries: list[dict]):
        self.entries = entries
        self.by_imdb = {extract_imdb_id(e.get("imdb_id", "")): e for e in entries}
        self.by_imdb.pop("", None)
        self.by_title = defaultdict(list)
        for entry in entries:
            self.by_title[normalize(entry["title"])].append(entry)

    @classmethod
    def load(cls, path: Path) -> "TvList":
        columns, rows = read_csv(path)
        if "title" not in columns:
            raise ValueError(f'{path.name}: a "title" column is required.')
        return cls([{**row, "title": row["title"].strip()} for row in rows if row["title"].strip()])

    def __len__(self) -> int:
        return len(self.entries)

    def lookup(self, film: dict) -> dict | None:
        """The entry of a film (by IMDb ID, else by title and year), or None if unknown or unclear."""
        if entry := self.by_imdb.get(extract_imdb_id(film.get("imdb_id", ""))):
            return entry
        names = (*film_titles(film), *parse_filename(film.get("name", "")).titles)
        titles = dict.fromkeys(filter(None, map(normalize, names)))  # ordered: the result does not vary between runs
        found = list({id(e): e for title in titles for e in self.by_title.get(title, [])}.values())
        year = str(film.get("year", ""))
        if year.isdigit() and int(year):
            exact = [e for e in found if str(e.get("year", "")) == str(int(year))]
            dated = [e for e in found if str(e.get("year", "")).isdigit()]
            near = [e for e in dated if abs(int(e["year"]) - int(year)) <= YEAR_TOLERANCE]
            found = exact or near or [e for e in found if e not in dated]
        # Several entries are fine as long as they agree on what matters for classification.
        if found and (len(found) == 1 or len({e.get("seasonal_programming") for e in found}) == 1):
            return found[0]
        return None

    def series_catalog(self) -> dict[str, dict]:
        """{series name: {"films": count, "programmations": Counter}}."""
        series = {}
        for entry in self.entries:
            if name := entry.get("series", "").strip():
                info = series.setdefault(name, {"films": 0, "programmations": Counter()})
                info["films"] += 1
                if programming := entry.get("seasonal_programming", "").strip():
                    info["programmations"][programming] += 1
        return series


def list_path(config: dict, source: str, inventory: Path) -> Path:
    """The path set in the configuration, else the default file next to the inventory."""
    configured = config["tv_movies"].get(f"{source}_list", "")
    return Path(configured) if configured else inventory.with_name(SOURCES[source]["file"])


def load_lists(config: dict, inventory: Path) -> dict[str, TvList]:
    """{production: list} for every list file that exists (Hallmark first)."""
    paths = {spec["production"]: list_path(config, source, inventory) for source, spec in SOURCES.items()}
    return {production: TvList.load(path) for production, path in paths.items() if path.is_file()}


def save_list(path: Path, movies: list[dict]) -> None:
    write_csv(path, LIST_COLUMNS, movies)
