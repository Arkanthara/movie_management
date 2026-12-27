# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Where each film goes (the "plan"), and statistics about the inventory. Never touches a file."""

from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from film_library.core.files import is_inside
from film_library.core.inventory import extract_imdb_id, is_film_row, status_usable
from film_library.core.naming import clean_name, normalize, split_list
from film_library.core.rules import DISTRIBUTOR_SUFFIX, SERIES_FOLDER_TV, Rules

GENRE_CLASSIC = "Classic"  # added by this program to films with many votes and a high rating
# The genres of IMDb, then ours: the order in which they are listed in a category.
GENRES = [
    "Action", "Adult", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary", "Drama", "Family",
    "Fantasy", "Film-Noir", "Game-Show", "History", "Horror", "Music", "Musical", "Mystery", "News", "Reality-TV",
    "Romance", "Sci-Fi", "Short", "Sport", "Talk-Show", "Thriller", "War", "Western", GENRE_CLASSIC,
]  # fmt: skip


class Move(NamedTuple):
    film: dict
    old: Path
    new: Path
    label: str  # folder relative to the destination, for display


class Ambiguous(NamedTuple):
    film: dict
    genres: str  # as written in the inventory
    signature: str  # identifies the genre combination, to remember a choice
    candidates: list[str]


class Plan:
    def __init__(self):
        self.moves: list[Move] = []
        self.ambiguous: list[Ambiguous] = []
        self.skipped: list[str] = []
        self.counters: Counter = Counter()


def separate_studios(text: str) -> list[str]:
    """ "Pixar, Walt Disney Pictures (distrib.)" -> ["Pixar", "Walt Disney Pictures"]."""
    return split_list((text or "").strip().removesuffix(DISTRIBUTOR_SUFFIX.strip()))


def film_studios(film: dict, lists: dict) -> tuple[list[str], dict]:
    """(studios used for classification, {list name: entry}).

    The TV lists the film is in come first, then the website check (tv_production), then the studio column.
    """
    entries = {name: entry for name, tv_list in lists.items() if (entry := tv_list.lookup(film))}
    checked = [film["tv_production"]] if film.get("tv_production") else []
    return [*entries, *checked, *separate_studios(film.get("studio", ""))], entries


def _category_folder(film: dict, rules: Rules, choices: dict) -> tuple[str | None, Ambiguous | None]:
    """(category folder, None), or (None, ambiguous film to settle)."""
    genres = rules.film_genres(film)
    possible = rules.possible_categories(genres)
    if not possible:
        return clean_name(rules.config["default_category"]) or "Other", None
    if len(possible) == 1:
        return possible[0], None
    signature, imdb_id = "+".join(sorted(genres)), extract_imdb_id(film["imdb_id"])
    for chosen in (choices["films"].get(imdb_id), choices["groups"].get(signature)):
        if chosen in possible:
            return chosen, None
    if rules.config["ambiguity"] == "first":
        return possible[0], None
    return None, Ambiguous(film, film.get("genres", ""), signature, possible)


def _standard_folder(film: dict, studios: list[str], rules: Rules, choices: dict):
    """(folder, reason when there is none, ambiguous film)."""
    if not (rules.by_studio or rules.by_genre):
        return None, "not_concerned", None
    parts = []
    if rules.by_studio:
        other, other_folder = rules.config["other_studios"], clean_name(rules.config["other_studios_folder"])
        if group := rules.studio_group(studios):
            parts.append(group)
        elif other == "folder" and other_folder:
            parts.append(other_folder)
        elif not (other == "no_studio_folder" and rules.by_genre):
            return None, "other_studio", None
    # "Movies / Series" level, left out if its name is empty
    parts.append(clean_name(rules.config["series_folder" if film.get("episode") else "movies_folder"]))
    if rules.by_genre:
        category, ambiguous = _category_folder(film, rules, choices)
        if category is None:
            return None, "ambiguous", ambiguous
        parts.append(category)
    parts = [part for part in parts if part]
    return (Path(*parts) if parts else None), "", None


def _tv_folder(film: dict, production: str, entry: dict | None, rules: Rules, choices: dict):
    """(<TV folder>/<production>/<programming | Series/<name> | category>, ambiguous film)."""
    base = Path(rules.tv_folder, production)
    if entry:
        series, programming = clean_name(entry.get("series", "")), clean_name(entry.get("seasonal_programming", ""))
        if series and (normalize(entry["series"]) not in rules.small_series or not programming):
            return base / SERIES_FOLDER_TV / series, None
        if programming:
            return base / programming, None
    category, ambiguous = _category_folder(film, rules, choices)
    return (base / category if category else None), ambiguous


