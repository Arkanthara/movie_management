"""Classification rules: configuration, choice of the folder of each film, planning.

Not meant to be run: used by classify.py (command line) and by the graphical interface. It never moves
anything; it only computes where each film would go (the "plan").

Two modes ("mode" key of the configuration):
    "standard"   : by studio and/or by genre, optionally with TV movies kept apart;
    "tv_movies"  : only TV movies (Hallmark, Reel One Entertainment...) are organized.

Standard layout:  <Studio>/<Movies or Series>/<Category>/   (the studio and category levels are each optional)
TV movie layout:  <TV Movies>/<Production>/<Seasonal programming>/        Hallmark films found in the Hallmark list
                  <TV Movies>/<Production>/Series/<Series name>/          Hallmark films of a series
                  <TV Movies>/<Production>/<Category>/                    all the others (sorted by genre)

Where a film comes from is decided from several sources, in this order: the Wikipedia lists (Hallmark list, Disney
Channel list), the result of the website checks (tv_lookup.py: hallmarkchannel.com first, then studiotf1america.com),
then the studio column (Wikidata). A list or a website match counts as an extra "studio" of the film
("Hallmark", "Disney Channel", "Reel One Entertainment").

Categories have a PRIORITY (1 = strongest). A film goes to the matching category of strongest priority;
if several categories share that priority the film is "ambiguous" and the user chooses.
"""

import json
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from common import GENRE_CLASSIC, clean_name, extract_imdb_id, is_film_row, normalize, status_usable
from studios import DISTRIBUTOR_SUFFIX

CONFIG_NAME = "classification.json"
CHOICES_NAME = "classification_choices.json"
SERIES_FOLDER_TV = "Series"
HALLMARK = "Hallmark"

MAJOR_STUDIOS = [  # films of these studios are not looked up on the TV channel websites
    "Universal", "Warner Bros", "Walt Disney", "Disney", "Paramount", "Sony", "Columbia", "20th Century", "Twentieth Century", "Fox",
    "Metro-Goldwyn-Mayer", "MGM", "Lionsgate", "DreamWorks", "Pixar", "Marvel", "Lucasfilm", "Netflix", "Amazon", "Apple", "Miramax",
    "New Line", "TriStar", "Touchstone", "Focus Features", "Illumination", "Legendary", "HBO", "Orion", "Castle Rock", "Amblin",
]
SITE_CHECKS = [  # tried in this order: the first site that knows the film decides (Hallmark before Reel One)
    {"production": "Hallmark", "url": "https://www.hallmarkchannel.com/{slug}"},
    {"production": "Reel One Entertainment", "url": "https://www.studiotf1america.com/programming/{slug}/"},
]

DEFAULTS = {
    "config_version": 2,
    "mode": "standard",
    "by_studio": False,
    "by_genre": True,
    "studio_groups": [
        {"name": "Disney Channel", "studios": ["Disney Channel"]},   # more specific than "Disney": wins automatically
        {"name": "Disney", "studios": ["Disney", "Pixar", "Marvel Studios", "Lucasfilm"]},
        {"name": "DreamWorks", "studios": ["DreamWorks"]},
        {"name": "Warner Bros", "studios": ["Warner Bros", "New Line Cinema"]},
        {"name": "Universal", "studios": ["Universal Pictures", "Illumination"]},
    ],
    "other_studios": "leave",                  # leave | no_studio_folder | folder
    "other_studios_folder": "Other studios",
    "categories": [
        {"name": "Animation", "genres": ["Animation"], "match": "any", "priority": 1},
        {"name": "Action-Adventure", "genres": ["Action", "Adventure"], "match": "all", "priority": 1},
        {"name": "Romantic Comedy", "genres": ["Comedy", "Romance"], "match": "all", "priority": 1},
        {"name": "Action", "genres": ["Action"], "match": "any", "priority": 2},
        {"name": "Adventure", "genres": ["Adventure"], "match": "any", "priority": 2},
        {"name": "Family", "genres": ["Family"], "match": "any", "priority": 2},
        {"name": "Comedy", "genres": ["Comedy"], "match": "any", "priority": 2},
        {"name": "Romance", "genres": ["Romance"], "match": "any", "priority": 2},
        {"name": "Drama", "genres": ["Drama"], "match": "any", "priority": 2},
        {"name": "Thriller", "genres": ["Thriller", "Crime", "Mystery"], "match": "any", "priority": 2},
        {"name": "Horror", "genres": ["Horror"], "match": "any", "priority": 2},
        {"name": "Sci-Fi & Fantasy", "genres": ["Sci-Fi", "Fantasy"], "match": "any", "priority": 2},
    ],
    "default_category": "Other",
    "ambiguity": "ask",                        # ask | first
    "classics": {"min_votes": 0, "min_rating": 7.5},   # min_votes 0 = feature off
    "movies_folder": "Movies",
    "series_folder": "Series",
    "tv_movies": {
        "separate": False,                     # standard mode: keep TV movies apart
        "folder": "TV Movies",
        "productions": [
            {"name": "Hallmark", "studios": ["Hallmark"]},
            {"name": "Reel One Entertainment", "studios": ["Reel One"]},
            {"name": "Johnson Production Group", "studios": ["Johnson Production Group"]},
        ],
        "hallmark_list": "",                   # path of the Hallmark list (default: hallmark_movies.csv next to the inventory)
        "disney_list": "",                     # path of the Disney Channel list (default: disney_channel_movies.csv)
        "major_studios": MAJOR_STUDIOS,
        "site_checks": SITE_CHECKS,
        "series_by_programming": [],           # small series sorted by programming instead of Series/<name>
        "other_folder": "",                    # tv_movies mode: other films go here ("" = they stay where they are)
    },
}
MODES = ("standard", "tv_movies")
OTHER_STUDIOS = ("leave", "no_studio_folder", "folder")
AMBIGUITY = ("ask", "first")
MATCHES = ("any", "all")


