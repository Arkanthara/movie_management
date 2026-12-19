"""Analysis of a video file name: which title, year and episode should be searched in IMDb.

Not meant to be run: used by find_imdb_ids.py.

Recognised names: besides clean names ("Inception (2010).mkv"), the "noise" added by replay and
YouTube sites is ignored ("Heart of the Country _ TF1+.mp4", "... # Full movie HD"): anything after a
" _ ", " # " or " | " separator is dropped. A TV episode ("My Show - S01 E04 - The Choice _ TF1+.mp4")
gives the show title and the episode number. Names with two titles are understood too:
"Titre français - English title (2015)" and "Titre français (English title).mp4".
"""

import re
from pathlib import Path
from typing import NamedTuple

from common import normalize

# Title search inside the file name (fallback when the strict search fails).
MAX_NAME_WORDS = 20       # only the first 20 words of the name are examined (the title is usually first)
MAX_TITLE_WORDS = 8       # maximum length of a searched title, in words
MIN_SINGLE_WORD_LETTERS = 4   # a one-word title needs 4+ letters ("Inception" yes, "It" no)
# Words that alone do not make a title (vocabulary of replay / YouTube sites).
NOISE_WORDS = {
    "film", "complet", "francais", "en", "hd", "full", "movie", "tf1", "replay", "romance",
    "vf", "vostfr", "episode", "partie", "saison",
}
# Words that make a parenthetical a version/quality remark rather than an alternative title.
VERSION_WORDS = NOISE_WORDS | {
    "cut", "edition", "extended", "unrated", "directors", "director", "remastered", "uncut", "version", "special",
    "theatrical", "final", "restored", "imax", "3d", "dubbed", "part", "partie", "vol", "volume", "collection", "multi",
    "one", "two", "three", "four", "five", "six", "ii", "iii", "iv", "v", "vi", "uno", "deux", "trois", "s",
}

# Start of technical mentions in a file name (quality, codec, source...).
RE_TECH_WORDS = re.compile(
    r"\b(?:\d{3,4}p|4k|uhd|blu-?ray|brrip|bdrip|web-?rip|web-?dl|dvdrip|hdtv|hdrip|hd"
    r"|[xh] ?26[45]|hevc|xvid|remux|multi|vostfr|truefrench|subfrench"
    r"|film complet|t[ée]l[ée]film|en fran[cç]ais|full movie|tf1\+?|6play)(?!\w)",
    re.IGNORECASE,
)
# Separator between the title and the "noise" added by replay / YouTube sites: " _ TF1+", " # Full movie HD",
# " | M6", " #romance". Underscores glued to words (The_Sorcerers_Apprentice) are not concerned.
RE_SITE_SEPARATOR = re.compile(r"\s+[_#|]+(?:\s+|$)|\s+#\w+")
RE_EPISODE = re.compile(r"\bS(\d{1,2})[\s._-]*E(\d{1,3})\b|\b(\d{1,2})x(\d{2})\b", re.IGNORECASE)  # "S01 E04", "S01E04", "1x04"
RE_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
RE_SQUARE_BRACKETS = re.compile(r"\[[^\]]*\]")  # e.g. [fr+en]
RE_TITLE_SEPARATOR = re.compile(r"\s+-\s+")      # " - " between two titles
RE_TRAILING_PARENTHESES = re.compile(r"^(?P<main>.+?)\s*\((?P<alt>[^()]*[^\W\d_][^()]*)\)\s*$")  # "Main title (Alternative title)"
DECORATIVE_CHARS = " ()[]-"


class ParsedName(NamedTuple):
    """What is known about a film to search for: titles, years, episode."""
    titles: list[str]        # titles to try, in order
    years: tuple[int, ...]   # probable years (empty if unknown)
    episode: str             # "S01E04" if the file is a TV episode, else ""


def _cut(text: str, position: int) -> str:
    """Text before `position`, without the opening bracket or dash left dangling (e.g. "Title (" before "(2016)")."""
    return text[:position].rstrip(" ([-")


