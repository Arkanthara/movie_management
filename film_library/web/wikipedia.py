# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Download of the TV movie lists from Wikipedia (Hallmark Channel and Disney Channel original movies).

The films are listed in several pages (found through the API, redirects excluded). On Hallmark pages a
short code after the title gives the seasonal programming block: "Romance in the Air (SN)". Pages are
cached on disk so that they are never downloaded twice within a week.
"""

import json
import re
import time
import urllib.parse
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from film_library.core import progress
from film_library.core.naming import normalize
from film_library.core.tvlists import SOURCES
from film_library.web.client import PoliteClient, RateLimited, Unreachable

API_URL = "https://en.wikipedia.org/w/api.php"
CACHE_DAYS = 7
# Code written after a title -> programming block. Unknown codes are reported by the "fetch" command.
PROGRAMMING_CODES = {
    "ctc": "Countdown to Christmas", "moc": "Miracles of Christmas", "cij": "Christmas in July",
    "sn": "Summer Nights", "fil": "Fall Into Love", "fh": "Fall Into Love", "sil": "Spring Into Love",
    "sf": "Spring Into Love", "jw": "June Weddings", "lea": "Loveuary", "w": "Winterfest", "wf": "Winterfest",
    "we": "Winter Escape", "nynm": "New Year, New Movies", "mw": "Mystery Wheel", "sm": "Signature Mystery",
    "mm": "Mystery Movie", "wft": "Walden Family Theater", "hhof": "Hallmark Hall of Fame",
}  # fmt: skip
RE_CODE = re.compile(r"\s*\(([A-Za-z]{1,5})\)\s*$")
RE_FOOTNOTE = re.compile(r"\[(?:\d+|[a-z]|edit|citation needed)\]")
RE_YEAR = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")
TITLE_HEADERS = {"movie", "title", "film", "movie title", "film title"}


def _text(parts: list[str]) -> str:
    return RE_FOOTNOTE.sub("", " ".join("".join(parts).split())).strip()


class _PageParser(HTMLParser):
    """Collects the headings and the tables (rowspan / colspan expanded) of a page, in order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []  # ("heading", level, text) or ("table", rows)
        self._heading = None  # [level, text parts]
        self._table = None
        self._row = None  # [(text, rowspan, colspan)]
        self._cell = None  # [text parts, rowspan, colspan]
        self._carry = {}  # column -> (rows left, text), for rowspans

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("h2", "h3", "h4"):
            self._heading = [int(tag[1]), []]
        elif tag == "table":
            self._table, self._carry = [], {}
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            spans = (int(re.sub(r"\D", "", attrs.get(name) or "") or 1) for name in ("rowspan", "colspan"))
            self._cell = [[], *spans]
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4") and self._heading:
            self.items.append(("heading", self._heading[0], _text(self._heading[1])))
            self._heading = None
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((_text(self._cell[0]), self._cell[1], self._cell[2]))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            self._table.append(self._expand(self._row))
            self._row = None
        elif tag == "table" and self._table is not None:
            self.items.append(("table", self._table))
            self._table = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[0].append(data)
        elif self._heading is not None:
            self._heading[1].append(data)

    def _expand(self, row):
        """Place the cells in their columns, repeating the cells that span several rows."""
        out, cells = [], iter(row)
        while True:
            column = len(out)
            if column in self._carry:
                left, text = self._carry.pop(column)
                out.append(text)
                if left > 1:
                    self._carry[column] = (left - 1, text)
                continue
            if (cell := next(cells, None)) is None:
                return out
            text, rowspan, colspan = cell
            for _ in range(colspan):
                if rowspan > 1:
                    self._carry[len(out)] = (rowspan - 1, text)
                out.append(text)


def _find_column(header: list[str], *words: str) -> int | None:
    return next((i for i, cell in enumerate(header) if any(word in cell.lower() for word in words)), None)


def _movie(row: list[str], title_column: int, date_column: int | None, year_heading: str) -> dict:
    title, code = row[title_column].strip().strip('"“”').strip(), ""
    match = RE_CODE.search(title)
    if match and any(char.isupper() for char in match.group(1)):
        title, code = title[: match.start()].strip(), match.group(1)
    airdate = row[date_column].strip() if date_column is not None and len(row) > date_column else ""
    year = RE_YEAR.search(airdate) or RE_YEAR.search(year_heading)
    return {
        "year": year.group() if year else "",
        "title": title,
        "series": "",
        "seasonal_programming": PROGRAMMING_CODES.get(code.lower(), ""),
        "programming_code": code,
        "original_airdate": airdate,
        "imdb_id": "",
    }


