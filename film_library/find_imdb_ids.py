#!/usr/bin/env python3
"""Step 2: find the IMDb ID of every film and complete its record (titles, year, genres, rating, studio).

Columns added to the inventory:
    imdb_id, imdb_status, previous_imdb_id, reason, other_candidates, episode,
    title_fr, title_en, title_aliases, year, imdb_type, genres, rating, votes, studio

The imdb_status column is:
    - "automatic": a single film matches, the ID is considered sure;
    - "to check":  the script hesitates. imdb_id holds its best proposal (or stays empty);
    - "verified":  the ID was checked or fixed by hand.

Manual control (in the CSV, with Excel for example):
    - to fix: edit the imdb_id column (an ID or an IMDb URL);
    - to confirm a proposal as it is: write "ok" in imdb_status.
    Then run the same command again: your fixes are taken into account. A search is never redone for a
    film that was already processed (to redo it: empty imdb_id and imdb_status on its row).

Genres, rating and number of votes come from the IMDb datasets (so locally). The production company is
not in them: it is asked to Wikidata (Internet required, once per film, answers kept in
studios_cache.json). To enter or fix it by hand: local_studios.csv (imdb_id;studio), which has priority.
--no-studio disables that search.

The script ignores the "noise" of file names (see filename_parser.py) and, if the strict search fails,
tests every word sequence of the name (fallback search, can be disabled with --no-name-search; its
proposals are always "to check"). A TV episode receives the ID of the SERIES ("to check") and its number
is kept in the episode column.

Required datasets: title.basics, title.akas, title.ratings (see download_imdb.py).

Example:
    python find_imdb_ids.py films.csv --imdb-dir ./imdb
"""

import argparse
import json
import sys
from pathlib import Path

from common import STATUS_AUTO, STATUS_CHECK, STATUS_VERIFIED, add_columns, extract_imdb_id, is_film_row, normalize, read_csv, write_csv
from filename_parser import name_ngrams, parse_filename
from imdb_data import FILM_TYPES, SERIES_TYPES, Index, datasets_state, describe, load_index, load_records, record_scan_plan, search_film, search_in_name
from studios import CACHE_NAME, LOCAL_NAME, find_studios

# What can be written in imdb_status to confirm a proposal (compared without accents or case).
CONFIRMATION_WORDS = {"ok", "yes", "oui", "verified", "verifie", "valid", "valide"}

SEARCH_COLUMNS = ["imdb_id", "imdb_status", "previous_imdb_id", "reason", "other_candidates"]
RECORD_COLUMNS = ["title_fr", "title_en", "title_aliases", "year", "imdb_type", "genres", "rating", "votes"]
ALL_COLUMNS = SEARCH_COLUMNS + ["episode"] + RECORD_COLUMNS + ["studio"]
LATE_COLUMNS = {"genres", "rating", "votes", "imdb_type"}  # added after the first version: filled without redoing the titles


def mark_verified(film: dict, imdb_id: str) -> None:
    film.update(imdb_id=imdb_id, previous_imdb_id=imdb_id, imdb_status=STATUS_VERIFIED, reason="", other_candidates="")


def apply_manual_edits(film: dict) -> bool:
    """Detect fixes or confirmations made by hand in the CSV. True if the ID changed (record to refresh)."""
    text = film["imdb_id"].strip()
    imdb_id = extract_imdb_id(text)
    if text and not imdb_id:
        print(f"Warning: invalid IMDb ID for {film['name']}: '{text}'", file=sys.stderr)
        return False
    if not imdb_id:
        return False
    if imdb_id != film["previous_imdb_id"]:  # ID typed or fixed by hand
        mark_verified(film, imdb_id)
        return True
    film["imdb_id"] = imdb_id
    if normalize(film["imdb_status"]) in CONFIRMATION_WORDS:  # proposal confirmed as it is
        mark_verified(film, imdb_id)
    return False


