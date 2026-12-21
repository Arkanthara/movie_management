#!/usr/bin/env python3
"""Find out whether a film is a Hallmark or a Reel One Entertainment TV movie by asking the channel websites.

Order of the checks for a film (the first source that knows it decides):
    1. the Wikipedia lists (done at classification time: Hallmark list, Disney Channel list);
    2. hallmarkchannel.com   https://www.hallmarkchannel.com/christmas-under-wraps  answers -> Hallmark;
    3. studiotf1america.com  https://www.studiotf1america.com/programming/the-boxer-and-the-butterfly/  answers -> Reel One Entertainment.
A film that is on both sites ("We Met in December") is Hallmark, because Hallmark is checked first.
The sites and their order are the "site_checks" of the configuration.

Which films are looked up? Only those that can be such TV movies: IMDb type "tvMovie" (or unknown), not in a Wikipedia
list, not an episode, and whose studio is not a major one (Universal, Warner Bros, Disney...: "major_studios" of the
configuration). The English title gives the web address ("Christmas Under Wraps" -> christmas-under-wraps).

The result is written in the tv_production column of the inventory ("Hallmark", "Reel One Entertainment" or empty) and
used by classify.py like a studio.

Not getting blocked (the sites are visited like a careful human would):
    - one request every 2 seconds (--delay), at most 300 requests per run (--limit): run it again later for the rest;
    - robots.txt of each site is read and obeyed;
    - every answer, including "not found", is cached in tv_sites_cache.json: a film is never asked twice;
    - "429 Too many requests": the Retry-After delay is obeyed, the rhythm slows down, and after repeated refusals the
      run stops cleanly (everything done so far is saved: run it again later);
    - "403 Forbidden": the run stops at once.

Examples:
    python tv_lookup.py check films.csv --dry-run     list the films that would be looked up (no request)
    python tv_lookup.py check films.csv               do it
"""

import argparse
import json
import re
import sys
import urllib.parse
import urllib.robotparser
from datetime import date
from pathlib import Path

from classification import CONFIG_NAME, ConfigError, Rules, film_studios, load_config, separate_studios
from common import add_columns, film_titles, is_film_row, normalize, read_csv, status_usable, write_csv
from http_polite import Blocked, PoliteClient, RateLimited, Unreachable
from tv_lists import load_lists

CACHE_NAME = "tv_sites_cache.json"
DEFAULT_DELAY = 2.0
DEFAULT_LIMIT = 300
SAVE_EVERY = 20
RE_ARTICLE = re.compile(r"^(the|a|an)\s+", re.IGNORECASE)