def make_plan(rows, rules: Rules, root: Path, lists=None, choices=None, source: Path | None = None) -> Plan:
    """Compute the move of every film, and fill the classification_folder column (in memory).

    `lists` is {production: TvList}; `source` limits the plan to the films inside that folder.
    """
    rules.verify_ready()
    choices, lists = choices or {"films": {}, "groups": {}}, lists or {}
    plan, reserved = Plan(), set()

    def add(film: dict, target: Path) -> None:
        path = Path(film["full_path"])
        new = root / target / path.name
        film["classification_folder"] = target.as_posix()
        if not path.is_file():
            plan.skipped.append(f"{path.name}: file not found")
        elif new.resolve() == path.resolve():
            plan.counters["already_placed"] += 1
        elif new in reserved or new.exists():
            plan.skipped.append(f"{path.name}: already exists in '{target.as_posix()}'")
        else:
            reserved.add(new)
            plan.moves.append(Move(film, path, new, target.as_posix()))

    source = source.resolve() if source else None
    for film in filter(is_film_row, rows):
        if source and not is_inside(film["full_path"], source):
            continue
        if film.get("origin_path"):  # being sorted as a duplicate
            plan.counters["sorting"] += 1
            continue
        if not status_usable(film["imdb_status"]):
            plan.counters["waiting"] += 1
            continue

        studios, entries = film_studios(film, lists)
        target = ambiguous = None
        if rules.tv_active and (production := rules.production(studios)):
            plan.counters["tv_movies"] += 1
            target, ambiguous = _tv_folder(film, production, entries.get(production), rules, choices)
            if ambiguous:
                plan.counters["ambiguous"] += 1
        elif rules.tv_mode:  # the other films are not concerned
            plan.counters["not_tv"] += 1
            target = Path(rules.tv_other_folder) if rules.tv_other_folder else None
        else:
            target, reason, ambiguous = _standard_folder(film, studios, rules, choices)
            if target is None:
                plan.counters[reason] += 1
        if ambiguous:
            plan.ambiguous.append(ambiguous)
        if target is not None:
            add(film, target)
    return plan


def is_classic(film: dict, min_votes: int, min_rating: float) -> bool:
    """At least min_votes votes AND a rating of at least min_rating (min_votes 0: feature off)."""
    if not min_votes:
        return False
    try:
        votes = int(film.get("votes") or 0)
        rating = float((film.get("rating") or "0").replace(",", "."))
    except ValueError:
        return False
    return votes >= min_votes and rating >= min_rating


def sync_classics(rows: list[dict], min_votes: int, min_rating: float) -> int:
    """Add or remove the "Classic" genre of the films. Returns the number of films changed."""
    changed = 0
    for film in filter(is_film_row, rows):
        genres = split_list(film.get("genres", ""))
        wanted = is_classic(film, min_votes, min_rating)
        if wanted == (GENRE_CLASSIC in genres):
            continue
        genres.append(GENRE_CLASSIC) if wanted else genres.remove(GENRE_CLASSIC)
        film["genres"] = ", ".join(genres)
        changed += 1
    return changed


def count_classics(rows: list[dict], min_votes: int, min_rating: float) -> int:
    return sum(is_classic(film, min_votes, min_rating) for film in filter(is_film_row, rows))


def statistics(rows: list[dict]) -> dict:
    """Studios, genres and genre pairs of the identified films, with their number of films."""
    studios, genres, pairs, total = Counter(), Counter(), Counter(), 0
    for film in filter(is_film_row, rows):
        if not film.get("imdb_id", "").strip():
            continue
        total += 1
        studios.update(separate_studios(film.get("studio", "")))
        names = sorted(set(split_list(film.get("genres", ""))), key=normalize)
        genres.update(names)
        pairs.update(combinations(names, 2))
    return {"films": total, "studios": studios, "genres": genres, "pairs": pairs}


def genre_suggestions(stats: dict, min_films: int) -> list[tuple[tuple[str, ...], int]]:
    """[((genre, ...), count)] for the genres and pairs of at least min_films films, most frequent first."""
    singles = [((genre,), count) for genre, count in stats["genres"].items() if count >= min_films]
    pairs = [(pair, count) for pair, count in stats["pairs"].items() if count >= min_films]
    return sorted(singles + pairs, key=lambda item: (-item[1], item[0]))
