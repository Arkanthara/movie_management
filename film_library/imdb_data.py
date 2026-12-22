"""Everything about the IMDb datasets: download, reading, and finding a film by its title.

Not meant to be run: used by find_imdb_ids.py and download_imdb.py.

Only 3 of the 7 files of https://datasets.imdbws.com/ are needed:
    title.basics   titles, years, genres, types
    title.akas     alternative titles (French, English...)
    title.ratings  rating and number of votes (separates namesakes, spots great classics)
The others (name.basics, title.crew, title.episode, title.principals) are useless here.
"""

import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from common import normalize, read_tsv

DATASETS_URL = "https://datasets.imdbws.com/"
DATASETS = {
    "title.basics": "titles, years, genres",
    "title.akas": "French and English titles",
    "title.ratings": "ratings and number of votes",
}

# IMDb types searched, in "tiers": the first tier is tried, then the next one if it found nothing.
# Films first; direct-to-video releases (e.g. Disney sequels) and TV specials as a fallback.
FILM_TYPES = [{"movie", "tvMovie"}, {"video", "tvSpecial"}]
SERIES_TYPES = [{"tvSeries", "tvMiniSeries"}]

YEAR_TOLERANCE = 1  # accepted year difference (release dates vary from one country to another)
FRENCH_REGIONS = ["FR", "CA", "BE", "CH"]  # in order of preference
ENGLISH_REGIONS = ["US", "GB"]

REASON_NONE = "no matching title in IMDb"
REASON_OTHER_YEAR = "title found but with another year"


# --------------------------------------------------------------------------
# Download
# --------------------------------------------------------------------------

class DownloadError(Exception):
    """No Internet, or the IMDb site does not answer."""


def datasets_state(folder: Path) -> dict[str, tuple[float, float] | None]:
    """{name: (age in days, size in MB)} for each needed dataset, or None if it is missing."""
    state = {}
    for name in DATASETS:
        file = folder / f"{name}.tsv.gz"
        state[name] = (
            ((time.time() - file.stat().st_mtime) / 86400, file.stat().st_size / 1_048_576) if file.is_file() else None
        )
    return state


def _remote_size(url: str) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as response:
            return int(response.headers.get("Content-Length") or 0)
    except (urllib.error.URLError, OSError, ValueError):
        return 0


def download_datasets(folder: Path, max_age_days: float | None = None, force: bool = False, base_url: str = DATASETS_URL) -> int:
    """Download the missing datasets (or older than max_age_days, or all if force). Returns how many.

    Prints "PROGRESS done/total" lines (in MB) that the graphical interface turns into a progress bar.
    """
    folder.mkdir(parents=True, exist_ok=True)
    state = datasets_state(folder)
    wanted = [n for n, info in state.items() if force or info is None or (max_age_days is not None and info[0] > max_age_days)]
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
            request = urllib.request.Request(url, headers={"User-Agent": "film-library-tools"})
            with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as output:
                read, last_print = 0, 0.0
                while block := response.read(1 << 20):
                    output.write(block)
                    read += len(block)
                    if int(total_mb) and time.time() - last_print > 0.3:
                        last_print = time.time()
                        print(f"PROGRESS {int(done_mb + read / 1_048_576)}/{int(total_mb)}", flush=True)
            if sizes[name] and read != sizes[name]:
                raise DownloadError(f"{name}: incomplete download ({read} bytes out of {sizes[name]})")
            partial.replace(target)
        except (urllib.error.URLError, OSError, TimeoutError) as error:
            partial.unlink(missing_ok=True)
            raise DownloadError(f"{name}: {error}") from error
        except DownloadError:
            partial.unlink(missing_ok=True)
            raise
        done_mb += read / 1_048_576
        print(f"{name}.tsv.gz: done ({read / 1_048_576:.0f} MB).")
    return len(wanted)


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

class Index(NamedTuple):
    infos: dict[str, tuple[str, int | None, str, str]]  # imdb_id -> (title, year, type, genres)
    titles: dict[str, set[str]]                      # normalized title -> {imdb_id}
    votes: dict[str, int]                            # imdb_id -> number of votes
    ratings: dict[str, str]                          # imdb_id -> average rating
    candidates: set[str]                             # IDs whose ratings were checked during index loading


def format_genres(imdb_genres: str) -> str:
    """"Comedy,Romance" (title.basics) -> "Comedy, Romance". "\\\\N" (unknown) -> ""."""
    return ", ".join(g for g in imdb_genres.split(",") if g and g != "\\N")