class ConfigError(ValueError):
    """The configuration (or what the user entered) contains an error, explained in plain English."""


def default_priority(genres: list[str], match: str) -> int:
    """Default priority of a new category: combinations ("all" of 2+ genres) are more specific, so 1; others 2."""
    return 1 if match == "all" and len(genres) >= 2 else 2


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def merge_defaults(raw: dict) -> dict:
    """Full configuration: default values, replaced by those of `raw` (keys starting with "_" are ignored)."""
    config = json.loads(json.dumps(DEFAULTS))  # deep copy
    for key, value in raw.items():
        if key.startswith("_") or key not in config:
            continue
        if key in ("classics", "tv_movies") and isinstance(value, dict):
            config[key].update(value)
        else:
            config[key] = value
    if raw.get("config_version", 1) < 2:  # older file: add the "Disney Channel" group (it must come with the Disney Channel list)
        if not any(normalize(g.get("name", "")) == "disney channel" for g in config["studio_groups"]):
            config["studio_groups"].insert(0, {"name": "Disney Channel", "studios": ["Disney Channel"]})
        config["config_version"] = 2
    return config


def load_config(path: Path) -> dict:
    """Read the configuration (defaults if the file does not exist) and validate it."""
    raw = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            raise ConfigError(f"{path.name} is not valid JSON ({error}). A missing comma or quote is the usual cause.") from error
        if not isinstance(raw, dict):
            raise ConfigError(f"{path.name} must contain a JSON object {{ ... }}.")
    config = merge_defaults(raw)
    Rules(config)  # validates
    return config


def save_config(path: Path, config: dict) -> None:
    Rules(config)  # never write a malformed configuration
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def genre_key(genre: str) -> str:
    return normalize(genre)


def split_genres(text: str) -> list[str]:
    return [g.strip() for g in (text or "").split(",") if g.strip()]


def separate_studios(text: str) -> tuple[list[str], bool]:
    """"Pixar, Walt Disney Pictures" -> (["Pixar", "Walt Disney Pictures"], False). "(distrib.)" is removed and flagged."""
    text = (text or "").strip()
    suffix = DISTRIBUTOR_SUFFIX.strip()
    distributor = text.endswith(suffix)
    if distributor:
        text = text[: -len(suffix)]
    return [s.strip() for s in text.split(",") if s.strip()], distributor