def search_ids(films: list[dict], folder: Path, name_search: bool) -> Index:
    """Search the IMDb IDs and return the index for reusing its metadata."""
    parsed = [parse_filename(film["name"]) for film in films]
    sequences = [name_ngrams(film["name"]) if (name_search and not p.episode) else [] for film, p in zip(films, parsed)]
    searched = {normalize(t) for p in parsed for t in p.titles} | {s for seq in sequences for s in seq}
    index = load_index(folder, searched)

    for film, p, sequence in zip(films, parsed, sequences):
        tiers = SERIES_TYPES if p.episode else FILM_TYPES
        result = search_film(p.titles, p.years, index, tiers)
        if not result.imdb_id and sequence:  # fallback: is the title buried in the name?
            result = search_in_name(sequence, p.years, index, tiers)
        sure, reason = result.sure, result.reason
        if p.episode:  # the ID of a series does not designate an episode: always to confirm
            sure = False
            reason = (
                f"episode {p.episode}: the proposed ID is the series one" if result.imdb_id
                else f"episode {p.episode}: no matching series in IMDb"
            )
        film.update(
            imdb_id=result.imdb_id or "", previous_imdb_id=result.imdb_id or "",
            imdb_status=STATUS_AUTO if sure else STATUS_CHECK, reason=reason,
            other_candidates="" if sure else " | ".join(describe(i, index) for i in result.candidates[1:4]),
            episode=p.episode,
        )
    return index


def fill_records(films: list[dict], folder: Path, titles: bool = True, index: Index | None = None) -> None:
    """Fill title_fr, title_en, year, genres, rating and votes from the imdb_id (titles=False: without the titles)."""
    records = load_records(folder, {film["imdb_id"] for film in films}, with_titles=titles, index=index)
    for film in films:
        record = records.get(film["imdb_id"])
        if record is None:
            print(f"Warning: {film['imdb_id']} not found in the IMDb datasets ({film['name']})", file=sys.stderr)
            record = {"primary": "", "year": "", "fr": None, "en": None, "aliases": {}, "genres": "", "rating": "", "votes": "", "type": ""}
        film.update(genres=record["genres"], rating=record["rating"], votes=record["votes"], imdb_type=record.get("type", ""))
        if titles:
            film.update(title_fr=record["fr"] or "", title_en=record["en"] or record["primary"],
                        title_aliases=json.dumps(record.get("aliases", {}), ensure_ascii=False), year=record["year"])


