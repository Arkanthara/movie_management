#!/usr/bin/env python3
"""Step 3: rename films using selected IMDb title languages, then audio/subtitle tags.

Example: Le Parrain - The Godfather (1972) [fr+en] [SUB fr+de].mkv
(French and English audio, French and German subtitles).
For a TV episode the number is added after the year: Le coeur a ses raisons (2021) S01E04 [fr].mkv

Input: the inventory completed by find_imdb_ids.py. Only films whose imdb_status is "automatic" or
"verified" are renamed; those still "to check" are left alone.

Title languages and year inclusion are selected with --title-languages and --no-year.

French and English titles and the year come from the inventory; other selected titles are read from IMDb's
title.akas dataset. Audio languages come from audio_languages and subtitles from subtitles. A [..] part is
omitted when no tracked language (fr, en, de) is present.
The subtitle tag ("SUB") can be changed with SUBTITLE_TAG in common.py.

Duplicates: two films with the same IMDb ID that would end up with the same name are not skipped. The
first keeps the standard name, the next ones get a number:
    Le Parrain - The Godfather (1972) [fr+en].mkv
    Le Parrain - The Godfather (1972) [fr+en] (2).mkv
Sort them afterwards with manage_duplicates.py. Once the extra copies are deleted, running this script
again removes the number from the remaining film.

For safety the script only PREVIEWS by default: nothing is renamed until --apply is given. When it
renames, it updates the inventory (columns full_path and name) and keeps a history
(old path -> new path) in a timestamped CSV.

Examples:
    python rename_films.py films.csv
    python rename_films.py films.csv --apply
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from common import build_name, extract_imdb_id, find_duplicates, free_path, is_film_row, read_csv, status_usable, write_csv
from imdb_data import load_titles

REQUIRED_COLUMNS = ["name", "full_path", "audio_languages", "subtitles", "imdb_id", "imdb_status", "title_fr", "title_en", "year"]


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rename films using selected IMDb title languages.")
    parser.add_argument("inventory", type=Path, help="CSV completed by find_imdb_ids.py (modified in place)")
    parser.add_argument("--apply", action="store_true", help="Really rename the files (without it: preview only)")
    parser.add_argument("--history", type=Path, default=None, help="Rename history CSV (default: rename_history_<date>.csv)")
    parser.add_argument("--title-languages", default="fr,en", help="IMDb title languages in order, as ISO codes (default: fr,en)")
    parser.add_argument("--no-year", action="store_true", help="Do not include the year in the file name")
    parser.add_argument("--imdb-dir", type=Path, default=Path("imdb"), help="Folder containing title.akas.tsv.gz")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    if not args.inventory.is_file():
        sys.exit(f"Error: file not found: {args.inventory}")
    columns, rows = read_csv(args.inventory)
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        sys.exit(f"Error: missing columns: {', '.join(missing)}.\nRun build_inventory.py and find_imdb_ids.py first.")

    languages = [language.strip().lower() for language in args.title_languages.split(",") if language.strip()]
    extra_languages = [language for language in languages if language not in {"fr", "en"}]
    extra_titles = {}
    if extra_languages:
        ids = {extract_imdb_id(film["imdb_id"]) for film in rows if is_film_row(film) and status_usable(film["imdb_status"])} - {""}
        if ids:
            if not (args.imdb_dir / "title.akas.tsv.gz").is_file():
                sys.exit(f"Error: title.akas.tsv.gz not found in {args.imdb_dir}. Set the IMDb datasets folder in the GUI or pass --imdb-dir.")
            extra_titles = load_titles(args.imdb_dir, ids, extra_languages)

    plan = []  # list of (inventory row, old path, new path)
    new_paths = set()
    waiting = sorting = numbered = 0
    skipped = []
    for film in filter(is_film_row, rows):
        if film.get("origin_path"):  # being sorted by manage_duplicates.py: do not touch
            sorting += 1
            continue
        if not status_usable(film["imdb_status"]):
            waiting += 1
            continue
        path = Path(film["full_path"])
        if not extract_imdb_id(film["imdb_id"]) or not film["title_en"]:
            skipped.append(f"{path.name}: no IMDb ID or title in the inventory")
            continue
        if not path.is_file():
            skipped.append(f"{path.name}: file not found")
            continue
        title_map = {"fr": film["title_fr"], "en": film["title_en"]}
        title_map.update(extra_titles.get(extract_imdb_id(film["imdb_id"]), {}))
        titles = [title_map.get(language, "") for language in languages]
        standard_name = build_name(film, path.suffix, titles=titles, include_year=not args.no_year)
        new_path = free_path(path.parent, standard_name, current=path, reserved=new_paths)  # a duplicate gets a number: (2), (3)...
        if new_path == path:
            continue  # already well named
        if new_path.name != standard_name:
            numbered += 1
        new_paths.add(new_path)
        plan.append((film, path, new_path))

    for _, old, new in plan:
        print(f"{old.name}\n  -> {new.name}")
    if skipped:
        print(f"\n{len(skipped)} film(s) skipped:", file=sys.stderr)
        for message in skipped:
            print(f"  - {message}", file=sys.stderr)
    if waiting:
        print(f'\n{waiting} film(s) not renamed because they are not verified yet (imdb_status "to check").')
    if sorting:
        print(f"{sorting} film(s) not renamed because they are being sorted as duplicates (see manage_duplicates.py restore).")
    if numbered:
        print(f"{numbered} duplicate film(s) numbered (2), (3)... so as not to overwrite their twin.")
    if groups := len(find_duplicates(rows)):
        print(f"{groups} film(s) exist in several copies: sort them with manage_duplicates.py.")

    print(f"\n{len(plan)} film(s) to rename.")
    if not args.apply:
        print("Preview only: run again with --apply to rename.")
        return

    history = []
    for film, old, new in plan:
        try:
            old.rename(new)
        except OSError as error:
            print(f"Failed: {old.name} ({error})", file=sys.stderr)
            continue
        film["full_path"], film["name"] = str(new), new.name
        history.append({"old_path": str(old), "new_path": str(new)})

    write_csv(args.inventory, columns, rows)  # the inventory reflects the new names
    history_path = args.history or Path(f"rename_history_{datetime.now():%Y%m%d_%H%M%S}.csv")
    write_csv(history_path, ["old_path", "new_path"], history)
    print(f"{len(history)} film(s) renamed. Inventory updated: {args.inventory}")
    print(f"History: {history_path}")


if __name__ == "__main__":
    main()