class Rules:
    """Validated configuration, with the methods that decide the folder of a film."""

    def __init__(self, config: dict):
        self.config = config
        c = config
        for key, allowed in (("mode", MODES), ("other_studios", OTHER_STUDIOS), ("ambiguity", AMBIGUITY)):
            if c[key] not in allowed:
                raise ConfigError(f'"{key}" must be one of: {", ".join(allowed)}.')
        for key in ("by_studio", "by_genre"):
            if not isinstance(c[key], bool):
                raise ConfigError(f'"{key}" must be true or false.')
        for key in ("other_studios_folder", "default_category", "movies_folder", "series_folder"):
            if not isinstance(c[key], str):
                raise ConfigError(f'"{key}" must be a text.')

        self.studio_groups = self._groups(c["studio_groups"], "Studio group")
        self.major_keys = {normalize(s) for s in c["tv_movies"]["major_studios"]} - {""}
        self.site_checks = []
        for check in c["tv_movies"]["site_checks"]:
            if "{slug}" not in check.get("url", "") or not check.get("production"):
                raise ConfigError('Every site check needs a "production" and a "url" containing {slug}.')
            self.site_checks.append((check["production"], check["url"]))
        self.productions = self._groups(c["tv_movies"]["productions"], "TV production")
        self.categories: list[dict] = []
        for category in c["categories"]:
            name = clean_name(str(category.get("name", "")))
            genres = [g for g in category.get("genres", []) if str(g).strip()]
            if not name or not genres:
                raise ConfigError("Every category needs a name and at least one genre.")
            if category.get("match", "any") not in MATCHES:
                raise ConfigError(f'Category "{name}": match must be "any" or "all".')
            try:
                priority = int(category.get("priority", default_priority(genres, category.get("match", "any"))))
            except (TypeError, ValueError) as error:
                raise ConfigError(f'Category "{name}": the priority must be a number.') from error
            self.categories.append({"name": name, "keys": frozenset(genre_key(g) for g in genres), "match": category.get("match", "any"), "priority": priority})

        try:
            self.classic_votes = max(0, int(c["classics"]["min_votes"]))
            self.classic_rating = float(c["classics"]["min_rating"])
        except (TypeError, ValueError) as error:
            raise ConfigError('"classics": min_votes must be a whole number and min_rating a number (e.g. 7.5).') from error

        tv = c["tv_movies"]
        self.tv_folder = clean_name(tv["folder"] or "")
        self.tv_other_folder = clean_name(tv["other_folder"] or "")
        self.tv_separate = bool(tv["separate"])
        self.small_series = frozenset(normalize(s) for s in tv["series_by_programming"])
        self.tv_mode = c["mode"] == "tv_movies"
        self.tv_active = self.tv_mode or self.tv_separate
        self.by_studio = c["by_studio"] and not self.tv_mode
        self.by_genre = c["by_genre"] and not self.tv_mode

    @staticmethod
    def _groups(groups: list[dict], label: str) -> list[tuple[str, set[str]]]:
        result = []
        for group in groups:
            name = clean_name(str(group.get("name", "")))
            if not name:
                raise ConfigError(f"{label}: a name is required.")
            keys = {normalize(s) for s in group.get("studios", [])} | {normalize(name)}
            result.append((name, keys - {""}))
        return result

    def verify_ready(self) -> None:
        """Check that the configuration lets something be classified (called right before classifying)."""
        if not self.tv_mode and not (self.by_studio or self.by_genre or self.tv_separate):
            raise ConfigError('Nothing to do: tick "by studio", "by genre" or "keep TV movies apart".')
        if self.by_studio and not self.studio_groups:
            raise ConfigError("Sorting by studio is on but no studio group is defined.")
        if self.tv_active and not self.productions:
            raise ConfigError("TV movies are on but no TV production is defined.")

    # -- studios
    @staticmethod
    def _group_of(groups: list[tuple[str, set[str]]], studios: list[str], most_specific: bool) -> str | None:
        """Group with a name that appears (as whole words) in one of the studios of the film.

        most_specific=True: the group with the longest matching name wins, wherever it is in the list (so
        "Disney Channel" beats "Disney"). Otherwise the first group of the list wins (the order is the priority).
        """
        names = [f" {normalize(s)} " for s in studios]
        best, best_length = None, 0
        for group, keys in groups:
            length = max((len(k) for k in keys if any(f" {k} " in name for name in names)), default=0)
            if length and (best is None or (most_specific and length > best_length)):
                best, best_length = group, length
        return best

    def studio_group(self, studios: list[str]) -> str | None:
        return self._group_of(self.studio_groups, studios, most_specific=True)

    def production(self, studios: list[str]) -> str | None:
        return self._group_of(self.productions, studios, most_specific=False)

    def is_major(self, studios: list[str]) -> bool:
        """True if one of the studios is a major one (Universal, Warner Bros, Disney...)."""
        names = [f" {normalize(s)} " for s in studios]
        return any(f" {k} " in name for k in self.major_keys for name in names)

    # -- genres
    def film_genres(self, film: dict) -> frozenset[str]:
        return frozenset(genre_key(g) for g in split_genres(film.get("genres", "")))

    def possible_categories(self, genres: frozenset[str]) -> list[str]:
        """Names of the matching categories of strongest priority (several = ambiguous)."""
        matching = [c for c in self.categories if (c["keys"] <= genres if c["match"] == "all" else c["keys"] & genres)]
        if not matching:
            return []
        best = min(c["priority"] for c in matching)
        return [c["name"] for c in matching if c["priority"] == best]


