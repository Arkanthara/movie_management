# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Texts, titles and the standard film file name.

"French title - English title (year) S01E04 [audio languages] [SUB subtitle languages].ext"
"""

import json
import re
import unicodedata

# Tracked languages: display name -> (short code used in file names, ISO 639 codes found in video files).
# The order is the display order. To track one more language, add a line here.
KNOWN_LANGUAGES = {
    "French": ("fr", {"fr", "fra", "fre"}),
    "English": ("en", {"en", "eng"}),
    "German": ("de", {"de", "deu", "ger"}),
}
SUBTITLE_TAG = "SUB"
# A film with English audio and no French track is named "English title - French title".
ENGLISH_FIRST_IF_NO_FRENCH_AUDIO = True

# Letters that Unicode decomposition cannot convert: "Cœur" must equal "coeur".
LIGATURES = str.maketrans(
    {"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D"}
)


def normalize(text: str) -> str:
    """Lower case, no accents, no punctuation: used to compare two texts."""
    ascii_text = unicodedata.normalize("NFKD", text.translate(LIGATURES)).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text.lower().replace("&", " and ")).split())


def clean_name(name: str) -> str:
    """Remove what is forbidden in file and folder names, and the separators of the film name format."""
    name = re.sub(r'[:"?*<>|\[\]]', "", name)
    name = re.sub(r"[/\\]", " ", name)
    name = re.sub(r"\s+-\s+", " ", name)
    return " ".join(name.split()).strip(". ")


def split_list(text: str) -> list[str]:
    """ "Comedy, Romance" -> ["Comedy", "Romance"]."""
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def film_titles(film: dict) -> list[str]:
    """All known IMDb titles without repetition: English variants first, then French, then other languages."""
    try:
        aliases = json.loads(film.get("title_aliases", "") or "{}")
    except (TypeError, ValueError):
        aliases = {}
    if not isinstance(aliases, dict):
        aliases = {}

    def of_language(language: str) -> list:
        value = aliases.get(language, [])
        return value if isinstance(value, list) else [value] if isinstance(value, str) else []

    ordered = [*of_language("en"), film.get("title_en", ""), *of_language("fr"), film.get("title_fr", "")]
    ordered += [title for language in aliases if language not in ("en", "fr") for title in of_language(language)]
    titles = {}
    for title in (str(title or "").strip() for title in ordered):
        if key := normalize(title):
            titles.setdefault(key, title)
    return list(titles.values())


def _compose(film: dict, titles: list[str], include_year: bool = True) -> str:
    """ "Title - Other title (year) S01E04", identical titles appearing once."""
    unique = {}
    for title in filter(None, map(clean_name, filter(None, titles))):
        unique.setdefault(normalize(title) or title.casefold(), title)  # casefold: non-Latin titles
    name = " - ".join(unique.values())
    if include_year and film.get("year"):
        name += f" ({film['year']})"
    if film.get("episode"):  # TV episode: keeps all episodes from having the same name
        name += f" {film['episode']}"
    return name


def base_name(film: dict) -> str:
    """Name without languages or extension, French title first unless only the English audio is there."""
    audio = split_list(film.get("audio_languages", ""))
    english_first = ENGLISH_FIRST_IF_NO_FRENCH_AUDIO and "English" in audio and "French" not in audio
    titles = [film["title_fr"], film["title_en"]]
    return _compose(film, titles[::-1] if english_first else titles)


def language_codes(language_names: str) -> str:
    """ "French, English" (inventory column) -> "fr+en"."""
    return "+".join(KNOWN_LANGUAGES[name][0] for name in split_list(language_names) if name in KNOWN_LANGUAGES)


def build_name(film: dict, extension: str, titles: list[str] | None = None, include_year: bool = True) -> str:
    """Standard file name. Without `titles`, the French and English ones of the film are used."""
    name = base_name(film) if titles is None else _compose(film, titles, include_year)
    if audio := language_codes(film["audio_languages"]):
        name += f" [{audio}]"
    if subtitles := language_codes(film["subtitles"]):
        name += f" [{SUBTITLE_TAG} {subtitles}]"
    return name + extension