def _split_alternative_title(text: str) -> tuple[str, str | None]:
    """"Coeur volé (Steal Your Heart)" -> ("Coeur volé", "Steal Your Heart"). Version remarks such as
    "(Director's Cut)" are dropped and no alternative title is returned."""
    match = RE_TRAILING_PARENTHESES.match(text)
    if not match:
        return text, None
    alternative = match.group("alt").strip()
    words = normalize(alternative).split()
    if not words or all(w in VERSION_WORDS or w.isdigit() for w in words) or RE_TECH_WORDS.search(alternative):
        return match.group("main").strip(), None
    return match.group("main").strip(), alternative


def parse_filename(file_name: str) -> ParsedName:
    """Extract possible titles, probable year and episode number from a file name.

    "Inception.2010.1080p.BluRay.x264-GRP.mkv"          -> titles ["Inception"], years (2010,)
    "Heart of the Country _ TF1+.mp4"                   -> titles ["Heart of the Country"]
    "Coeur volé (Steal Your Heart).mp4"                 -> titles ["Coeur volé", "Steal Your Heart"]
    "Le cœur a ses raisons - S01 E04 - Le choix _ TF1+" -> titles ["Le cœur a ses raisons"], episode "S01E04"

    Format "French title - English title - TV program (year) [languages]": the full title is returned
    first, then the first two pieces separated by " - " (the 3rd piece, the TV program, is ignored).
    """
    stem = Path(file_name).stem
    text = RE_SITE_SEPARATOR.split(stem, maxsplit=1)[0].strip() or stem  # everything after " _ ", " # ", " | " is site noise
    text = re.sub(r"[._]", " ", text)

    episode = ""  # TV episode: the searched title is the one before the episode number
    mark = RE_EPISODE.search(text)
    if mark and text[: mark.start()].strip(DECORATIVE_CHARS):
        season = mark.group(1) or mark.group(3)
        number = mark.group(2) or mark.group(4)
        episode = f"S{int(season):02d}E{int(number):02d}"
        text = _cut(text, mark.start())

    year = None
    years = list(RE_YEAR.finditer(text))
    if years and text[: years[-1].start()].strip(DECORATIVE_CHARS):  # last year, unless it is the whole title ("1917.mkv")
        year = int(years[-1].group())
        text = _cut(text, years[-1].start())

    tech = RE_TECH_WORDS.search(text)
    if tech and text[: tech.start()].strip(DECORATIVE_CHARS):
        text = _cut(text, tech.start())

    full_title = RE_SQUARE_BRACKETS.sub(" ", text).strip(" -[]")
    main, alternative = _split_alternative_title(full_title.strip())
    if alternative:
        titles = [main, alternative]
    else:
        main = main.strip(DECORATIVE_CHARS)
        pieces = [p.strip(DECORATIVE_CHARS) for p in RE_TITLE_SEPARATOR.split(main)]
        titles = [main] + (pieces[:2] if len(pieces) > 1 else [])
    return ParsedName([t for t in titles if t], (year,) if year else (), episode)


def name_ngrams(file_name: str) -> list[str]:
    """All word sequences of the file name, longest first.

    "Inception_blabla_h34..lkjf.mp4" -> ["inception blabla h34 lkjf", ..., "inception", ...]
    For equal length, the sequence closest to the start comes first. A one-word title is only accepted
    at the start of the name (otherwise "love" or "home" in the middle of a name would match anything).
    """
    words = normalize(Path(file_name).stem).split()[:MAX_NAME_WORDS]
    sequences = []
    for start in range(len(words)):
        for length in range(1, min(MAX_TITLE_WORDS, len(words) - start) + 1):
            sequence = words[start:start + length]
            if all(word in NOISE_WORDS for word in sequence):
                continue
            if length == 1 and (start > 0 or len(sequence[0]) < MIN_SINGLE_WORD_LETTERS):
                continue
            sequences.append((length, start, " ".join(sequence)))
    sequences.sort(key=lambda s: (-s[0], s[1]))
    return [text for _, _, text in sequences]
