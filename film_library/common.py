"""Shared helpers for every script (inventory, IMDb, renaming, duplicates, classification).

Not meant to be run: it just has to stay in the same folder as the scripts.
"""

import csv
import gzip
import io
import json
import re
import struct
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts", ".flv", ".webm"}
TSV_PROGRESS_INTERVAL = 100_000

# Tracked languages: display name -> (short code used in file names, ISO 639-1 / 639-2 (B and T) codes found in video files).
# The order is the display order. To track one more language, add a line here.
KNOWN_LANGUAGES = {
    "French": ("fr", {"fr", "fra", "fre"}),
    "English": ("en", {"en", "eng"}),
    "German": ("de", {"de", "deu", "ger"}),
}

# Genres used by IMDb, plus "Classic" (added by this program to films with many votes and a high rating).
GENRE_CLASSIC = "Classic"
IMDB_GENRES = [
    "Action", "Adult", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary", "Drama", "Family",
    "Fantasy", "Film-Noir", "Game-Show", "History", "Horror", "Music", "Musical", "Mystery", "News", "Reality-TV",
    "Romance", "Sci-Fi", "Short", "Sport", "Talk-Show", "Thriller", "War", "Western",
]

RE_IMDB_ID = re.compile(r"tt\d{7,9}", re.IGNORECASE)  # "tt" followed by 7 to 9 digits

# Recycle-bin / system folders that are never scanned nor touched (compared in lower case).
# A film inside one of them stays there. Covers Windows, macOS, Linux and Synology / QNAP NAS.
TRASH_FOLDERS = {"$recycle.bin", "recycler", "recycled", "system volume information", "#recycle", "@recycle", ".trash", ".trashes", ".recycle"}

# In file names: [fr+en] = audio languages, [SUB fr+de] = subtitle languages.
SUBTITLE_TAG = "SUB"
# A film whose audio is English only (no French track) is named "English title - French title (year)":
# the French title does not come first on a file that is not in French. Set to False to always put French first.
ENGLISH_FIRST_IF_NO_FRENCH_AUDIO = True

# imdb_status values. Only "automatic" and "verified" are reliable enough to rename or move a film.
STATUS_AUTO, STATUS_CHECK, STATUS_VERIFIED = "automatic", "to check", "verified"
USABLE_STATUSES = {"automatic", "verified"}

# --------------------------------------------------------------------------
# Older CSV files (French column names and values) are upgraded when they are read.
# --------------------------------------------------------------------------
LEGACY_COLUMNS = {
    "dossier": "folder", "nom": "name", "chemin_complet": "full_path", "taille_mo": "size_mb",
    "langues_audio": "audio_languages", "autres_langues_audio": "other_audio_languages",
    "sous_titres": "subtitles", "autres_sous_titres": "other_subtitles",
    "statut_imdb": "imdb_status", "imdb_id_precedent": "previous_imdb_id", "raison": "reason",
    "autres_candidats": "other_candidates", "titre_fr": "title_fr", "titre_en": "title_en", "annee": "year",
    "emplacement_origine": "origin_path", "note": "rating", "dossier_classement": "classification_folder", "ancien_chemin": "old_path", "nouveau_chemin": "new_path",
    "action": "action", "depuis": "from", "vers": "to", "film": "film", "fichier": "file",
    "chemin_origine": "origin_path", "emplacement_actuel": "current_path", "dossier_origine": "origin_folder",
}
LEGACY_VALUES = {
    "imdb_status": {"automatique": "automatic", "à vérifier": "to check", "vérifié": "verified"},
    "type": {"fichier": "file", "dossier": "folder"},
    "action": {"remis": "restored", "supprimé": "deleted"},
}
LEGACY_LANGUAGE_NAMES = {"français": "French", "anglais": "English", "allemand": "German", "indéterminée": "undetermined"}
LEGACY_GENRES = {  # genres were stored in French by older versions
    "Aventure": "Adventure", "Biographie": "Biography", "Comédie": "Comedy", "Policier": "Crime", "Documentaire": "Documentary",
    "Drame": "Drama", "Famille": "Family", "Fantastique": "Fantasy", "Film noir": "Film-Noir", "Jeu télévisé": "Game-Show",
    "Histoire": "History", "Horreur": "Horror", "Musique": "Music", "Comédie musicale": "Musical", "Mystère": "Mystery",
    "Actualités": "News", "Téléréalité": "Reality-TV", "Science-fiction": "Sci-Fi", "Court métrage": "Short", "Guerre": "War",
    "Adulte": "Adult", "Classique": "Classic",
}
LANGUAGE_COLUMNS = ("audio_languages", "other_audio_languages", "subtitles", "other_subtitles")


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS


def is_trash_folder(name: str) -> bool:
    """True if this folder name is a recycle bin (e.g. $RECYCLE.BIN, .Trash-1000, #recycle)."""
    lower = name.lower()
    return lower in TRASH_FOLDERS or lower.startswith(".trash-")


def in_trash(path) -> bool:
    """True if the path is, or is inside, a recycle-bin folder."""
    return any(is_trash_folder(part) for part in Path(path).parts)


def is_film_row(row: dict) -> bool:
    """Inventory row that is a video file outside the recycle bins (the only rows the steps work on)."""
    return (
        row.get("type", "file") == "file" and is_video(Path(row.get("name", "")))
        and not in_trash(row.get("full_path", ""))
    )


def remove_empty_dirs(folders, protected=(), limit=None, apply=True, removed_files=()) -> list[Path]:
    """Remove the given folders if empty, then walk up while the parent folder is empty too.

    - protected: folders that must never be removed (destinations...).
    - limit: the library folder. Never removed, and we never go above it. Without a limit, only the
      given folders are removed (not their parents).
    - apply=False: simulation. `removed_files` = files about to be moved, i.e. considered already gone.
    Returns the folders removed (or that would be).
    """
    protected = {Path(p).resolve() for p in protected if p}
    limit = Path(limit).resolve() if limit else None
    gone = {Path(p) for p in removed_files}
    removed: list[Path] = []
    for folder in sorted(set(folders), key=lambda d: len(d.parts), reverse=True):
        current = folder
        while True:
            try:
                real = current.resolve()
                if not current.is_dir() or current in gone or real in protected:
                    break
                if limit and (real == limit or limit not in real.parents):
                    break
                if any(child not in gone for child in current.iterdir()):
                    break
                if apply:
                    current.rmdir()
                else:
                    gone.add(current)
            except OSError:
                break
            removed.append(current)
            if limit is None:
                break
            current = current.parent
    return removed


def extract_imdb_id(text: str) -> str:
    """The IMDb ID contained in a text (bare ID or IMDb URL), else ""."""
    found = RE_IMDB_ID.search(text or "")
    return found.group().lower() if found else ""


def film_titles(film: dict) -> list[str]:
    """All known IMDb titles, with English variants first, then French and other languages."""
    try:
        aliases = json.loads(film.get("title_aliases", "") or "{}")
    except (TypeError, ValueError):
        aliases = {}
    if not isinstance(aliases, dict):
        aliases = {}

    def language_titles(language: str) -> list[str]:
        value = aliases.get(language, [])
        return value if isinstance(value, list) else [value] if isinstance(value, str) else []

    ordered = [*language_titles("en"), film.get("title_en", ""), *language_titles("fr"), film.get("title_fr", "")]
    ordered.extend(title for language in aliases if language not in {"en", "fr"} for title in language_titles(language))
    result, seen = [], set()
    for title in ordered:
        title = str(title or "").strip()
        key = normalize(title)
        if title and key and key not in seen:
            seen.add(key)
            result.append(title)
    return result


# Letters that Unicode decomposition cannot convert (oe, ae, o-slash...): "Cœur" must equal "coeur".
LIGATURES = str.maketrans({"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D"})