def fill_studios(films: list[dict], csv_file: Path, redo_empty: bool = False, refresh_all: bool = False) -> None:
    """Fill the studio column of the films that have an IMDb ID (Wikidata + cache + local file)."""
    ids = {extract_imdb_id(film["imdb_id"]) for film in films} - {""}
    if not ids:
        return
    studios = find_studios(ids, csv_file.with_name(CACHE_NAME), csv_file.with_name(LOCAL_NAME), redo_empty, refresh_all)
    for film in films:
        imdb_id = extract_imdb_id(film["imdb_id"])
        if imdb_id in studios:  # absent = Wikidata unreachable: the cell is left as it is
            film["studio"] = studios[imdb_id]


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Find the IMDb ID of the films of an inventory and complete their record.")
    parser.add_argument("inventory", type=Path, help="Inventory created by build_inventory.py (modified in place)")
    parser.add_argument("--imdb-dir", type=Path, default=Path("."), help="Folder of the title.*.tsv.gz files (default: current folder)")
    parser.add_argument("--retry", action="store_true", help='Search again the films left "to check" that you did not touch')
    parser.add_argument("--no-name-search", action="store_true", help="Disable the fallback search inside the file name (faster)")
    parser.add_argument("--no-studio", action="store_true", help="Do not look up the production company (no Internet access)")
    parser.add_argument("--redo-studios", action="store_true", help="Ask Wikidata again for the films for which no studio had been found")
    parser.add_argument("--refresh-studios", action="store_true", help="Ask Wikidata again for every film (to get the TV networks added in a later version)")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    if not args.inventory.is_file():
        sys.exit(f"Error: file not found: {args.inventory}")
    missing = [f"{name}.tsv.gz" for name, state in datasets_state(args.imdb_dir).items() if state is None]
    if missing:
        sys.exit(f"Error: IMDb files not found in {args.imdb_dir}: {', '.join(missing)}.\nDownload them with download_imdb.py (or the Download button of the interface).")

    columns, rows = read_csv(args.inventory)
    if not {"name", "full_path"} <= set(columns):
        sys.exit("Error: this is not an inventory (columns name and full_path expected). Run build_inventory.py first.")
    new_columns = add_columns(columns, rows, ALL_COLUMNS)
    films = [row for row in rows if is_film_row(row)]
    print(f"{len(films)} films in the inventory.")

    # 1. Fixes and confirmations made by hand.
    changed = {id(film) for film in films if apply_manual_edits(film)}
    corrections = len(changed)

    # 2. Search the ID of films never processed.
    to_search = [
        f for f in films
        if (not f["imdb_id"].strip() and not f["imdb_status"].strip())  # never processed
        or (args.retry and f["imdb_status"] == STATUS_CHECK and f["imdb_id"].strip() == f["previous_imdb_id"])  # left as the script left it
    ]
    index = None
    if to_search:
        print(f"{len(to_search)} films to identify.")
        initial_plan = ["title.basics.tsv.gz", "title.akas.tsv.gz", "title.ratings.tsv.gz", "title.akas.tsv.gz"]
        searching = {id(film) for film in to_search}
        existing_to_fill = [
            film for film in films
            if id(film) not in searching and film["imdb_id"]
            and (id(film) in changed or not (film["title_fr"] or film["title_en"] or film["year"]) or not film.get("title_aliases"))
        ]
        initial_plan.extend(record_scan_plan({film["imdb_id"] for film in existing_to_fill}))
        existing_fill_ids = {id(film) for film in existing_to_fill}
        if LATE_COLUMNS & set(new_columns) and any(
            film["imdb_id"] and id(film) not in (searching | existing_fill_ids) for film in films
        ):
            initial_plan.extend(["title.basics.tsv.gz", "title.ratings.tsv.gz"])
        print(f"PROGRESS plan={json.dumps(initial_plan)}", flush=True)
        index = search_ids(to_search, args.imdb_dir, name_search=not args.no_name_search)
        changed |= {id(film) for film in to_search if film["imdb_id"]}

    # 3. Full record for every film that has an ID but no (or no longer an up-to-date) record.
    to_fill = [f for f in films if f["imdb_id"] and (id(f) in changed or not (f["title_fr"] or f["title_en"] or f["year"]) or not f.get("title_aliases"))]
    # 4. Columns added later (genres, rating, votes): complete them without redoing the titles.
    if LATE_COLUMNS & set(new_columns):
        done = {id(f) for f in to_fill}
        late = [f for f in films if f["imdb_id"] and id(f) not in done]
    else:
        late = []

    scan_plan = (
        (["title.basics.tsv.gz", "title.akas.tsv.gz", "title.ratings.tsv.gz"] if to_search else [])
        + record_scan_plan({f["imdb_id"] for f in to_fill}, index=index)
        + record_scan_plan({f["imdb_id"] for f in late}, with_titles=False, index=index)
    )
    print(f"PROGRESS plan={json.dumps(scan_plan)}", flush=True)
    if to_fill:
        fill_records(to_fill, args.imdb_dir, index=index)
    if late:
        fill_records(late, args.imdb_dir, titles=False, index=index)
    # 5. Production companies (Wikidata). An ID changed by hand makes the old studio obsolete.
    if not args.no_studio:
        for film in films:
            if id(film) in changed:
                film["studio"] = ""
        fill_studios([f for f in films if f["imdb_id"] and (not f["studio"] or args.redo_studios or args.refresh_studios)], args.inventory, redo_empty=args.redo_studios, refresh_all=args.refresh_studios)

    write_csv(args.inventory, columns, rows)

    to_check = sum(1 for f in films if f["imdb_status"] == STATUS_CHECK)
    print(f"\nInventory updated: {args.inventory}")
    print(f"  - {len(to_search)} film(s) searched, {corrections} manual correction(s) taken into account")
    print(f'  - {to_check} film(s) "{STATUS_CHECK}"')
    print(f"  - {sum(1 for f in films if f['genres'])} film(s) with genres", end="")
    print("" if args.no_studio else f", {sum(1 for f in films if f['studio'])} with a studio")
    if to_check:
        print('For each one: fix imdb_id, or write "ok" in imdb_status to confirm the proposal. Then run this same command again.')


if __name__ == "__main__":
    main()