def genres_signature(genres: frozenset[str]) -> str:
    return "+".join(sorted(genres))


# --------------------------------------------------------------------------
# "Classic" genre kept in the inventory
# --------------------------------------------------------------------------

def is_classic(film: dict, min_votes: int, min_rating: float) -> bool:
    """A great classic: at least min_votes votes AND a rating of at least min_rating (min_votes 0: feature off)."""
    if not min_votes:
        return False
    try:
        votes = int(film.get("votes") or 0)
        rating = float((film.get("rating") or "0").replace(",", "."))
    except ValueError:
        return False
    return votes >= min_votes and rating >= min_rating


def sync_classics(rows: list[dict], min_votes: int, min_rating: float) -> int:
    """Add the genre "Classic" to the genres column of the great classics and remove it from the others.

    Returns the number of rows modified. With min_votes = 0 the tag is removed everywhere.
    """
    changed = 0
    for film in filter(is_film_row, rows):
        genres = split_genres(film.get("genres", ""))
        wanted = is_classic(film, min_votes, min_rating)
        has = GENRE_CLASSIC in genres
        if wanted and not has:
            genres.append(GENRE_CLASSIC)
        elif has and not wanted:
            genres.remove(GENRE_CLASSIC)
        else:
            continue
        film["genres"] = ", ".join(genres)
        changed += 1
    return changed


def count_classics(rows: list[dict], min_votes: int, min_rating: float) -> int:
    return sum(is_classic(f, min_votes, min_rating) for f in filter(is_film_row, rows))


# --------------------------------------------------------------------------
# Choices of the user for ambiguous films
# --------------------------------------------------------------------------

