# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The IMDb datasets: download, reading, and finding a film by its title.

Only 3 of the files of https://datasets.imdbws.com/ are needed: title.basics (titles, years, genres,
types), title.akas (alternative titles) and title.ratings (rating and votes).
"""

import csv
import gzip
import struct
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from film_library import USER_AGENT
from film_library.core import progress
from film_library.core.naming import normalize

DATASETS_URL = "https://datasets.imdbws.com/"
DATASETS = {
    "title.basics": "titles, years, genres",
    "title.akas": "French and English titles",
    "title.ratings": "ratings and number of votes",
}
BASICS, AKAS, RATINGS = (f"{name}.tsv.gz" for name in DATASETS)
SEARCH_SCANS = [BASICS, AKAS, RATINGS]  # files read by load_index, in order
PROGRESS_INTERVAL = 100_000  # rows between two progress lines

# Types searched, by "tiers": the next one is tried only if the previous one found nothing.
FILM_TYPES = [{"movie", "tvMovie"}, {"video", "tvSpecial"}]
SERIES_TYPES = [{"tvSeries", "tvMiniSeries"}]
YEAR_TOLERANCE = 1  # release years vary from one country to another
FRENCH_REGIONS = ["FR", "CA", "BE", "CH"]  # by preference
ENGLISH_REGIONS = ["US", "GB"]
REASON_NONE = "no matching title in IMDb"
REASON_OTHER_YEAR = "title found but with another year"


# -- download ---------------------------------------------------------------


class DownloadError(Exception):
    """No Internet, or the IMDb site does not answer."""


def datasets_state(folder: Path) -> dict[str, tuple[float, float] | None]:
    """{name: (age in days, size in MB)} for each needed dataset, None if it is missing."""
    state = {}
    for name in DATASETS:
        file = folder / f"{name}.tsv.gz"
        info = file.stat() if file.is_file() else None
        state[name] = ((time.time() - info.st_mtime) / 86400, info.st_size / 1_048_576) if info else None
    return state


def _remote_size(url: str) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as response:
            return int(response.headers.get("Content-Length") or 0)
    except (OSError, ValueError):
        return 0


def download_datasets(
    folder: Path, max_age_days: float | None = None, force: bool = False, base_url: str = DATASETS_URL
) -> int:
    """Download the missing datasets (also those older than max_age_days, or all if force). Returns how many."""
    folder.mkdir(parents=True, exist_ok=True)
    state = datasets_state(folder)
    wanted = [
        name
        for name, info in state.items()
        if force or info is None or (max_age_days is not None and info[0] > max_age_days)
    ]
    for name in DATASETS:
        if name not in wanted:
            print(f"{name}.tsv.gz: already there (downloaded {state[name][0]:.0f} day(s) ago), skipped.")
    if not wanted:
        return 0

    sizes = {name: _remote_size(f"{base_url}{name}.tsv.gz") for name in wanted}
    total_mb = sum(sizes.values()) / 1_048_576
    done_mb = 0.0
    for name in wanted:
        url, target = f"{base_url}{name}.tsv.gz", folder / f"{name}.tsv.gz"
        partial = target.with_name(target.name + ".part")
        print(f"Downloading {name}.tsv.gz ({DATASETS[name]})...", flush=True)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as output:
                read, last_print = 0, 0.0
                while block := response.read(1 << 20):
                    output.write(block)
                    read += len(block)
                    if int(total_mb) and time.time() - last_print > 0.3:
                        last_print = time.time()
                        progress.step(int(done_mb + read / 1_048_576), int(total_mb))
            if sizes[name] and read != sizes[name]:
                raise DownloadError(f"{name}: incomplete download ({read} bytes out of {sizes[name]})")
            partial.replace(target)
        except OSError as error:
            raise DownloadError(f"{name}: {error}") from error
        finally:
            partial.unlink(missing_ok=True)  # already renamed when everything went well
        done_mb += read / 1_048_576
        print(f"{name}.tsv.gz: done ({read / 1_048_576:.0f} MB).")
    return len(wanted)


# -- reading ----------------------------------------------------------------


def uncompressed_size(path: Path) -> int:
    """Uncompressed size written in the gzip footer."""
    with path.open("rb") as compressed:
        compressed.seek(-4, 2)
        return struct.unpack("<I", compressed.read(4))[0]


def read_tsv(path: Path, show_progress: bool = False):
    """Iterate over a .tsv.gz dataset without loading it in memory."""
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        total = compressed = 0
        if show_progress:
            total, compressed = uncompressed_size(path), path.stat().st_size
            progress.scan(path.name, "0")
        # QUOTE_NONE: IMDb titles contain quotation marks that are not CSV quoting.
        for number, row in enumerate(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE), 1):
            yield row
            if show_progress and number % PROGRESS_INTERVAL == 0:
                position = file.buffer.tell()
                if total and position <= total:
                    fraction = position / total
                else:  # the footer only holds the size modulo 4 GB
                    fraction = file.buffer.fileobj.tell() / compressed if compressed else 0.0
                progress.scan(path.name, f"{min(0.99, max(0.0, fraction)):.6f}")
        if show_progress:
            progress.scan(path.name, "1")


class Index(NamedTuple):
    """What is needed to search films by title."""

    infos: dict[str, tuple[str, int | None, str, str]]  # imdb_id -> (title, year, type, genres)
    titles: dict[str, set[str]]  # normalized title -> {imdb_id}
    votes: dict[str, int]
    ratings: dict[str, str]
    candidates: set[str]  # IDs whose ratings were looked up


def _genres(imdb_genres: str) -> str:
    """ "Comedy,Romance" -> "Comedy, Romance"; "\\N" (unknown) -> ""."""
    return ", ".join(genre for genre in imdb_genres.split(",") if genre and genre != "\\N")


def load_index(folder: Path, searched_titles: set[str]) -> Index:
    """Index the searched titles only, to save memory."""
    useful_types = set().union(*FILM_TYPES, *SERIES_TYPES)
    infos, titles = {}, defaultdict(set)

    print("Reading title.basics...")
    for row in read_tsv(folder / BASICS, show_progress=True):
        if row["titleType"] not in useful_types:
            continue
        year = int(row["startYear"]) if row["startYear"].isdigit() else None
        infos[row["tconst"]] = (row["primaryTitle"], year, row["titleType"], sys.intern(_genres(row["genres"])))
        for title in (row["primaryTitle"], row["originalTitle"]):
            if (key := normalize(title)) in searched_titles:
                titles[key].add(row["tconst"])

    print("Reading title.akas (alternative titles, the longest part)...")
    for row in read_tsv(folder / AKAS, show_progress=True):
        if row["titleId"] in infos and (key := normalize(row["title"])) in searched_titles:
            titles[key].add(row["titleId"])

    print("Reading title.ratings...")
    candidates = set().union(*titles.values())
    votes, ratings = {}, {}
    for row in read_tsv(folder / RATINGS, show_progress=True):
        if row["tconst"] in candidates:
            votes[row["tconst"]] = int(row["numVotes"])
            ratings[row["tconst"]] = row["averageRating"]
    return Index(infos, titles, votes, ratings, candidates)


def record_scan_plan(ids: set[str], with_titles: bool = True, index: Index | None = None) -> list[str]:
    """Dataset files that load_records will read, in order."""
    if not ids:
        return []
    plan = []
    if index is None or ids - index.infos.keys():
        plan.append(BASICS)
    if index is None or ids - index.candidates:
        plan.append(RATINGS)
    if with_titles:
        plan.append(AKAS)
    return plan


def empty_record(primary="", year="", title_type="", genres="", rating="", votes="") -> dict:
    return {
        "primary": primary,
        "year": year,
        "type": title_type,
        "genres": genres,
        "rating": rating,
        "votes": votes,
        "fr": None,
        "en": None,
        "aliases": {},
    }


def _keep_best(best: dict, key, score: tuple, title: str) -> None:
    """Remember the title with the lowest score."""
    if key not in best or score < best[key][0]:
        best[key] = (score, title)


def load_records(folder: Path, ids: set[str], with_titles: bool = True, index: Index | None = None) -> dict[str, dict]:
    """{imdb_id: record} for the requested IDs.

    with_titles=False skips title.akas (the longest). "fr" and "en" are None when IMDb has no such title.
    """
    records = {}
    if index is not None:
        for imdb_id in ids & index.infos.keys():
            primary, year, title_type, genres = index.infos[imdb_id]
            records[imdb_id] = empty_record(
                primary,
                "" if year is None else str(year),
                title_type,
                genres,
                index.ratings.get(imdb_id, ""),
                str(index.votes.get(imdb_id, "")),
            )

    if missing := ids - records.keys():
        print("Reading titles and genres (title.basics)...")
        for row in read_tsv(folder / BASICS, show_progress=True):
            if row["tconst"] in missing:
                year = row["startYear"] if row["startYear"].isdigit() else ""
                records[row["tconst"]] = empty_record(
                    row["primaryTitle"], year, row["titleType"], _genres(row["genres"])
                )

    if unrated := ids if index is None else ids - index.candidates:
        print("Reading ratings (title.ratings)...")
        for row in read_tsv(folder / RATINGS, show_progress=True):
            if row["tconst"] in records and row["tconst"] in unrated:
                records[row["tconst"]].update(rating=row["averageRating"], votes=row["numVotes"])

    if with_titles:
        print("Reading alternative titles (title.akas)...")
        best = {}  # (id, "fr" or "en") -> (score, title)
        seen = defaultdict(set)
        for row in read_tsv(folder / AKAS, show_progress=True):
            imdb_id, region, language = row["titleId"], row["region"], row["language"].lower()
            if imdb_id not in records:
                continue
            if language and language != "\\n":
                key = normalize(row["title"])
                if key and key not in seen[imdb_id, language]:
                    seen[imdb_id, language].add(key)
                    records[imdb_id]["aliases"].setdefault(language, []).append(row["title"])
            if region in FRENCH_REGIONS and (region == "FR" or row["language"] == "fr"):
                target, regions = "fr", FRENCH_REGIONS
            elif region in ENGLISH_REGIONS:
                target, regions = "en", ENGLISH_REGIONS
            else:
                continue
            # Preferred region first, then IMDb display title, then order.
            score = (regions.index(region), "imdbDisplay" not in row["types"], int(row["ordering"]))
            _keep_best(best, (imdb_id, target), score, row["title"])
        for (imdb_id, target), (_, title) in best.items():
            records[imdb_id][target] = title
    return records


def load_titles(folder: Path, ids: set[str], languages: list[str]) -> dict[str, dict[str, str]]:
    """{imdb_id: {language: best alternative title}} for the requested languages."""
    wanted = {language.lower() for language in languages}
    best = {}
    if wanted and ids:
        for row in read_tsv(folder / AKAS):
            imdb_id, language = row["titleId"], row["language"].lower()
            if imdb_id in ids and language in wanted:
                score = ("imdbDisplay" not in row["types"], int(row["ordering"]))
                _keep_best(best, (imdb_id, language), score, row["title"])
    titles = {imdb_id: {} for imdb_id in ids}
    for (imdb_id, language), (_, title) in best.items():
        titles[imdb_id][language] = title
    return titles


# -- searching a film by title ----------------------------------------------


class Result(NamedTuple):
    imdb_id: str | None
    sure: bool
    reason: str
    candidates: list[str]  # most voted first


NOTHING = Result(None, False, REASON_NONE, [])


def _by_votes(ids, index: Index) -> list[str]:
    return sorted(ids, key=lambda imdb_id: index.votes.get(imdb_id, 0), reverse=True)


def _search_types(title: str, years: tuple[int, ...], index: Index, types: set[str]) -> Result:
    candidates = {i for i in index.titles.get(normalize(title), ()) if index.infos[i][2] in types}
    if not candidates:
        return NOTHING
    kept = candidates
    if years:
        kept = {i for i in candidates if index.infos[i][1] in years} or {
            i
            for i in candidates
            if index.infos[i][1] and min(abs(index.infos[i][1] - year) for year in years) <= YEAR_TOLERANCE
        }
        if not kept:
            ranked = _by_votes(candidates, index)
            return Result(ranked[0], False, REASON_OTHER_YEAR, ranked)
    ranked = _by_votes(kept, index)
    if len(ranked) == 1:
        return Result(ranked[0], True, "", ranked)
    return Result(ranked[0], False, "several possible films (proposal = the most voted)", ranked)


def _search_title(title: str, years: tuple[int, ...], index: Index, tiers: list[set[str]]) -> Result:
    """Tier by tier. A tier that only finds "another year" yields to the next one."""
    fallback = NOTHING
    for types in tiers:
        result = _search_types(title, years, index, types)
        if result.imdb_id and result.reason != REASON_OTHER_YEAR:
            return result
        if fallback.imdb_id is None:
            fallback = result
    return fallback


def search_film(titles: list[str], years: tuple[int, ...], index: Index, tiers: list[set[str]]) -> Result:
    """Try all the titles of a film: sure if exactly one film is surely identified."""
    results = [r for r in (_search_title(title, years, index, tiers) for title in titles) if r.imdb_id]
    if not results:
        return NOTHING
    sure_ids = {result.imdb_id for result in results if result.sure}
    if len(sure_ids) == 1:
        return Result(next(iter(sure_ids)), True, "", list(sure_ids))
    if sure_ids:
        ranked = _by_votes(sure_ids, index)
        return Result(ranked[0], False, "the titles in the file name designate different films", ranked)
    return results[0]


def describe(imdb_id: str, index: Index) -> str:
    title, year, _, _ = index.infos[imdb_id]
    return f"{imdb_id} ({title}, {year or '?'})"
