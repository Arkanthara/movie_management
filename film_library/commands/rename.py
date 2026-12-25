# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Step 3: rename the films "Titles (year) [audio] [SUB subtitles].ext" (preview unless --apply).

Only films whose imdb_status is "automatic" or "verified" are renamed. French and English titles come from
the inventory, other languages from title.akas. Copies that would get the same name are numbered (2), (3)...
"""

import sys
from pathlib import Path

from film_library.commands.common import fail, load_inventory, parser, report_skipped, timestamped
from film_library.core.files import free_path
from film_library.core.imdb import AKAS, load_titles
from film_library.core.inventory import (
    extract_imdb_id,
    find_duplicates,
    is_film_row,
    set_location,
    status_usable,
    write_csv,
)
from film_library.core.naming import build_name

REQUIRED_COLUMNS = [
    "name", "full_path", "audio_languages", "subtitles", "imdb_id", "imdb_status", "title_fr", "title_en", "year",
]  # fmt: skip
HISTORY_COLUMNS = ["old_path", "new_path"]


def extra_titles(rows: list[dict], imdb_dir: Path, languages: list[str]) -> dict[str, dict[str, str]]:
    """Titles in the languages that the inventory does not hold, read from title.akas."""
    others = [language for language in languages if language not in ("fr", "en")]
    usable = (film for film in rows if is_film_row(film) and status_usable(film["imdb_status"]))
    ids = {extract_imdb_id(film["imdb_id"]) for film in usable} - {""} if others else set()
    if not ids:
        return {}
    if not (imdb_dir / AKAS).is_file():
        fail(f"{AKAS} not found in {imdb_dir}. Set the IMDb datasets folder in the GUI or pass --imdb-dir.")
    return load_titles(imdb_dir, ids, others)


def plan_renames(rows: list[dict], languages: list[str], others: dict, include_year: bool):
    """Returns (plan [(film, old path, new path)], skipped messages, counters)."""
    plan, skipped, new_paths = [], [], set()
    counters = dict.fromkeys(("waiting", "sorting", "numbered"), 0)
    for film in filter(is_film_row, rows):
        if film.get("origin_path"):  # being sorted as a duplicate: do not touch
            counters["sorting"] += 1
            continue
        if not status_usable(film["imdb_status"]):
            counters["waiting"] += 1
            continue
        path, imdb_id = Path(film["full_path"]), extract_imdb_id(film["imdb_id"])
        if not imdb_id or not film["title_en"]:
            skipped.append(f"{path.name}: no IMDb ID or title in the inventory")
            continue
        if not path.is_file():
            skipped.append(f"{path.name}: file not found")
            continue
        titles = {"fr": film["title_fr"], "en": film["title_en"], **others.get(imdb_id, {})}
        ordered = [titles.get(language, "") for language in languages]
        standard_name = build_name(film, path.suffix, titles=ordered, include_year=include_year)
        new_path = free_path(path.parent, standard_name, current=path, reserved=new_paths)
        if new_path != path:  # else already well named
            counters["numbered"] += new_path.name != standard_name
            new_paths.add(new_path)
            plan.append((film, path, new_path))
    return plan, skipped, counters


def main(argv: list[str]) -> None:
    arguments = parser("rename", "Rename films using selected IMDb title languages.")
    arguments.add_argument("inventory", type=Path, help='CSV completed by "identify" (modified in place)')
    arguments.add_argument("--apply", action="store_true", help="Really rename the files (without it: preview only)")
    arguments.add_argument("--history", type=Path, help="History CSV (default: rename_history_<date>.csv)")
    arguments.add_argument("--title-languages", default="fr,en", help="Title languages in order, ISO codes (fr,en)")
    arguments.add_argument("--no-year", action="store_true", help="Do not include the year in the file name")
    arguments.add_argument("--imdb-dir", type=Path, default=Path("imdb"), help="Folder containing title.akas.tsv.gz")
    args = arguments.parse_args(argv)

    hint = '\nRun the "inventory" and "identify" commands first.'
    columns, rows = load_inventory(args.inventory, REQUIRED_COLUMNS, hint)
    languages = [code.strip().lower() for code in args.title_languages.split(",") if code.strip()]
    others = extra_titles(rows, args.imdb_dir, languages)
    plan, skipped, counters = plan_renames(rows, languages, others, not args.no_year)

    for _, old, new in plan:
        print(f"{old.name}\n  -> {new.name}")
    report_skipped(skipped)
    if counters["waiting"]:
        print(
            f'\n{counters["waiting"]} film(s) not renamed because they are not verified yet (imdb_status "to check").'
        )
    if counters["sorting"]:
        print(
            f"{counters['sorting']} film(s) not renamed because they are being sorted as duplicates "
            '(see the "duplicates restore" command).'
        )
    if counters["numbered"]:
        print(f"{counters['numbered']} duplicate film(s) numbered (2), (3)... so as not to overwrite their twin.")
    if groups := len(find_duplicates(rows)):
        print(f'{groups} film(s) exist in several copies: sort them with the "duplicates" command.')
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
        set_location(film, new)
        history.append({"old_path": str(old), "new_path": str(new)})
    write_csv(args.inventory, columns, rows)
    history_path = args.history or timestamped("rename_history")
    write_csv(history_path, HISTORY_COLUMNS, history)
    print(f"{len(history)} film(s) renamed. Inventory updated: {args.inventory}")
    print(f"History: {history_path}")
