#!/usr/bin/env python3
"""Step 5: put the films into folders (by studio, by genre, or as TV movies).

Every setting is in a configuration file (classification.json, next to the inventory CSV) that the
graphical interface fills for you. See classification.py for the full description of the rules.

    "mode": "standard"   ->  <Studio>/<Movies>/<Category>/    (studio and genre levels are optional)
                             + optionally the TV movies kept apart (Hallmark, Reel One Entertainment...)
    "mode": "tv_movies"  ->  <TV Movies>/<Production>/<seasonal programming | Series/<name> | category>/

Categories have a priority (1 = strongest). A film goes to its matching category of strongest priority;
when several share it the film is "ambiguous": the script lists it and you choose (graphical interface,
or classification_choices.json), unless "ambiguity" is "first" (first category of the list wins).

The genre "Classic" is added to the genres of the great classics (many votes AND a high rating, see
"classics" in the configuration) and removed from the others, so it can be used like any genre.

Where a film comes from is decided, in this order, from: the Wikipedia lists (Hallmark list, Disney Channel list:
python tv_lists.py fetch hallmark / disney), the website checks (python tv_lookup.py check: hallmarkchannel.com
then studiotf1america.com), then the studio column (Wikidata). Disney Channel Original Movies (High School
Musical...) are thus separated from the other Disney films. Without the Hallmark list, Hallmark films are
still found through the other sources and sorted by genre.

Commands:
    template   write an example configuration
    list       studios and genre combinations of your inventory
    classics   update the "Classic" genre of the inventory
    run        organize the films (preview by default; --apply to really move)

Only films whose imdb_status is "automatic" or "verified" are moved. A history
(classification_history_<date>.csv) lets you undo with undo_history.py.

Examples:
    python classify.py template classification.json
    python classify.py list films.csv --min-films 10
    python classify.py run films.csv --root "/path/to/my_films"
    python classify.py run films.csv --root "/path/to/my_films" --apply
"""

import argparse
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from classification import (
    CHOICES_NAME, CONFIG_NAME, DEFAULTS, ConfigError, Rules, count_classics, genre_suggestions, load_choices, load_config,
    make_plan, save_config, statistics, sync_classics,
)
from common import add_columns, is_film_row, read_csv, remove_empty_dirs, write_csv
from tv_lists import SOURCES, load_lists
from tv_lookup import CACHE_NAME as SITES_CACHE, candidates, pending

REQUIRED_COLUMNS = ["name", "full_path", "folder", "imdb_id", "imdb_status", "genres", "studio"]
REASONS = {
    "other_studio": "film(s) whose studio is in none of your groups (left in place)",
    "not_concerned": "film(s) not concerned by this classification (left in place)",
    "not_tv": "film(s) that are not TV movies (left in place, or moved to the \"other films\" folder)",
    "waiting": 'film(s) skipped because they are not verified yet (imdb_status "to check")',
    "sorting": "film(s) skipped because they are being sorted as duplicates (see manage_duplicates.py restore)",
}


def fail(text: str):
    sys.exit(f"Error: {text}")


