# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Ask the Hallmark and Studio TF1 America websites whether films are their TV movies.

Only plausible ones are looked up: verified, not in a Wikipedia list, not an episode, not from a major
studio. Answers are cached, so an interrupted run resumes where it stopped.
"""

import argparse
import sys
from pathlib import Path

from film_library.commands.common import fail, parser, require_file
from film_library.core import progress
from film_library.core.inventory import add_columns, read_csv, write_csv
from film_library.core.rules import CONFIG_NAME, ConfigError, Rules, load_config
from film_library.core.tvlists import load_lists
from film_library.web.channels import CACHE_NAME, DEFAULT_DELAY, DEFAULT_LIMIT, SiteChecker, candidates
from film_library.web.client import Blocked, PoliteClient, RateLimited, Unreachable

SAVE_EVERY = 20  # films between two saves


def _title(film: dict) -> str:
    return film.get("title_en") or film["title_fr"]


def check(args: argparse.Namespace) -> None:
    require_file(args.inventory)
    try:
        config = load_config(args.config or args.inventory.with_name(CONFIG_NAME))
        rules = Rules(config)
    except ConfigError as error:
        fail(str(error))
    columns, rows = read_csv(args.inventory)
    if "imdb_status" not in columns:
        fail("run step 2 (IMDb) first.")
    add_columns(columns, rows, ["tv_production"])
    lists = load_lists(config, args.inventory)
    films = candidates(rows, rules, lists)
    if "imdb_type" not in columns or not any(row.get("imdb_type") for row in rows):
        print(
            "Note: the imdb_type column is empty (run step 2 again): every film that is not from a major studio "
            "is a candidate."
        )
    sites = ", ".join(production for production, _ in rules.site_checks)
    print(f"{len(films)} film(s) to look up ({len(lists)} Wikipedia list(s) loaded; sites: {sites}).")
    if args.dry_run:
        for film in films[:60]:
            print(f"  {_title(film)}  [{film.get('studio') or 'no studio'}]")
        return

    client = PoliteClient(min_delay=args.delay)
    checker = SiteChecker(rules, args.inventory.with_name(CACHE_NAME), client, args.limit, args.refresh)

    def save() -> None:
        checker.save()
        write_csv(args.inventory, columns, rows)

    found, warning, blocked = 0, None, None
    try:
        for number, film in enumerate(films, 1):
            progress.step(number, len(films))
            film["tv_production"] = production = checker.production_of(film)
            if production:
                found += 1
                print(f"{_title(film)}  ->  {production}")
            if number % SAVE_EVERY == 0:
                save()
    except RateLimited as error:
        warning = (
            f"Warning: stopped early ({error}). Everything done so far is saved: run this command again later "
            "to continue."
        )
    except Blocked as error:
        blocked = f"Error: {error}. Stopped to avoid getting blocked; try again much later, or with a bigger --delay."
    except Unreachable as error:
        warning = f"Warning: Internet or the site cannot be reached ({error}). Everything done so far is saved."
    finally:
        save()
    print(
        f"\n{found} film(s) identified as Hallmark / Reel One this run; {client.requests} request(s) sent. "
        f"Inventory updated: {args.inventory}"
    )
    if checker.refused:
        refused = ", ".join(sorted(checker.refused))
        print(f"Note: robots.txt asks not to visit these pages, so they were skipped: {refused}.")
    if warning:
        print(warning)
    if blocked:
        sys.exit(blocked)


def main(argv: list[str]) -> None:
    arguments = parser("tv-sites", "Look up films on the Hallmark and Studio TF1 America websites.")
    commands = arguments.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("check", help="look up the candidate films")
    sub.add_argument("inventory", type=Path)
    sub.add_argument("--config", type=Path, help=f"configuration (default: {CONFIG_NAME} next to the inventory)")
    sub.add_argument("--delay", type=float, default=DEFAULT_DELAY, help="seconds between two requests (default: 2)")
    sub.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="maximum requests in this run (default: 300)")
    sub.add_argument("--refresh", action="store_true", help="ask again even for films already in the cache")
    sub.add_argument("--dry-run", action="store_true", help="only list the films that would be looked up")
    check(arguments.parse_args(argv))
