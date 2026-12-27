# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Step 5: put the films into folders, by studio, genre or as TV movies (preview unless --apply).

The rules are in classification.json, next to the inventory (the interface writes it; "template" gives
an example). Films matching several categories of equal priority wait until you choose.
"""

import argparse
from collections import Counter
from pathlib import Path

from film_library.commands.common import fail, load_inventory, parser, report_skipped, timestamped
from film_library.core import planner
from film_library.core.files import move, remove_empty_dirs
from film_library.core.inventory import add_columns, films_in, set_location, write_csv
from film_library.core.rules import (
    CHOICES_NAME,
    CONFIG_NAME,
    DEFAULTS,
    DISNEY_CHANNEL,
    HALLMARK,
    ConfigError,
    Rules,
    load_choices,
    load_config,
    save_config,
)
from film_library.core.tvlists import SOURCES, load_lists
from film_library.web.channels import CACHE_NAME as SITES_CACHE
from film_library.web.channels import SiteChecker, candidates

REQUIRED_COLUMNS = ["name", "full_path", "folder", "imdb_id", "imdb_status", "genres", "studio"]
HISTORY_COLUMNS = ["old_path", "new_path"]
LISTED_AMBIGUOUS = 40
REASONS = {
    "other_studio": "film(s) whose studio is in none of your groups (left in place)",
    "not_concerned": "film(s) not concerned by this classification (left in place)",
    "not_tv": 'film(s) that are not TV movies (left in place, or moved to the "other films" folder)',
    "waiting": 'film(s) skipped because they are not verified yet (imdb_status "to check")',
    "sorting": 'film(s) skipped because they are being sorted as duplicates (see the "duplicates restore" command)',
}


def _load(path: Path) -> tuple[list[str], list[dict]]:
    return load_inventory(path, REQUIRED_COLUMNS, "\nRun step 2 (IMDb) first: it adds genres and studio.")


def _rules(args: argparse.Namespace) -> Rules:
    try:
        return Rules(load_config(args.config or args.inventory.with_name(CONFIG_NAME)))
    except ConfigError as error:
        fail(str(error))


def show_statistics(args: argparse.Namespace) -> None:
    _, rows = _load(args.inventory)
    rules = _rules(args)
    stats = planner.statistics(rows)
    print(f"{stats['films']} films with an IMDb ID.\n")
    print("Studios (number of films):")
    for name, count in stats["studios"].most_common():
        group = rules.studio_group([name])
        print(f"  {count:4d}  {name}" + (f"   -> {group}" if group else ""))
    print(f"\nGenres and genre combinations concerning at least {args.min_films} films:")
    for genres, count in planner.genre_suggestions(stats, args.min_films):
        print(f"  {count:4d}  {' + '.join(genres)}")
    if rules.classic_votes:
        classics = planner.count_classics(rows, rules.classic_votes, rules.classic_rating)
        thresholds = f">= {rules.classic_votes} votes and rating >= {rules.classic_rating}"
        print(f"\nGreat classics ({thresholds}): {classics} film(s).")


def update_classics(args: argparse.Namespace) -> None:
    columns, rows = _load(args.inventory)
    rules = _rules(args)
    changed = planner.sync_classics(rows, rules.classic_votes, rules.classic_rating)
    write_csv(args.inventory, columns, rows)
    classics = planner.count_classics(rows, rules.classic_votes, rules.classic_rating)
    print(f'Genre "Classic" updated: {changed} film(s) changed, {classics} great classic(s) in the inventory.')


def write_template(args: argparse.Namespace) -> None:
    if args.output.exists() and not args.overwrite:
        fail(f"{args.output} already exists (add --overwrite to replace it).")
    save_config(args.output, DEFAULTS)
    print(f"Example configuration written: {args.output}")


def print_missing_sources(args: argparse.Namespace, rules: Rules, rows: list[dict], lists: dict) -> None:
    """Tell what would make the classification of TV movies and Disney films better."""
    if rules.tv_active and HALLMARK not in lists:
        print(
            "No Hallmark list found: Hallmark films will be sorted by genre.\n"
            'To sort them by seasonal programming and series, run the command "tv-lists fetch hallmark".'
        )
    wants_disney_channel = any(group == DISNEY_CHANNEL for group, _ in rules.studio_groups)
    if rules.by_studio and DISNEY_CHANNEL not in lists and wants_disney_channel:
        print(
            "No Disney Channel list found: Disney Channel Original Movies cannot be told apart from other Disney "
            'films.\nDownload it with the command "tv-lists fetch disney".'
        )
    if rules.tv_active:
        checker = SiteChecker(rules, args.inventory.with_name(SITES_CACHE))
        if unchecked := checker.pending(candidates(rows, rules, lists)):
            print(
                f"{len(unchecked)} film(s) could be Hallmark / Reel One TV movies but were not looked up on the "
                f'channel websites: run the command "tv-sites check {args.inventory}".'
            )


def print_plan(plan: planner.Plan) -> None:
    for item in plan.moves:
        print(f"{item.old.name}\n  -> {item.label}/")
    report_skipped(plan.skipped)
    print("\nSummary:")
    for folder, count in sorted(Counter(item.label for item in plan.moves).items()):
        print(f"  {count:4d}  {folder}")
    print(f"\n{len(plan.moves)} film(s) to move, {plan.counters['already_placed']} already in place.")
    if plan.counters["tv_movies"]:
        print(f"{plan.counters['tv_movies']} TV movie(s).")
    for key, text in REASONS.items():
        if plan.counters[key]:
            print(f"{plan.counters[key]} {text}.")
    if not plan.ambiguous:
        return
    print(
        f"\nTO SETTLE: {len(plan.ambiguous)} film(s) match several categories of equal priority "
        "and will not be moved until you choose:"
    )
    for item in plan.ambiguous[:LISTED_AMBIGUOUS]:
        print(f"  {item.film['name']}  [{item.film.get('genres', '')}]  ->  {' | '.join(item.candidates)}")
    if len(plan.ambiguous) > LISTED_AMBIGUOUS:
        print(f"  ... and {len(plan.ambiguous) - LISTED_AMBIGUOUS} more")
    print(
        'Choose in the graphical interface ("Ambiguous films...") or in classification_choices.json, '
        "or give the categories different priorities."
    )


def organize(args: argparse.Namespace) -> None:
    if args.source and not args.source.is_dir():
        fail(f"source folder not found: {args.source}")
    rules = _rules(args)
    columns, rows = _load(args.inventory)
    add_columns(columns, rows, ["classification_folder"])  # in memory; written only with --apply

    scope = args.source.resolve() if args.source else None
    root = scope or args.root
    if changed := planner.sync_classics(films_in(rows, scope), rules.classic_votes, rules.classic_rating):
        print(f'Genre "Classic" updated for {changed} film(s) (saved with --apply).')

    if args.hallmark:
        rules.config["tv_movies"]["hallmark_list"] = str(args.hallmark)
    try:
        lists = load_lists(rules.config, args.inventory)
    except ValueError as error:
        fail(str(error))
    for production, tv_list in lists.items():
        print(f"{production} list: {len(tv_list)} movies.")
    print_missing_sources(args, rules, rows, lists)

    choices = load_choices(args.choices or args.inventory.with_name(CHOICES_NAME))
    try:
        plan = planner.make_plan(rows, rules, root, lists, choices, args.source)
    except ConfigError as error:
        fail(str(error))
    print_plan(plan)

    old_paths = [item.old for item in plan.moves]
    cleanup = {"protected": [root], "limit": args.library}
    if args.remove_empty_folders:
        emptied = remove_empty_dirs({p.parent for p in old_paths}, **cleanup, apply=False, removed_files=old_paths)
        print(f"{len(emptied)} folder(s) would become empty and be removed.")
    if not args.apply:
        print("\nPreview only: run again with --apply to move.")
        return
    apply_plan(args, plan, columns, rows, cleanup)


def apply_plan(args: argparse.Namespace, plan: planner.Plan, columns: list, rows: list, cleanup: dict) -> None:
    history, sources = [], set()
    for item in plan.moves:
        if not move(item.old, item.new):
            continue
        set_location(item.film, item.new)
        history.append({"old_path": str(item.old), "new_path": str(item.new)})
        sources.add(item.old.parent)
    write_csv(args.inventory, columns, rows)
    print(f"{len(history)} film(s) moved. Inventory updated: {args.inventory}")
    if history:  # nothing moved = nothing to undo: no empty history
        history_path = args.history or timestamped("classification_history")
        write_csv(history_path, HISTORY_COLUMNS, history)
        print(f"History: {history_path}")
    if args.remove_empty_folders:
        removed = remove_empty_dirs(sources, **cleanup)
        print(f"{len(removed)} empty folder(s) removed.")
        for folder in removed:
            print(f"  - {folder}")


def main(argv: list[str]) -> None:
    arguments = parser("organize", "Organize films by studio, by genre or as TV movies.")
    commands = arguments.add_subparsers(dest="command", required=True)

    template = commands.add_parser("template", help="write an example configuration")
    template.add_argument("output", type=Path, nargs="?", default=Path(CONFIG_NAME))
    template.add_argument("--overwrite", action="store_true")
    template.set_defaults(function=write_template)

    subcommands = {}
    for name, function, help_text in (
        ("list", show_statistics, "studios and genres of the inventory"),
        ("classics", update_classics, 'update the "Classic" genre'),
        ("run", organize, "organize the films"),
    ):
        sub = subcommands[name] = commands.add_parser(name, help=help_text)
        sub.add_argument("inventory", type=Path, help='CSV completed by "identify"')
        sub.add_argument("--config", type=Path, help=f"configuration (default: {CONFIG_NAME} next to the CSV)")
        sub.set_defaults(function=function)
    subcommands["list"].add_argument("--min-films", type=int, default=5, help="minimum films per genre (default: 5)")

    run = subcommands["run"]
    run.add_argument("--root", type=Path, required=True, help="destination folder (created if needed)")
    run.add_argument("--source", type=Path, help="classify only files inside this folder (including subfolders)")
    run.add_argument("--hallmark", type=Path, help=f"Hallmark list (default: {SOURCES['hallmark']['file']})")
    run.add_argument("--choices", type=Path, help=f"answers for ambiguous films (default: {CHOICES_NAME})")
    run.add_argument("--remove-empty-folders", action="store_true", help="remove the source folders left empty")
    run.add_argument("--library", type=Path, help="limit of the empty-folder cleanup")
    run.add_argument("--apply", action="store_true", help="really move (without it: preview)")
    run.add_argument("--history", type=Path, help="history CSV (default: classification_history_<date>.csv)")

    args = arguments.parse_args(argv)
    args.function(args)