def load_inventory(path: Path) -> tuple[list[str], list[dict]]:
    if not path.is_file():
        fail(f"file not found: {path}")
    columns, rows = read_csv(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        fail(f"missing columns: {', '.join(missing)}.\nRun step 2 (IMDb) first: it adds genres and studio.")
    return columns, rows


def load_rules(args: argparse.Namespace) -> Rules:
    try:
        return Rules(load_config(args.config or args.inventory.with_name(CONFIG_NAME)))
    except ConfigError as error:
        fail(str(error))


# --------------------------------------------------------------------------
# list / classics / template
# --------------------------------------------------------------------------

def command_list(args: argparse.Namespace) -> None:
    _, rows = load_inventory(args.inventory)
    rules = load_rules(args)
    stats = statistics(rows)
    print(f"{stats['films']} films with an IMDb ID.\n")
    print("Studios (number of films):")
    for name, count in stats["studios"].most_common():
        group = rules.studio_group([name]) or ""
        print(f"  {count:4d}  {name}" + (f"   -> {group}" if group else ""))
    print(f"\nGenres and genre combinations concerning at least {args.min_films} films:")
    for genres, count in genre_suggestions(stats, args.min_films):
        print(f"  {count:4d}  {' + '.join(genres)}")
    if rules.classic_votes:
        print(f"\nGreat classics (>= {rules.classic_votes} votes and rating >= {rules.classic_rating}): {count_classics(rows, rules.classic_votes, rules.classic_rating)} film(s).")


def command_classics(args: argparse.Namespace) -> None:
    columns, rows = load_inventory(args.inventory)
    rules = load_rules(args)
    changed = sync_classics(rows, rules.classic_votes, rules.classic_rating)
    write_csv(args.inventory, columns, rows)
    print(f'Genre "Classic" updated: {changed} film(s) changed, {count_classics(rows, rules.classic_votes, rules.classic_rating)} great classic(s) in the inventory.')


def command_template(args: argparse.Namespace) -> None:
    if args.output.exists() and not args.overwrite:
        fail(f"{args.output} already exists (add --overwrite to replace it).")
    save_config(args.output, DEFAULTS)
    print(f"Example configuration written: {args.output}")


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------

def command_run(args: argparse.Namespace) -> None:
    if args.source and not args.source.is_dir():
        fail(f"source folder not found: {args.source}")
    rules = load_rules(args)
    columns, rows = load_inventory(args.inventory)
    add_columns(columns, rows, ["classification_folder"])  # in memory; written only with --apply

    scope = args.source.resolve() if args.source else None
    root = scope if scope else args.root
    target_rows = [row for row in rows if is_film_row(row) and scope in Path(row["full_path"]).resolve().parents] if scope else rows
    changed = sync_classics(target_rows, rules.classic_votes, rules.classic_rating)
    if changed:
        print(f'Genre "Classic" updated for {changed} film(s) (saved with --apply).')

    if args.hallmark:
        rules.config["tv_movies"]["hallmark_list"] = str(args.hallmark)
    try:
        lists = load_lists(rules.config, args.inventory)
    except ValueError as error:
        fail(str(error))
    for production, tv_list in lists.items():
        print(f"{production} list: {len(tv_list)} movies.")
    if rules.tv_active and "Hallmark" not in lists:
        print("No Hallmark list found: Hallmark films will be sorted by genre.\nTo sort them by seasonal programming and series: python tv_lists.py fetch hallmark")
    if rules.by_studio and "Disney Channel" not in lists and any(g == "Disney Channel" for g, _ in rules.studio_groups):
        print("No Disney Channel list found: Disney Channel Original Movies cannot be told apart from other Disney films.\nDownload it with: python tv_lists.py fetch disney")
    if rules.tv_active:
        unchecked = pending(candidates(rows, rules, lists), rules, args.inventory.with_name(SITES_CACHE))
        if unchecked:
            print(f"{len(unchecked)} film(s) could be Hallmark / Reel One TV movies but were not looked up on the channel websites: python tv_lookup.py check {args.inventory}")

    try:
        plan = make_plan(rows, rules, root, lists, load_choices(args.choices or args.inventory.with_name(CHOICES_NAME)), args.source)
    except ConfigError as error:
        fail(str(error))

    for move in plan.moves:
        print(f"{move.old.name}\n  -> {move.label}/")
    if plan.skipped:
        print(f"\n{len(plan.skipped)} film(s) skipped:", file=sys.stderr)
        for message in plan.skipped:
            print(f"  - {message}", file=sys.stderr)

    print("\nSummary:")
    for folder, count in sorted(Counter(m.label for m in plan.moves).items()):
        print(f"  {count:4d}  {folder}")
    print(f"\n{len(plan.moves)} film(s) to move, {plan.counters['already_placed']} already in place.")
    if plan.counters["tv_movies"]:
        print(f"{plan.counters['tv_movies']} TV movie(s).")
    for key, text in REASONS.items():
        if plan.counters[key]:
            print(f"{plan.counters[key]} {text}.")
    if plan.ambiguous:
        print(f"\nTO SETTLE: {len(plan.ambiguous)} film(s) match several categories of equal priority and will not be moved until you choose:")
        for item in plan.ambiguous[:40]:
            print(f"  {item.film['name']}  [{item.film.get('genres', '')}]  ->  {' | '.join(item.candidates)}")
        if len(plan.ambiguous) > 40:
            print(f"  ... and {len(plan.ambiguous) - 40} more")
        print('Choose in the graphical interface ("Ambiguous films...") or in classification_choices.json, or give the categories different priorities.')

    protected = [root]
    if args.remove_empty_folders:
        would_remove = remove_empty_dirs({m.old.parent for m in plan.moves}, protected=protected, limit=args.library, apply=False, removed_files=[m.old for m in plan.moves])
        print(f"{len(would_remove)} folder(s) would become empty and be removed.")
    if not args.apply:
        print("\nPreview only: run again with --apply to move.")
        return

    history, sources = [], set()
    for move in plan.moves:
        try:
            move.new.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(move.old), str(move.new))
        except OSError as error:
            print(f"Failed: {move.old.name} ({error})", file=sys.stderr)
            continue
        move.film["full_path"], move.film["folder"], move.film["name"] = str(move.new), str(move.new.parent), move.new.name
        history.append({"old_path": str(move.old), "new_path": str(move.new)})
        sources.add(move.old.parent)

    write_csv(args.inventory, columns, rows)
    print(f"{len(history)} film(s) moved. Inventory updated: {args.inventory}")
    if history:  # nothing moved = nothing to undo: no empty history
        history_path = args.history or Path(f"classification_history_{datetime.now():%Y%m%d_%H%M%S}.csv")
        write_csv(history_path, ["old_path", "new_path"], history)
        print(f"History: {history_path}")
    if args.remove_empty_folders:
        removed = remove_empty_dirs(sources, protected=protected, limit=args.library)
        print(f"{len(removed)} empty folder(s) removed.")
        for folder in removed:
            print(f"  - {folder}")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Organize films by studio, by genre or as TV movies.")
    commands = parser.add_subparsers(dest="command", required=True)

    template = commands.add_parser("template", help="write an example configuration")
    template.add_argument("output", type=Path, nargs="?", default=Path(CONFIG_NAME))
    template.add_argument("--overwrite", action="store_true")

    for name, help_text in (("list", "studios and genres of the inventory"), ("classics", 'update the "Classic" genre'), ("run", "organize the films")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("inventory", type=Path, help="CSV completed by find_imdb_ids.py")
        command.add_argument("--config", type=Path, default=None, help=f"configuration (default: {CONFIG_NAME} next to the CSV)")
    commands.choices["list"].add_argument("--min-films", type=int, default=5, help="only show genres concerning at least this number of films (default: 5)")
    run = commands.choices["run"]
    run.add_argument("--root", type=Path, required=True, help="destination folder (created if needed)")
    run.add_argument("--source", type=Path, default=None, help="classify only files inside this folder (including subfolders)")
    run.add_argument("--hallmark", type=Path, default=None, help=f"Hallmark list (default: {SOURCES['hallmark']['file']} next to the inventory)")
    run.add_argument("--choices", type=Path, default=None, help=f"answers for ambiguous films (default: {CHOICES_NAME} next to the CSV)")
    run.add_argument("--remove-empty-folders", action="store_true", help="remove the source folders left empty")
    run.add_argument("--library", type=Path, default=None, help="limit of the empty-folder cleanup")
    run.add_argument("--apply", action="store_true", help="really move (without it: preview)")
    run.add_argument("--history", type=Path, default=None, help="history CSV (default: classification_history_<date>.csv)")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    {"template": command_template, "list": command_list, "classics": command_classics, "run": command_run}[args.command](args)


if __name__ == "__main__":
    main()
