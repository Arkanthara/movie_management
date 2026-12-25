# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Step 2: find the IMDb ID of every film and complete its record (titles, year, genres, rating, studio).

imdb_status is "automatic" (sure), "to check" (imdb_id holds the best proposal) or "verified" (checked by
hand). To fix an ID, edit imdb_id (ID or IMDb URL); to confirm a proposal, write "ok" in imdb_status;
then run the command again. A film already processed is never searched again.
"""

import json
import sys
from pathlib import Path

from film_library.commands.common import fail, load_inventory, parser, require_file
from film_library.core import imdb, progress
from film_library.core.filename_parser import parse_filename
from film_library.core.inventory import (
    STATUS_AUTO,
    STATUS_CHECK,
    STATUS_VERIFIED,
    add_columns,
    extract_imdb_id,
    is_film_row,
    write_csv,
)
from film_library.core.naming import normalize
from film_library.web.wikidata import CACHE_NAME, LOCAL_NAME, find_studios

# What can be written in imdb_status to confirm a proposal (compared without accents or case).
CONFIRMATION_WORDS = {"ok", "yes", "oui", "verified", "verifie", "valid", "valide"}
SEARCH_COLUMNS = ["imdb_id", "imdb_status", "previous_imdb_id", "reason", "other_candidates"]
RECORD_COLUMNS = ["title_fr", "title_en", "title_aliases", "year", "imdb_type", "genres", "rating", "votes"]
ALL_COLUMNS = [*SEARCH_COLUMNS, "episode", *RECORD_COLUMNS, "studio"]
LATE_COLUMNS = {"genres", "rating", "votes", "imdb_type"}  # added later: filled without redoing the titles


def mark_verified(film: dict, imdb_id: str) -> None:
    film.update(imdb_id=imdb_id, previous_imdb_id=imdb_id, imdb_status=STATUS_VERIFIED, reason="", other_candidates="")


def apply_manual_edits(film: dict) -> bool:
    """Take into account what was fixed or confirmed in the CSV. True if the record must be refreshed."""
    text = film["imdb_id"].strip()
    imdb_id = extract_imdb_id(text)
    if not imdb_id:
        if text:
            print(f"Warning: invalid IMDb ID for {film['name']}: '{text}'", file=sys.stderr)
        return False
    if imdb_id != film["previous_imdb_id"]:  # ID typed or fixed by hand
        mark_verified(film, imdb_id)
        return True
    film["imdb_id"] = imdb_id
    if normalize(film["imdb_status"]) in CONFIRMATION_WORDS:  # proposal confirmed as it is
        mark_verified(film, imdb_id)
    return False


def must_be_searched(film: dict, retry: bool) -> bool:
    """Never processed, or (with --retry) left "to check" exactly as it was proposed."""
    imdb_id = film["imdb_id"].strip()
    if not imdb_id and not film["imdb_status"].strip():
        return True
    return retry and film["imdb_status"] == STATUS_CHECK and imdb_id == film["previous_imdb_id"]


def needs_record(film: dict, changed: set[int]) -> bool:
    """Has an ID but no record, or an obsolete one."""
    incomplete = not (film["title_fr"] or film["title_en"] or film["year"]) or not film.get("title_aliases")
    return bool(film["imdb_id"]) and (id(film) in changed or incomplete)


def search_ids(films: list[dict], folder: Path) -> imdb.Index:
    """Search the ID of the films. Returns the index, whose metadata is reused for the records."""
    parsed = [parse_filename(film["name"]) for film in films]
    index = imdb.load_index(folder, {normalize(title) for name in parsed for title in name.titles})
    for film, name in zip(films, parsed):
        tiers = imdb.SERIES_TYPES if name.episode else imdb.FILM_TYPES
        result = imdb.search_film(name.titles, name.years, index, tiers)
        sure, reason = result.sure, result.reason
        if name.episode:  # the ID of a series does not designate an episode: always to confirm
            sure = False
            found = "the proposed ID is the series one" if result.imdb_id else "no matching series in IMDb"
            reason = f"episode {name.episode}: {found}"
        alternatives = [] if sure else result.candidates[1:4]
        film.update(
            imdb_id=result.imdb_id or "",
            previous_imdb_id=result.imdb_id or "",
            imdb_status=STATUS_AUTO if sure else STATUS_CHECK,
            reason=reason,
            other_candidates=" | ".join(imdb.describe(i, index) for i in alternatives),
            episode=name.episode,
        )
    return index


def fill_records(films: list[dict], folder: Path, titles: bool = True, index: imdb.Index | None = None) -> None:
    """Fill the record columns from the imdb_id (titles=False: all but the titles and year)."""
    records = imdb.load_records(folder, {film["imdb_id"] for film in films}, with_titles=titles, index=index)
    for film in films:
        record = records.get(film["imdb_id"])
        if record is None:
            print(f"Warning: {film['imdb_id']} not found in the IMDb datasets ({film['name']})", file=sys.stderr)
            record = imdb.empty_record()
        film.update(genres=record["genres"], rating=record["rating"], votes=record["votes"], imdb_type=record["type"])
        if titles:
            film.update(
                title_fr=record["fr"] or "",
                title_en=record["en"] or record["primary"],
                title_aliases=json.dumps(record["aliases"], ensure_ascii=False),
                year=record["year"],
            )


def fill_studios(films: list[dict], inventory: Path, redo_empty: bool, refresh_all: bool) -> None:
    ids = {extract_imdb_id(film["imdb_id"]) for film in films} - {""}
    if not ids:
        return
    cache, local = inventory.with_name(CACHE_NAME), inventory.with_name(LOCAL_NAME)
    studios = find_studios(ids, cache, local, redo_empty, refresh_all)
    for film in films:
        if (imdb_id := extract_imdb_id(film["imdb_id"])) in studios:  # absent: Wikidata unreachable
            film["studio"] = studios[imdb_id]


def main(argv: list[str]) -> None:
    arguments = parser("identify", "Find the IMDb ID of the films of an inventory and complete their record.")
    arguments.add_argument("inventory", type=Path, help="Inventory (modified in place)")
    arguments.add_argument("--imdb-dir", type=Path, default=Path("."), help="Folder of the title.*.tsv.gz files")
    arguments.add_argument("--retry", action="store_true", help='Search again the films left "to check" untouched')
    arguments.add_argument("--no-studio", action="store_true", help="Do not look up the production company (offline)")
    arguments.add_argument("--redo-studios", action="store_true", help="Ask Wikidata again for films with no studio")
    arguments.add_argument("--refresh-studios", action="store_true", help="Ask Wikidata again for every film")
    args = arguments.parse_args(argv)

    require_file(args.inventory)
    if missing := [f"{name}.tsv.gz" for name, state in imdb.datasets_state(args.imdb_dir).items() if state is None]:
        fail(
            f"IMDb files not found in {args.imdb_dir}: {', '.join(missing)}.\n"
            'Download them with the "download-imdb" command (or the Download button of the interface).'
        )
    columns, rows = load_inventory(args.inventory)
    if not {"name", "full_path"} <= set(columns):
        fail('this is not an inventory (columns name and full_path expected). Run the "inventory" command first.')
    has_late_columns = bool(LATE_COLUMNS & set(add_columns(columns, rows, ALL_COLUMNS)))
    films = [row for row in rows if is_film_row(row)]
    print(f"{len(films)} films in the inventory.")

    # 1. Fixes and confirmations made by hand.
    changed = {id(film) for film in films if apply_manual_edits(film)}
    corrections = len(changed)

    # 2. Search the ID of the films never processed.
    to_search = [film for film in films if must_be_searched(film, args.retry)]
    index = None
    if to_search:
        print(f"{len(to_search)} films to identify.")
        # Announce the dataset files to be read (estimate), so that the progress bar can be drawn.
        searching = {id(film) for film in to_search}
        others = [film for film in films if id(film) not in searching and needs_record(film, changed)]
        planned = [*imdb.SEARCH_SCANS, imdb.AKAS, *imdb.record_scan_plan({film["imdb_id"] for film in others})]
        covered = searching | {id(film) for film in others}
        if has_late_columns and any(film["imdb_id"] and id(film) not in covered for film in films):
            planned += [imdb.BASICS, imdb.RATINGS]
        progress.plan(planned)
        index = search_ids(to_search, args.imdb_dir)
        changed |= {id(film) for film in to_search if film["imdb_id"]}

    # 3. Record of every film with a new ID; 4. columns added later, for all the others.
    to_fill = [film for film in films if needs_record(film, changed)]
    done = {id(film) for film in to_fill}
    late = [film for film in films if has_late_columns and film["imdb_id"] and id(film) not in done]
    progress.plan(
        (imdb.SEARCH_SCANS if to_search else [])
        + imdb.record_scan_plan({film["imdb_id"] for film in to_fill}, index=index)
        + imdb.record_scan_plan({film["imdb_id"] for film in late}, with_titles=False, index=index)
    )
    if to_fill:
        fill_records(to_fill, args.imdb_dir, index=index)
    if late:
        fill_records(late, args.imdb_dir, titles=False, index=index)

    # 5. Production companies. An ID changed by hand makes the old studio obsolete.
    if not args.no_studio:
        for film in films:
            if id(film) in changed:
                film["studio"] = ""
        again = args.redo_studios or args.refresh_studios
        wanted = [film for film in films if film["imdb_id"] and (again or not film["studio"])]
        fill_studios(wanted, args.inventory, args.redo_studios, args.refresh_studios)
    write_csv(args.inventory, columns, rows)

    to_check = sum(film["imdb_status"] == STATUS_CHECK for film in films)
    print(f"\nInventory updated: {args.inventory}")
    print(f"  - {len(to_search)} film(s) searched, {corrections} manual correction(s) taken into account")
    print(f'  - {to_check} film(s) "{STATUS_CHECK}"')
    print(f"  - {sum(1 for film in films if film['genres'])} film(s) with genres", end="")
    print("" if args.no_studio else f", {sum(1 for film in films if film['studio'])} with a studio")
    if to_check:
        print(
            'For each one: fix imdb_id, or write "ok" in imdb_status to confirm the proposal. '
            "Then run this same command again."
        )