def extract_movies(html: str, page_title: str) -> tuple[list[dict], list[str]]:
    """(movies, series names) found in one page."""
    parser = _PageParser()
    parser.feed(html)
    movies, series_names = [], []
    year_heading = channel = ""
    for kind, *content in parser.items:
        if kind == "heading":
            level, text = content
            if re.fullmatch(r"(19|20)\d{2}", text):
                year_heading = text
            elif level >= 3 or "hallmark" in text.lower():
                channel = text
            continue
        rows = content[0]
        headers = TITLE_HEADERS | {"series name"}
        start = next((i for i, row in enumerate(rows) if {cell.lower() for cell in row} & headers), None)
        if start is None:
            continue
        header, body = rows[start], rows[start + 1 :]
        series_column = _find_column(header, "series name")
        if series_column is not None:  # table of film series (main page)
            names = (row[series_column] for row in body if len(row) > series_column and row[series_column].strip())
            series_names += [name.rstrip("*†‡ ").strip() for name in names]
            continue
        title_column = next((i for i, cell in enumerate(header) if cell.lower() in TITLE_HEADERS), None)
        if title_column is None:
            continue
        date_column = _find_column(header, "airdate", "premiere", "release", "date")
        for row in body:
            if len(row) <= title_column or not row[title_column].strip() or row[title_column].lower() in TITLE_HEADERS:
                continue
            movie = _movie(row, title_column, date_column, year_heading)
            movies.append({**movie, "channel": channel, "source_page": page_title})
    return movies, series_names


def detect_series(title: str, series_names: list[str]) -> str:
    """The series whose name starts the title ("Garage Sale Mystery: The Wedding Dress")."""

    def key_of(text: str) -> str:
        return normalize(re.sub(r"^(the|a)\s+", "", text, flags=re.IGNORECASE))

    normalized = key_of(title)
    for name in sorted(set(series_names), key=len, reverse=True):
        key = key_of(name)
        if len(key.split()) >= 2 and normalized.startswith(key) and len(normalized) > len(key):
            return name
    return ""


class WikipediaStopped(Exception):
    """Wikipedia limits the requests or cannot be reached. Downloaded pages stay in the cache."""


class PageCache:
    """HTML of the downloaded pages, valid for CACHE_DAYS."""

    def __init__(self, folder: Path, refresh: bool = False):
        self.folder, self.refresh = folder, refresh

    def _file(self, title: str) -> Path:
        return self.folder / (re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_") + ".html")

    def get(self, title: str) -> str | None:
        file = self._file(title)
        if not self.refresh and file.is_file() and time.time() - file.stat().st_mtime < CACHE_DAYS * 86400:
            return file.read_text(encoding="utf-8")
        return None

    def put(self, title: str, html: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._file(title).write_text(html, encoding="utf-8")


def _api(client: PoliteClient, **params) -> dict:
    """One API call. maxlag: Wikipedia asks bots to wait when its servers are busy."""
    url = f"{API_URL}?{urllib.parse.urlencode({**params, 'format': 'json', 'formatversion': 2, 'maxlag': 5})}"
    for _ in range(3):
        response = client.request(url)
        data = json.loads(response.body.decode("utf-8")) if response.body else {}
        if data.get("error", {}).get("code") != "maxlag":
            return data
        time.sleep(10)
    raise RateLimited("Wikipedia servers are busy")


def discover_pages(client: PoliteClient, prefix: str) -> list[str]:
    """Pages of a list; redirects would give the same content twice."""
    data = _api(client, action="query", list="allpages", apprefix=prefix, aplimit=50, apfilterredir="nonredirects")
    return [page["title"] for page in data.get("query", {}).get("allpages", [])] or [prefix]


def fetch_list(source: str, cache: PageCache, client: PoliteClient | None = None) -> tuple[list[dict], Counter]:
    """Read every page of a list. Returns (movies, unknown programming codes)."""
    prefix = SOURCES[source]["prefix"]
    client = client or PoliteClient(min_delay=2.0)
    movies, series_names = {}, []
    try:
        pages = discover_pages(client, prefix)
        if source == "hallmark" and prefix not in pages:
            pages.insert(0, prefix)  # the overview page also holds the table of series
        for number, page in enumerate(pages, 1):
            html = cache.get(page)
            print(f"Reading page {number}/{len(pages)}: {page} ({'cache' if html is not None else 'Wikipedia'})")
            progress.step(number, len(pages))
            if html is None:
                html = (
                    _api(client, action="parse", page=page, prop="text", redirects=1).get("parse", {}).get("text", "")
                )
                cache.put(page, html)
            page_movies, names = extract_movies(html, page)
            series_names += names
            for movie in page_movies:  # a film can be on the overview page and on a period page
                movies.setdefault((normalize(movie["title"]), movie["year"]), movie)
    except RateLimited as error:
        raise WikipediaStopped(
            f"Wikipedia is limiting the requests ({error}). The pages already downloaded are kept: "
            "run the command again in a few minutes and it will continue."
        ) from error
    except Unreachable as error:
        raise WikipediaStopped(f"Wikipedia cannot be reached ({error}).") from error
    for movie in movies.values():
        movie["series"] = detect_series(movie["title"], series_names)
    unknown = Counter(
        m["programming_code"] for m in movies.values() if m["programming_code"] and not m["seasonal_programming"]
    )
    return sorted(movies.values(), key=lambda m: (m["year"], m["original_airdate"], m["title"])), unknown