def load_index(folder: Path, searched_titles: set[str]) -> Index:
    """Load what is needed to search films by title (limited to the searched titles, to save memory)."""
    useful_types = set().union(*FILM_TYPES, *SERIES_TYPES)
    infos: dict[str, tuple[str, int | None, str, str]] = {}
    titles: dict[str, set[str]] = defaultdict(set)

    print("Reading title.basics...")
    for row in read_tsv(folder / "title.basics.tsv.gz", progress=True):
        if row["titleType"] not in useful_types:
            continue
        imdb_id = row["tconst"]
        year = int(row["startYear"]) if row["startYear"].isdigit() else None
        infos[imdb_id] = (row["primaryTitle"], year, row["titleType"], sys.intern(format_genres(row["genres"])))
        for title in (row["primaryTitle"], row["originalTitle"]):
            if (normalized := normalize(title)) in searched_titles:
                titles[normalized].add(imdb_id)

    print("Reading title.akas (alternative titles, the longest part)...")
    for row in read_tsv(folder / "title.akas.tsv.gz", progress=True):
        if row["titleId"] in infos and (normalized := normalize(row["title"])) in searched_titles:
            titles[normalized].add(row["titleId"])

    print("Reading title.ratings...")
    candidates = set().union(*titles.values()) if titles else set()
    votes: dict[str, int] = {}
    ratings: dict[str, str] = {}
    for row in read_tsv(folder / "title.ratings.tsv.gz", progress=True):
        if row["tconst"] in candidates:
            votes[row["tconst"]] = int(row["numVotes"])
            ratings[row["tconst"]] = row["averageRating"]
    return Index(infos, titles, votes, ratings, candidates)


def record_scan_plan(ids: set[str], with_titles: bool = True, index: Index | None = None) -> list[str]:
    """Dataset scans required by load_records, in execution order."""
    if not ids:
        return []
    if index is None:
        plan = ["title.basics.tsv.gz", "title.ratings.tsv.gz"]
    else:
        plan = []
        if ids - index.infos.keys():
            plan.append("title.basics.tsv.gz")
        if ids - index.candidates:
            plan.append("title.ratings.tsv.gz")
    if with_titles:
        plan.append("title.akas.tsv.gz")
    return plan


def load_records(folder: Path, ids: set[str], with_titles: bool = True, index: Index | None = None) -> dict[str, dict]:
    """{imdb_id: {primary, year, type, fr, en, genres, rating, votes}} for the requested IDs.

    with_titles=False skips title.akas (the longest): enough to complete genres, rating and votes.
    "fr" and "en" are None when IMDb has no title for that language.
    """
    records: dict[str, dict] = {}
    if index is not None:
        for imdb_id in ids & index.infos.keys():
            primary, year, title_type, genres = index.infos[imdb_id]
            records[imdb_id] = {
                "primary": primary, "year": str(year) if year is not None else "",
                "fr": None, "en": None, "aliases": {}, "genres": genres,
                "rating": index.ratings.get(imdb_id, ""), "votes": str(index.votes.get(imdb_id, "")),
                "type": title_type,
            }

    missing_basics = ids - records.keys()
    if missing_basics:
        print("Reading titles and genres (title.basics)...")
        for row in read_tsv(folder / "title.basics.tsv.gz", progress=True):
            if row["tconst"] in missing_basics:
                records[row["tconst"]] = {
                    "primary": row["primaryTitle"], "year": row["startYear"] if row["startYear"].isdigit() else "",
                    "fr": None, "en": None, "aliases": {}, "genres": format_genres(row["genres"]),
                    "rating": "", "votes": "", "type": row["titleType"],
                }

    ratings_to_scan = ids if index is None else ids - index.candidates
    if ratings_to_scan:
        print("Reading ratings (title.ratings)...")
        for row in read_tsv(folder / "title.ratings.tsv.gz", progress=True):
            if row["tconst"] in records and row["tconst"] in ratings_to_scan:
                records[row["tconst"]].update(rating=row["averageRating"], votes=row["numVotes"])

    if with_titles:
        print("Reading alternative titles (title.akas)...")
        best: dict[tuple[str, str], tuple[tuple, str]] = {}  # (id, "fr"/"en") -> (score, title)
        seen: dict[tuple[str, str], set[str]] = defaultdict(set)
        for row in read_tsv(folder / "title.akas.tsv.gz", progress=True):
            imdb_id, region = row["titleId"], row["region"]
            if imdb_id not in records:
                continue
            language = row["language"].lower()
            if language and language != "\\n":
                title_key = normalize(row["title"])
                key = (imdb_id, language)
                if title_key and title_key not in seen[key]:
                    seen[key].add(title_key)
                    records[imdb_id]["aliases"].setdefault(language, []).append(row["title"])
            if region in FRENCH_REGIONS and (region == "FR" or row["language"] == "fr"):
                title_language, regions = "fr", FRENCH_REGIONS
            elif region in ENGLISH_REGIONS:
                title_language, regions = "en", ENGLISH_REGIONS
            else:
                continue
            # Lowest score = best: preferred region, then IMDb display title, then order.
            score = (regions.index(region), "imdbDisplay" not in row["types"], int(row["ordering"]))
            if (imdb_id, title_language) not in best or score < best[(imdb_id, title_language)][0]:
                best[(imdb_id, title_language)] = (score, row["title"])
        for (imdb_id, title_language), (_, title) in best.items():
            records[imdb_id][title_language] = title
    return records