def normalize(text: str) -> str:
    """Lower case, no accents, no punctuation: used to compare two texts."""
    ascii_text = unicodedata.normalize("NFKD", text.translate(LIGATURES)).encode("ascii", "ignore").decode()
    lower = ascii_text.lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", lower).split())


def status_usable(status: str) -> bool:
    """True if the IMDb status is "automatic" or "verified" (not "to check")."""
    return normalize(status) in USABLE_STATUSES


def clean_name(name: str) -> str:
    """Remove characters that are forbidden in file and folder names.

    " - " and square brackets are removed too, because they are separators in the film name format
    (and are read back by the filename parser).
    """
    name = re.sub(r'[:"?*<>|\[\]]', "", name)
    name = re.sub(r"[/\\]", " ", name)
    name = re.sub(r"\s+-\s+", " ", name)
    return " ".join(name.split()).strip(". ")


def language_codes(language_names: str) -> str:
    """Convert "French, English" (inventory column) to "fr+en"."""
    short = {name: code for name, (code, _) in KNOWN_LANGUAGES.items()}
    names = [name.strip() for name in language_names.split(",")]
    return "+".join(short[name] for name in names if name in short)


def english_first(film: dict) -> bool:
    """True if the English title must come first: the audio is English and there is no French track."""
    audio = [name.strip() for name in film.get("audio_languages", "").split(",")]
    return ENGLISH_FIRST_IF_NO_FRENCH_AUDIO and "English" in audio and "French" not in audio


def base_name(film: dict) -> str:
    """"French title - English title (year) S01E04": a film name without languages or extension.

    The order is reversed ("English title - French title") for a film with English audio and no French audio."""
    titles = [clean_name(title) for title in ((film["title_en"], film["title_fr"]) if english_first(film) else (film["title_fr"], film["title_en"])) if title]
    if len(titles) == 2 and normalize(titles[0]) == normalize(titles[1]):
        titles = titles[:1]  # no "X - X" when both titles are identical
    name = " - ".join(titles)
    if film["year"]:
        name += f" ({film['year']})"
    if film.get("episode"):  # TV episode: keeps all episodes from having the same name
        name += f" {film['episode']}"
    return name


def build_name(film: dict, extension: str, titles: list[str] | None = None, include_year: bool = True) -> str:
    """Standard name: "French title - English title (year) [audio languages] [SUB subtitle languages].ext"."""
    if titles is None:
        name = base_name(film)
    else:
        clean_titles = [clean_name(title) for title in titles if title]
        unique_titles = []
        for title in clean_titles:
            if normalize(title) not in {normalize(existing) for existing in unique_titles}:
                unique_titles.append(title)
        name = " - ".join(unique_titles)
        if include_year and film.get("year"):
            name += f" ({film['year']})"
        if film.get("episode"):
            name += f" {film['episode']}"
    audio, subtitles = language_codes(film["audio_languages"]), language_codes(film["subtitles"])
    if audio:
        name += f" [{audio}]"
    if subtitles:
        name += f" [{SUBTITLE_TAG} {subtitles}]"
    return name + extension


def free_path(folder: Path, name: str, current: Path | None = None, reserved=()) -> Path:
    """folder/name, or folder/"name (2)", "name (3)"... if that path is already taken.

    A path is taken if it is in `reserved` (names given during this run) or already exists without
    being the `current` file itself. This is what lets duplicates be renamed instead of skipped:
    the first keeps the standard name, the next ones get a number.
    """
    stem, extension = Path(name).stem, Path(name).suffix
    number = 1
    while True:
        candidate = folder / (name if number == 1 else f"{stem} ({number}){extension}")
        exists_elsewhere = candidate.exists() and not (current is not None and candidate.samefile(current))
        if candidate not in reserved and not exists_elsewhere:
            return candidate
        number += 1


