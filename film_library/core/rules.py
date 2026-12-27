# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Classification settings (classification.json) and the decisions they drive.

Two modes:
    "standard":  <Studio>/<Movies or Series>/<Category>/   (studio and category levels are optional)
    "tv_movies": <TV Movies>/<Production>/<programming | Series/<name> | category>/

Categories have a priority (1 = strongest). A film matching several categories of the same strongest
priority is "ambiguous" and the user chooses.
"""

import json
from pathlib import Path

from film_library.core.files import read_json, write_json
from film_library.core.naming import clean_name, normalize, split_list

CONFIG_NAME = "classification.json"
CHOICES_NAME = "classification_choices.json"
SERIES_FOLDER_TV = "Series"
HALLMARK, DISNEY_CHANNEL = "Hallmark", "Disney Channel"
DISTRIBUTOR_SUFFIX = " (distrib.)"  # in the studio column when only the distributor is known

MAJOR_STUDIOS = [  # their films are not looked up on the TV channel websites
    "Universal", "Warner Bros", "Walt Disney", "Disney", "Paramount", "Sony", "Columbia", "20th Century",
    "Twentieth Century", "Fox", "Metro-Goldwyn-Mayer", "MGM", "Lionsgate", "DreamWorks", "Pixar", "Marvel",
    "Lucasfilm", "Netflix", "Amazon", "Apple", "Miramax", "New Line", "TriStar", "Touchstone", "Focus Features",
    "Illumination", "Legendary", "HBO", "Orion", "Castle Rock", "Amblin",
]  # fmt: skip
SITE_CHECKS = [  # in this order: the first site that knows the film decides
    {"production": HALLMARK, "url": "https://www.hallmarkchannel.com/{slug}"},
    {"production": "Reel One Entertainment", "url": "https://www.studiotf1america.com/programming/{slug}/"},
]


def _group(name: str, *studios: str) -> dict:
    return {"name": name, "studios": list(studios) or [name]}


def _category(name: str, genres: list[str], priority: int = 2, match: str = "any") -> dict:
    return {"name": name, "genres": genres, "match": match, "priority": priority}


DEFAULTS = {
    "config_version": 2,
    "mode": "standard",
    "by_studio": False,
    "by_genre": True,
    "studio_groups": [
        _group(DISNEY_CHANNEL),  # longer name than "Disney": wins
        _group("Disney", "Disney", "Pixar", "Marvel Studios", "Lucasfilm"),
        _group("DreamWorks"),
        _group("Warner Bros", "Warner Bros", "New Line Cinema"),
        _group("Universal", "Universal Pictures", "Illumination"),
    ],
    "other_studios": "leave",  # leave | no_studio_folder | folder
    "other_studios_folder": "Other studios",
    "categories": [
        _category("Animation", ["Animation"], 1),
        _category("Action-Adventure", ["Action", "Adventure"], 1, "all"),
        _category("Romantic Comedy", ["Comedy", "Romance"], 1, "all"),
        *(_category(genre, [genre]) for genre in ("Action", "Adventure", "Family", "Comedy", "Romance", "Drama")),
        _category("Thriller", ["Thriller", "Crime", "Mystery"]),
        _category("Horror", ["Horror"]),
        _category("Sci-Fi & Fantasy", ["Sci-Fi", "Fantasy"]),
    ],
    "default_category": "Other",
    "ambiguity": "ask",  # ask | first
    "classics": {"min_votes": 0, "min_rating": 7.5},  # min_votes 0 = feature off
    "movies_folder": "Movies",
    "series_folder": "Series",
    "tv_movies": {
        "separate": False,  # standard mode: keep TV movies apart
        "folder": "TV Movies",
        "productions": [
            _group(HALLMARK),
            _group("Reel One Entertainment", "Reel One"),
            _group("Johnson Production Group"),
        ],
        "hallmark_list": "",  # default: hallmark_movies.csv next to the inventory
        "disney_list": "",  # default: disney_channel_movies.csv
        "major_studios": MAJOR_STUDIOS,
        "site_checks": SITE_CHECKS,
        "series_by_programming": [],  # small series sorted by programming instead of Series/<name>
        "other_folder": "",  # tv_movies mode: where the other films go ("" = they stay)
    },
}
CHOICES = {
    "mode": ("standard", "tv_movies"),
    "other_studios": ("leave", "no_studio_folder", "folder"),
    "ambiguity": ("ask", "first"),
}
MATCHES = ("any", "all")


class ConfigError(ValueError):
    """The configuration (or what the user entered) is wrong, explained in plain English."""


def default_priority(genres: list[str], match: str) -> int:
    """Combinations are more specific than single genres."""
    return 1 if match == "all" and len(genres) >= 2 else 2


def merge_defaults(raw: dict) -> dict:
    """Default configuration overridden by `raw` (keys starting with "_" are ignored)."""
    config = json.loads(json.dumps(DEFAULTS))  # deep copy
    for key, value in raw.items():
        if key.startswith("_") or key not in config:
            continue
        if key in ("classics", "tv_movies") and isinstance(value, dict):
            config[key].update(value)
        else:
            config[key] = value
    if raw.get("config_version", 1) < 2:  # older file: add the group that goes with the Disney Channel list
        if not any(normalize(g.get("name", "")) == "disney channel" for g in config["studio_groups"]):
            config["studio_groups"].insert(0, _group(DISNEY_CHANNEL))
        config["config_version"] = 2
    return config


def load_config(path: Path | None) -> dict:
    """Read and validate the configuration (defaults if there is no file)."""
    raw = {}
    if path and path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as error:
            message = f"{path.name} is not valid JSON ({error}). A missing comma or quote is the usual cause."
            raise ConfigError(message) from error
        if not isinstance(raw, dict):
            raise ConfigError(f"{path.name} must contain a JSON object {{ ... }}.")
    config = merge_defaults(raw)
    Rules(config)  # validates
    return config


def save_config(path: Path, config: dict) -> None:
    Rules(config)  # never write a malformed configuration
    write_json(path, config, indent=2)


def load_choices(path: Path) -> dict:
    """The user's answers for ambiguous films: {"films": {imdb_id: folder}, "groups": {genres: folder}}."""
    data = read_json(path, {})
    return {"films": dict(data.get("films", {})), "groups": dict(data.get("groups", {}))}