def load_choices(path: Path) -> dict:
    """{"films": {imdb_id: folder}, "groups": {genres signature: folder}} (empty if the file does not exist)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"films": dict(data.get("films", {})), "groups": dict(data.get("groups", {}))}


def save_choices(path: Path, choices: dict) -> None:
    path.write_text(json.dumps(choices, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# The plan: where each film goes
# --------------------------------------------------------------------------

class Move(NamedTuple):
    film: dict
    old: Path
    new: Path
    label: str  # relative folder, for display


class Ambiguous(NamedTuple):
    film: dict
    genres: str          # genres of the film, as written in the inventory
    signature: str       # genres signature (to remember a choice valid for the whole combination)
    candidates: list[str]


class Plan:
    def __init__(self):
        self.moves: list[Move] = []
        self.ambiguous: list[Ambiguous] = []
        self.skipped: list[str] = []     # files with a problem (not found, already exists...)
        self.counters: Counter = Counter()
        self.notes: list[str] = []


def _category(film: dict, rules: Rules, choices: dict) -> tuple[str | None, Ambiguous | None]:
    """(category folder, None) or (None, ambiguous film to settle)."""
    genres = rules.film_genres(film)
    possible = rules.possible_categories(genres)
    if not possible:
        return clean_name(rules.config["default_category"]) or "Other", None
    if len(possible) == 1:
        return possible[0], None
    signature, imdb_id = genres_signature(genres), extract_imdb_id(film["imdb_id"])
    for chosen in (choices["films"].get(imdb_id), choices["groups"].get(signature)):
        if chosen in possible:
            return chosen, None
    if rules.config["ambiguity"] == "first":
        return possible[0], None
    return None, Ambiguous(film, film.get("genres", ""), signature, possible)


def _standard_folder(film: dict, studios: list[str], rules: Rules, choices: dict) -> tuple[Path | None, str, Ambiguous | None]:
    """(folder, reason if none, ambiguous film). Reasons: other_studio, ambiguous, not_concerned."""
    if not (rules.by_studio or rules.by_genre):
        return None, "not_concerned", None
    parts = []
    if rules.by_studio:
        group = rules.studio_group(studios) if studios else None
        if group:
            parts.append(group)
        elif rules.config["other_studios"] == "folder" and clean_name(rules.config["other_studios_folder"]):
            parts.append(clean_name(rules.config["other_studios_folder"]))
        elif not (rules.config["other_studios"] == "no_studio_folder" and rules.by_genre):
            return None, "other_studio", None
    type_folder = clean_name(rules.config["series_folder"] if film.get("episode") else rules.config["movies_folder"])
    if type_folder:  # "Movies / Series" level, removed if empty
        parts.append(type_folder)
    if rules.by_genre:
        category, ambiguous = _category(film, rules, choices)
        if category is None:
            return None, "ambiguous", ambiguous
        parts.append(category)
    return (Path(*parts) if parts else None), "", None


def _tv_folder(film: dict, production: str, entry: dict | None, rules: Rules, choices: dict) -> tuple[Path | None, Ambiguous | None]:
    """Folder of a TV movie: <TV folder>/<production>/<programming | Series/<name> | category>."""
    base = Path(rules.tv_folder) / production if rules.tv_folder else Path(production)
    if entry:
        series, programming = clean_name(entry.get("series", "")), clean_name(entry.get("seasonal_programming", ""))
        if series and (normalize(entry["series"]) not in rules.small_series or not programming):
            return base / SERIES_FOLDER_TV / series, None
        if programming:
            return base / programming, None
    category, ambiguous = _category(film, rules, choices)
    return (base / category if category else None), ambiguous


def film_studios(film: dict, lists: dict) -> tuple[list[str], dict]:
    """Studios of a film, as used for classification, and its entries in the Wikipedia lists.

    The studios are, in this order: the lists the film is in ("Hallmark", "Disney Channel"), the production found by
    the website checks (tv_production column), then the studio column. Returns (studios, {list name: entry}).
    """
    entries = {name: entry for name, tv_list in lists.items() if (entry := tv_list.lookup(film))}
    checked = [film["tv_production"]] if film.get("tv_production") else []
    return list(entries) + checked + separate_studios(film.get("studio", ""))[0], entries


def make_plan(rows: list[dict], rules: Rules, root: Path, lists: dict | None = None, choices: dict | None = None,
              source: Path | None = None) -> Plan:
    """Compute the move of every film of the inventory. Touches no file.

    `lists` is {production name: tv_lists.TvList} (Hallmark, Disney Channel), or None. Also fills the
    classification_folder column of the rows concerned (in memory).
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
        path = Path(film["full_path"])
        if source and source not in path.resolve().parents:
            continue
        if film.get("origin_path"):  # being sorted by manage_duplicates.py
            plan.counters["sorting"] += 1
            continue
        if not status_usable(film["imdb_status"]):
            plan.counters["waiting"] += 1
            continue

        studios, entries = film_studios(film, lists)
        production = rules.production(studios) if rules.tv_active else None
        if production:
            plan.counters["tv_movies"] += 1
            target, ambiguous = _tv_folder(film, production, entries.get(production), rules, choices)
            if ambiguous:
                plan.ambiguous.append(ambiguous)
                plan.counters["ambiguous"] += 1
            elif target:
                add(film, target)
        elif rules.tv_mode:  # TV movie mode: the other films are not concerned
            plan.counters["not_tv"] += 1
            if rules.tv_other_folder:
                add(film, Path(rules.tv_other_folder))
        else:
            target, reason, ambiguous = _standard_folder(film, studios, rules, choices)
            if ambiguous:
                plan.ambiguous.append(ambiguous)
            if target is None:
                plan.counters[reason] += 1
            else:
                add(film, target)
    return plan


# --------------------------------------------------------------------------
# Statistics and suggestions (help for the configuration)
# --------------------------------------------------------------------------

def statistics(rows: list[dict]) -> dict:
    """Studios, genres and genre pairs of the inventory, with their number of films."""
    studios, genres, pairs, total = Counter(), Counter(), Counter(), 0
    for film in filter(is_film_row, rows):
        if not film.get("imdb_id", "").strip():
            continue
        total += 1
        studios.update(separate_studios(film.get("studio", ""))[0])
        names = sorted(set(split_genres(film.get("genres", ""))), key=genre_key)
        genres.update(names)
        pairs.update(combinations(names, 2))
    return {"films": total, "studios": studios, "genres": genres, "pairs": pairs}


def genre_suggestions(stats: dict, min_films: int) -> list[tuple[tuple[str, ...], int]]:
    """Genres and genre pairs that concern at least min_films films: [((genre, ...), count)], most frequent first."""
    singles = [((genre,), n) for genre, n in stats["genres"].items() if n >= min_films]
    pairs = [(pair, n) for pair, n in stats["pairs"].items() if n >= min_films]
    return sorted(singles + pairs, key=lambda item: (-item[1], item[0]))