def slugs(title: str) -> list[str]:
    """Web address names of a title: "Christmas Under Wraps" -> ["christmas-under-wraps"]; a leading article gives a second try."""
    def slugify(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", normalize(text.replace("'", "").replace("’", ""))).strip("-")
    found = [slugify(title)]
    if RE_ARTICLE.match(title.strip()):
        found.append(slugify(RE_ARTICLE.sub("", title.strip())))
    return [s for i, s in enumerate(found) if s and s not in found[:i]]


def film_slugs(film: dict) -> list[str]:
    result = []
    for title in film_titles(film):
        for slug in slugs(title):
            if slug not in result:
                result.append(slug)
    return result


def candidates(rows: list[dict], rules: Rules, lists: dict) -> list[dict]:
    """Films that deserve a look on the TV channel websites (see the header of this file)."""
    result = []
    for film in filter(is_film_row, rows):
        if not film_titles(film) or film.get("episode") or film.get("tv_production") or not status_usable(film.get("imdb_status", "")):
            continue
        if film.get("imdb_type", "tvMovie") not in ("", "tvMovie"):
            continue
        studios, entries = film_studios(film, lists)
        if entries or rules.is_major(separate_studios(film.get("studio", ""))[0]):
            continue
        result.append(film)
    return result


class SiteChecker:
    """Asks the websites politely, remembers every answer, obeys robots.txt and the request budget."""

    def __init__(self, rules: Rules, cache_file: Path, client: PoliteClient, limit: int, refresh: bool = False):
        self.sites, self.cache_file, self.client, self.limit, self.refresh = rules.site_checks, cache_file, client, limit, refresh
        try:
            self.cache = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.cache = {}
        self.robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.refused: set[str] = set()   # sites that forbid these pages in robots.txt

    def save(self) -> None:
        self.cache_file.write_text(json.dumps(self.cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")

    def _allowed(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self.robots:
            parser = urllib.robotparser.RobotFileParser()
            response = self.client.request(f"{site}/robots.txt")
            if response.status == 200:
                parser.parse(response.body.decode("utf-8", "replace").splitlines())
                self.robots[site] = parser
            else:
                self.robots[site] = None  # no robots.txt: everything is allowed
        parser = self.robots[site]
        return parser is None or parser.can_fetch(self.client.user_agent, url)

    def exists(self, url: str, slug: str) -> bool:
        """True if the page exists (HTTP 200, not redirected to another page such as the home page)."""
        response = self.client.request(url, read=False)
        return response.status == 200 and urllib.parse.urlsplit(response.url).path.rstrip("/").endswith(slug)

    def production_of(self, film: dict) -> str:
        """"Hallmark", "Reel One Entertainment"... or "" (sites tried in order). Raises RateLimited / Blocked / Unreachable."""
        for production, template in self.sites:
            for slug in film_slugs(film):
                url, key = template.format(slug=slug), f"{production}|{slug}"
                if key not in self.cache or self.refresh:
                    if self.client.requests >= self.limit:
                        raise RateLimited(f"request limit of this run reached ({self.limit})")
                    if production in self.refused or not self._allowed(url):
                        self.refused.add(production)
                        continue
                    self.cache[key] = {"found": self.exists(url, slug), "date": date.today().isoformat()}
                if self.cache[key]["found"]:
                    return production
        return ""


def pending(films: list[dict], rules: Rules, cache_file: Path) -> list[dict]:
    """Candidate films that the websites have not been asked about yet (no request is sent)."""
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    unknown = []
    for film in films:
        keys = [f"{production}|{slug}" for production, _ in rules.site_checks for slug in film_slugs(film)]
        if not any(cache.get(k, {}).get("found") for k in keys) and not all(k in cache for k in keys):
            unknown.append(film)
    return unknown


def command_check(args: argparse.Namespace) -> None:
    if not args.inventory.is_file():
        sys.exit(f"Error: file not found: {args.inventory}")
    try:
        config = load_config(args.config or args.inventory.with_name(CONFIG_NAME))
        rules = Rules(config)
    except ConfigError as error:
        sys.exit(f"Error: {error}")
    columns, rows = read_csv(args.inventory)
    if "imdb_status" not in columns:
        sys.exit("Error: run step 2 (IMDb) first.")
    add_columns(columns, rows, ["tv_production"])
    lists = load_lists(config, args.inventory)
    todo = candidates(rows, rules, lists)
    if "imdb_type" not in columns or not any(r.get("imdb_type") for r in rows):
        print('Note: the imdb_type column is empty (run step 2 again): every film that is not from a major studio is a candidate.')
    print(f"{len(todo)} film(s) to look up ({len(lists)} Wikipedia list(s) loaded; sites: {', '.join(p for p, _ in rules.site_checks)}).")
    if args.dry_run:
        for film in todo[:60]:
            print(f"  {film.get('title_en') or film['title_fr']}  [{film.get('studio') or 'no studio'}]")
        return

    checker = SiteChecker(rules, args.inventory.with_name(CACHE_NAME), PoliteClient(min_delay=args.delay), args.limit, args.refresh)
    found, stopped = 0, None
    try:
        for number, film in enumerate(todo, 1):
            print(f"PROGRESS {number}/{len(todo)}", flush=True)
            production = checker.production_of(film)
            film["tv_production"] = production
            if production:
                found += 1
                print(f"{film.get('title_en') or film['title_fr']}  ->  {production}")
            if number % SAVE_EVERY == 0:
                checker.save()
                write_csv(args.inventory, columns, rows)
    except RateLimited as error:
        stopped = f"Warning: stopped early ({error}). Everything done so far is saved: run this command again later to continue."
    except Blocked as error:
        stopped = f"Error: {error}. Stopped to avoid getting blocked; try again much later, or with a bigger --delay."
    except Unreachable as error:
        stopped = f"Warning: Internet or the site cannot be reached ({error}). Everything done so far is saved."
    finally:
        checker.save()
        write_csv(args.inventory, columns, rows)
    print(f"\n{found} film(s) identified as Hallmark / Reel One this run; {checker.client.requests} request(s) sent. Inventory updated: {args.inventory}")
    if checker.refused:
        print(f"Note: robots.txt asks not to visit these pages, so they were skipped: {', '.join(sorted(checker.refused))}.")
    if stopped:
        print(stopped, file=sys.stderr if stopped.startswith("Error") else sys.stdout)
        if stopped.startswith("Error"):
            sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Look up films on the Hallmark and Studio TF1 America websites.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="look up the candidate films")
    check.add_argument("inventory", type=Path)
    check.add_argument("--config", type=Path, default=None, help=f"configuration (default: {CONFIG_NAME} next to the inventory)")
    check.add_argument("--delay", type=float, default=DEFAULT_DELAY, help=f"seconds between two requests (default: {DEFAULT_DELAY})")
    check.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help=f"maximum number of requests in this run (default: {DEFAULT_LIMIT})")
    check.add_argument("--refresh", action="store_true", help="ask the sites again even for films already in the cache")
    check.add_argument("--dry-run", action="store_true", help="only list the films that would be looked up")
    command_check(parser.parse_args())


if __name__ == "__main__":
    main()