def save_choices(path: Path, choices: dict) -> None:
    write_json(path, choices, indent=2, sort_keys=True)


def _groups(groups: list[dict], label: str) -> list[tuple[str, set[str]]]:
    """[(folder name, normalized studio names)]."""
    result = []
    for group in groups:
        name = clean_name(str(group.get("name", "")))
        if not name:
            raise ConfigError(f"{label}: a name is required.")
        keys = {normalize(studio) for studio in group.get("studios", [])} | {normalize(name)}
        result.append((name, keys - {""}))
    return result


def _category_rule(category: dict) -> dict:
    name = clean_name(str(category.get("name", "")))
    genres = [genre for genre in category.get("genres", []) if str(genre).strip()]
    match = category.get("match", "any")
    if not name or not genres:
        raise ConfigError("Every category needs a name and at least one genre.")
    if match not in MATCHES:
        raise ConfigError(f'Category "{name}": match must be "any" or "all".')
    try:
        priority = int(category.get("priority", default_priority(genres, match)))
    except (TypeError, ValueError) as error:
        raise ConfigError(f'Category "{name}": the priority must be a number.') from error
    return {"name": name, "keys": frozenset(map(normalize, genres)), "match": match, "priority": priority}


def _matching_studios(keys: set[str], studios: list[str]) -> list[str]:
    """Keys that appear, as whole words, in one of the studio names."""
    names = [f" {normalize(studio)} " for studio in studios]
    return [key for key in keys if any(f" {key} " in name for name in names)]


class Rules:
    """A validated configuration, with the methods that decide where a film belongs."""

    def __init__(self, config: dict):
        self.config = config
        for key, allowed in CHOICES.items():
            if config[key] not in allowed:
                raise ConfigError(f'"{key}" must be one of: {", ".join(allowed)}.')
        for key in ("by_studio", "by_genre"):
            if not isinstance(config[key], bool):
                raise ConfigError(f'"{key}" must be true or false.')
        for key in ("other_studios_folder", "default_category", "movies_folder", "series_folder"):
            if not isinstance(config[key], str):
                raise ConfigError(f'"{key}" must be a text.')

        tv = config["tv_movies"]
        self.studio_groups = _groups(config["studio_groups"], "Studio group")
        self.major_keys = {normalize(studio) for studio in tv["major_studios"]} - {""}
        self.site_checks = []
        for check in tv["site_checks"]:
            if "{slug}" not in check.get("url", "") or not check.get("production"):
                raise ConfigError('Every site check needs a "production" and a "url" containing {slug}.')
            self.site_checks.append((check["production"], check["url"]))
        self.productions = _groups(tv["productions"], "TV production")
        self.categories = [_category_rule(category) for category in config["categories"]]
        try:
            self.classic_votes = max(0, int(config["classics"]["min_votes"]))
            self.classic_rating = float(config["classics"]["min_rating"])
        except (TypeError, ValueError) as error:
            message = '"classics": min_votes must be a whole number and min_rating a number (e.g. 7.5).'
            raise ConfigError(message) from error

        self.tv_folder = clean_name(tv["folder"] or "")
        self.tv_other_folder = clean_name(tv["other_folder"] or "")
        self.small_series = frozenset(map(normalize, tv["series_by_programming"]))
        self.tv_mode = config["mode"] == "tv_movies"
        self.tv_active = self.tv_mode or bool(tv["separate"])
        self.by_studio = config["by_studio"] and not self.tv_mode
        self.by_genre = config["by_genre"] and not self.tv_mode

    def verify_ready(self) -> None:
        """Check that something can be classified."""
        if not (self.by_studio or self.by_genre or self.tv_active):
            raise ConfigError('Nothing to do: tick "by studio", "by genre" or "keep TV movies apart".')
        if self.by_studio and not self.studio_groups:
            raise ConfigError("Sorting by studio is on but no studio group is defined.")
        if self.tv_active and not self.productions:
            raise ConfigError("TV movies are on but no TV production is defined.")

    def studio_group(self, studios: list[str]) -> str | None:
        """The most specific group wins ("Disney Channel" beats "Disney"), whatever the order."""
        lengths = [
            (max(map(len, _matching_studios(keys, studios)), default=0), name) for name, keys in self.studio_groups
        ]
        length, name = max(lengths, key=lambda item: item[0], default=(0, None))
        return name if length else None

    def production(self, studios: list[str]) -> str | None:
        """The first production of the list wins: its order is the priority."""
        return next((name for name, keys in self.productions if _matching_studios(keys, studios)), None)

    def is_major(self, studios: list[str]) -> bool:
        return bool(_matching_studios(self.major_keys, studios))

    @staticmethod
    def film_genres(film: dict) -> frozenset[str]:
        return frozenset(map(normalize, split_list(film.get("genres", ""))))

    def possible_categories(self, genres: frozenset[str]) -> list[str]:
        """Matching categories of strongest priority (several = ambiguous)."""
        matching = [c for c in self.categories if (c["keys"] <= genres if c["match"] == "all" else c["keys"] & genres)]
        best = min((c["priority"] for c in matching), default=None)
        return [c["name"] for c in matching if c["priority"] == best]
