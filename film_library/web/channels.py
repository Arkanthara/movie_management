# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Is a film a Hallmark or Reel One Entertainment TV movie? Ask the channel websites.

The sites (configuration "site_checks") are tried in order with a web address made from the title; the
first page that exists decides. Only plausible TV movies are looked up, robots.txt is obeyed, and every
answer (including "not found") is cached so that a film is never asked twice.
"""

import re
import urllib.parse
import urllib.robotparser
from datetime import date
from pathlib import Path

from film_library.core.files import read_json, write_json
from film_library.core.inventory import is_film_row, status_usable
from film_library.core.naming import film_titles, normalize
from film_library.core.planner import film_studios, separate_studios
from film_library.core.rules import Rules
from film_library.web.client import PoliteClient, RateLimited

CACHE_NAME = "tv_sites_cache.json"
DEFAULT_DELAY = 2.0
DEFAULT_LIMIT = 300
RE_ARTICLE = re.compile(r"^(the|a|an)\s+", re.IGNORECASE)


def slugs(title: str) -> list[str]:
    """ "The Christmas Card" -> ["the-christmas-card", "christmas-card"]."""

    def slugify(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", normalize(text.replace("'", "").replace("’", ""))).strip("-")

    found = [slugify(title)]
    if RE_ARTICLE.match(title.strip()):
        found.append(slugify(RE_ARTICLE.sub("", title.strip())))
    return list(dict.fromkeys(filter(None, found)))


def film_slugs(film: dict) -> list[str]:
    return list(dict.fromkeys(slug for title in film_titles(film) for slug in slugs(title)))


def candidates(rows: list[dict], rules: Rules, lists: dict) -> list[dict]:
    """Verified TV movies, not in a list, not an episode, not from a major studio, not already found."""
    result = []
    for film in filter(is_film_row, rows):
        if not film_titles(film) or film.get("episode") or film.get("tv_production"):
            continue
        if not status_usable(film.get("imdb_status", "")) or film.get("imdb_type", "tvMovie") not in ("", "tvMovie"):
            continue
        _, entries = film_studios(film, lists)
        if not entries and not rules.is_major(separate_studios(film.get("studio", ""))):
            result.append(film)
    return result


class SiteChecker:
    """Asks the websites politely, remembers every answer, obeys robots.txt and the request budget."""

    def __init__(
        self,
        rules: Rules,
        cache_file: Path,
        client: PoliteClient | None = None,
        limit: int = DEFAULT_LIMIT,
        refresh: bool = False,
    ):
        self.sites, self.cache_file, self.client = rules.site_checks, cache_file, client
        self.limit, self.refresh = limit, refresh
        self.cache = read_json(cache_file, {})
        self.robots = {}  # site -> RobotFileParser, None if it has no robots.txt
        self.refused: set[str] = set()  # productions whose pages robots.txt forbids

    def save(self) -> None:
        write_json(self.cache_file, self.cache, indent=0, sort_keys=True)

    def pending(self, films: list[dict]) -> list[dict]:
        """Films the websites have not been asked about yet (no request is sent)."""
        unknown = []
        for film in films:
            keys = [f"{production}|{slug}" for production, _ in self.sites for slug in film_slugs(film)]
            if not any(self.cache.get(k, {}).get("found") for k in keys) and not all(k in self.cache for k in keys):
                unknown.append(film)
        return unknown

    def _allowed(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self.robots:
            response = self.client.request(f"{site}/robots.txt")
            parser = urllib.robotparser.RobotFileParser()
            parser.parse(response.body.decode("utf-8", "replace").splitlines())
            self.robots[site] = parser if response.status == 200 else None
        parser = self.robots[site]
        return parser is None or parser.can_fetch(self.client.user_agent, url)

    def _exists(self, url: str, slug: str) -> bool:
        """HTTP 200 without a redirection to another page (such as the home page)."""
        response = self.client.request(url, read=False)
        return response.status == 200 and urllib.parse.urlsplit(response.url).path.rstrip("/").endswith(slug)

    def production_of(self, film: dict) -> str:
        """Production found on the websites, or "". Raises RateLimited, Blocked or Unreachable."""
        for production, template in self.sites:
            for slug in film_slugs(film):
                url, key = template.format(slug=slug), f"{production}|{slug}"
                if key not in self.cache or self.refresh:
                    if self.client.requests >= self.limit:
                        raise RateLimited(f"request limit of this run reached ({self.limit})")
                    if production in self.refused or not self._allowed(url):
                        self.refused.add(production)
                        continue
                    self.cache[key] = {"found": self._exists(url, slug), "date": date.today().isoformat()}
                if self.cache[key]["found"]:
                    return production
        return ""