def load_titles(folder: Path, ids: set[str], languages: list[str]) -> dict[str, dict[str, str]]:
    """Return the best IMDb alternative title for each requested language and film ID."""
    wanted = {language.lower() for language in languages}
    titles: dict[str, dict[str, tuple[tuple, str]]] = {imdb_id: {} for imdb_id in ids}
    if not wanted or not ids:
        return {imdb_id: {} for imdb_id in ids}

    for row in read_tsv(folder / "title.akas.tsv.gz"):
        imdb_id, language = row["titleId"], row["language"].lower()
        if imdb_id not in titles or language not in wanted:
            continue
        score = ("imdbDisplay" not in row["types"], int(row["ordering"]))
        current = titles[imdb_id].get(language)
        if current is None or score < current[0]:
            titles[imdb_id][language] = (score, row["title"])

    return {imdb_id: {language: value[1] for language, value in choices.items()} for imdb_id, choices in titles.items()}


# --------------------------------------------------------------------------
# Searching a film by title
# --------------------------------------------------------------------------

class Result(NamedTuple):
    imdb_id: str | None
    sure: bool
    reason: str
    candidates: list[str]  # sorted by decreasing number of votes


NOTHING = Result(None, False, REASON_NONE, [])


def _by_votes(ids, index: Index) -> list[str]:
    return sorted(ids, key=lambda i: index.votes.get(i, 0), reverse=True)


def _search_types(title: str, years: tuple[int, ...], index: Index, types: set[str]) -> Result:
    candidates = {i for i in index.titles.get(normalize(title), set()) if index.infos[i][2] in types}
    if not candidates:
        return NOTHING
    if years:
        kept = {i for i in candidates if index.infos[i][1] in years}
        if not kept:
            kept = {i for i in candidates if index.infos[i][1] and min(abs(index.infos[i][1] - y) for y in years) <= YEAR_TOLERANCE}
        if not kept:
            ranked = _by_votes(candidates, index)
            return Result(ranked[0], False, REASON_OTHER_YEAR, ranked)
    else:
        kept = candidates
    ranked = _by_votes(kept, index)
    if len(ranked) == 1:
        return Result(ranked[0], True, "", ranked)
    return Result(ranked[0], False, "several possible films (proposal = the most voted)", ranked)


def search_title(title: str, years: tuple[int, ...], index: Index, tiers: list[set[str]]) -> Result:
    """Search one title, tier of types by tier. A tier that only finds "another year" yields to the next one."""
    fallback = NOTHING
    for types in tiers:
        result = _search_types(title, years, index, types)
        if result.imdb_id and result.reason != REASON_OTHER_YEAR:
            return result
        if fallback.imdb_id is None:
            fallback = result
    return fallback


def search_film(titles: list[str], years: tuple[int, ...], index: Index, tiers: list[set[str]]) -> Result:
    """Try all titles of a film and combine the results (sure if exactly one film is surely identified)."""
    results = [r for r in (search_title(t, years, index, tiers) for t in titles) if r.imdb_id]
    if not results:
        return NOTHING
    sure_ids = {r.imdb_id for r in results if r.sure}
    if len(sure_ids) == 1:
        return Result(next(iter(sure_ids)), True, "", list(sure_ids))
    if len(sure_ids) > 1:
        ranked = _by_votes(sure_ids, index)
        return Result(ranked[0], False, "the titles in the file name designate different films", ranked)
    return results[0]


def search_in_name(sequences: list[str], years: tuple[int, ...], index: Index, tiers: list[set[str]]) -> Result:
    """Fallback: try every word sequence of a file name, longest first (always "not sure")."""
    for sequence in sequences:
        result = search_title(sequence, years, index, tiers)
        if result.imdb_id:
            note = f'title "{sequence}" found inside the file name (the rest of the name is ignored)'
            return Result(result.imdb_id, False, note + (f"; {result.reason}" if result.reason else ""), result.candidates)
    return NOTHING


def describe(imdb_id: str, index: Index) -> str:
    title, year, _, _ = index.infos[imdb_id]
    return f"{imdb_id} ({title}, {year or '?'})"


if __name__ == "__main__":
    sys.exit("This file is not meant to be run: see download_imdb.py and find_imdb_ids.py.")