def find_duplicates(rows: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """Groups of films sharing an IMDb ID (and an episode number for TV shows).

    Only films with a reliable ID count, and those already being sorted by manage_duplicates.py are
    ignored. Returns {(imdb_id, episode): [rows]} for groups of 2 or more. Languages and subtitles do
    not matter: [fr] and [fr+en] are duplicates.
    """
    groups = defaultdict(list)
    for film in filter(is_film_row, rows):
        if film.get("origin_path") or not status_usable(film["imdb_status"]):
            continue
        imdb_id = extract_imdb_id(film["imdb_id"])
        if imdb_id:
            groups[(imdb_id, film.get("episode", ""))].append(film)
    return {key: films for key, films in groups.items() if len(films) >= 2}


def add_columns(columns: list[str], rows: list[dict], names: list[str]) -> list[str]:
    """Add (empty) missing columns to a CSV held in memory. Returns the ones that were just created."""
    created = [name for name in names if name not in columns]
    for name in created:
        columns.append(name)
        for row in rows:
            row[name] = ""
    return created


def read_tsv(path: Path, progress: bool = False):
    """Iterate over an IMDb .tsv.gz file line by line (without loading it all in memory)."""
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        # QUOTE_NONE: IMDb titles contain quotation marks that are not CSV quoting.
        uncompressed_size = tsv_uncompressed_size(path) if progress else 0
        compressed_size = 0
        if progress:
            compressed_size = path.stat().st_size
            print(f"PROGRESS scan={path.name}:0", flush=True)
        number = 0
        for number, row in enumerate(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE), 1):
            yield row
            if progress and number % TSV_PROGRESS_INTERVAL == 0:
                position = file.buffer.tell()
                if uncompressed_size and position <= uncompressed_size:
                    fraction = position / uncompressed_size
                else:
                    fraction = file.buffer.fileobj.tell() / compressed_size if compressed_size else 0.0
                fraction = min(0.99, max(0.0, fraction))
                print(f"PROGRESS scan={path.name}:{fraction:.6f}", flush=True)
        if progress:
            print(f"PROGRESS scan={path.name}:1", flush=True)


def tsv_uncompressed_size(path: Path) -> int:
    """Return the uncompressed size from the standard gzip footer."""
    with path.open("rb") as compressed:
        compressed.seek(-4, 2)
        return struct.unpack("<I", compressed.read(4))[0]


def _upgrade_legacy(columns: list[str], rows: list[dict]) -> list[str]:
    """Rename French columns and values of older files to the current English ones."""
    columns = [LEGACY_COLUMNS.get(c, c) for c in columns]
    mapping = {old: new for old, new in LEGACY_COLUMNS.items() if new in columns}
    for row in rows:
        for old, new in list(mapping.items()):
            if old in row and old != new:
                row[new] = row.pop(old)
    for column, values in LEGACY_VALUES.items():
        for row in rows:
            if row.get(column) in values:
                row[column] = values[row[column]]
    for row in rows:
        if row.get("genres"):
            row["genres"] = ", ".join(LEGACY_GENRES.get(g.strip(), g.strip()) for g in row["genres"].split(","))
    for column in LANGUAGE_COLUMNS:
        for row in rows:
            if row.get(column):
                row[column] = ", ".join(LEGACY_LANGUAGE_NAMES.get(part.strip(), part.strip()) for part in row[column].split(","))
    return columns


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    """Read an inventory CSV, even if it was re-saved by Excel.

    Handles the encoding (UTF-8 or Windows) and the separator (";" or ","). Files written by older
    versions (French column names) are upgraded on the fly. Returns (column names, rows as dicts).
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_text(encoding="cp1252")
    separator = ";" if ";" in text.split("\n", 1)[0] else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=separator)
    columns = list(reader.fieldnames or [])
    rows = [{column: row.get(column) or "" for column in columns} for row in reader]
    if any(c in LEGACY_COLUMNS and LEGACY_COLUMNS[c] != c for c in columns) or {"imdb_status", "type", "genres"} & set(columns):
        columns = _upgrade_legacy(columns, rows)
    return columns, rows


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write a CSV that Excel opens directly: UTF-8 with BOM, ";" separator.

    Goes through a temporary file so that a half-written CSV is never left behind.
    """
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
