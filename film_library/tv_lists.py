#!/usr/bin/env python3
"""Lists of TV movies, downloaded from Wikipedia: Hallmark Channel original movies, Disney Channel original movies.

Why: the IMDb datasets and Wikidata often do not say that a film is a Hallmark film or a Disney Channel
Original Movie (for instance the production companies of "High School Musical" are Salty Pictures and
First Street Films; Disney Channel is only the network). Wikipedia lists them all.

Wikipedia has no single table: "List of Hallmark Channel Original Movies" is an overview and the films are
listed in sub-pages by period; every Hallmark film carries a short code in brackets after its title, e.g.
"Romance in the Air (SN)": the code tells the seasonal programming block (SN = Summer Nights, CtC =
Countdown to Christmas...). The pages are found through the Wikipedia API (redirects excluded).

Being kind to Wikipedia: one request every 2 seconds, "Retry-After" obeyed, every page kept in a cache
folder (so running the command again never downloads a page twice within a week), and if Wikipedia
still says "too many requests" the command stops cleanly and keeps what it has: run it again a few
minutes later, it continues where it stopped.

Output CSV columns:
    year, title, series, seasonal_programming, programming_code, channel, original_airdate, imdb_id, source_page
The file can be edited by hand, and a CSV made by another tool works too as long as it has a "title" column.
Films of your inventory are matched to a list by IMDb ID if the list has one, otherwise by title (English
or French, from IMDb or from the file name) and year (+/- 1).

Commands:
    python tv_lists.py fetch hallmark -o hallmark_movies.csv       download the Hallmark list
    python tv_lists.py fetch disney -o disney_channel_movies.csv   download the Disney Channel list
    python tv_lists.py info hallmark_movies.csv                    summary of a list

Unknown Hallmark codes are reported: add them to PROGRAMMING_CODES below to name their programming block.
"""

import argparse
import json
import re
import sys
import time
import urllib.parse
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path

from common import extract_imdb_id, normalize, read_csv, write_csv
from filename_parser import parse_filename
from http_polite import PoliteClient, RateLimited, Unreachable

API_URL = "https://en.wikipedia.org/w/api.php"
CACHE_DAYS = 7
YEAR_TOLERANCE = 1
LIST_COLUMNS = ["year", "title", "series", "seasonal_programming", "programming_code", "channel", "original_airdate", "imdb_id", "source_page"]

# The lists: key -> Wikipedia page prefix, name of the production it stands for, default file name.
SOURCES = {
    "hallmark": {"prefix": "List of Hallmark Channel Original Movies", "production": "Hallmark", "file": "hallmark_movies.csv"},
    "disney": {"prefix": "List of Disney Channel original films", "production": "Disney Channel", "file": "disney_channel_movies.csv"},
}

# Code written after a title on Wikipedia -> name of the programming block (current names).
# Add the codes you find in the "unknown codes" report.
PROGRAMMING_CODES = {
    "ctc": "Countdown to Christmas", "moc": "Miracles of Christmas", "cij": "Christmas in July",
    "sn": "Summer Nights", "fil": "Fall Into Love", "fh": "Fall Into Love", "sil": "Spring Into Love", "sf": "Spring Into Love",
    "jw": "June Weddings", "lea": "Loveuary", "w": "Winterfest", "wf": "Winterfest", "we": "Winter Escape",
    "nynm": "New Year, New Movies", "mw": "Mystery Wheel", "sm": "Signature Mystery", "mm": "Mystery Movie",
    "wft": "Walden Family Theater", "hhof": "Hallmark Hall of Fame",
}

RE_CODE = re.compile(r"\s*\(([A-Za-z]{1,5})\)\s*$")
RE_FOOTNOTE = re.compile(r"\[(?:\d+|[a-z]|edit|citation needed)\]")
RE_YEAR = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")
TITLE_HEADERS = {"movie", "title", "film", "movie title", "film title"}


# --------------------------------------------------------------------------
# HTML tables
# --------------------------------------------------------------------------

class _PageParser(HTMLParser):
    """Collects, in order, the headings and the tables (rows of cells, rowspan / colspan expanded) of an HTML page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[tuple] = []     # ("heading", level, text) or ("table", rows)
        self._heading = None             # [level, text parts]
        self._table = None               # list of rows
        self._row = None                 # list of (text, rowspan, colspan)
        self._cell = None                # [text parts, rowspan, colspan]
        self._carry: dict[int, tuple[int, str]] = {}  # column -> (rows left, text) for rowspans

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("h2", "h3", "h4"):
            self._heading = [int(tag[1]), []]
        elif tag == "table":
            self._table, self._carry = [], {}
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            def number(name):
                return int(re.sub(r"\D", "", attrs.get(name) or "") or 1)
            self._cell = [[], number("rowspan"), number("colspan")]
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4") and self._heading:
            text = " ".join("".join(self._heading[1]).split())
            self.items.append(("heading", self._heading[0], RE_FOOTNOTE.sub("", text).strip()))
            self._heading = None
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            text = " ".join("".join(self._cell[0]).split())
            self._row.append((RE_FOOTNOTE.sub("", text).strip(), self._cell[1], self._cell[2]))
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
        """Place the cells of a row in their columns, reusing the texts of cells that span several rows."""
        out, column = [], 0
        cells = iter(row)
        while True:
            if column in self._carry:
                left, text = self._carry[column]
                out.append(text)
                self._carry[column] = (left - 1, text)
                if left - 1 <= 0:
                    del self._carry[column]
                column += 1
                continue
            cell = next(cells, None)
            if cell is None:
                break
            text, rowspan, colspan = cell
            for _ in range(colspan):
                out.append(text)
                if rowspan > 1:
                    self._carry[column] = (rowspan - 1, text)
                column += 1
        return out


def parse_page(html: str) -> list[tuple]:
    parser = _PageParser()
    parser.feed(html)
    return parser.items


def _find_column(header: list[str], *words: str) -> int | None:
    for index, cell in enumerate(header):
        if any(word in cell.lower() for word in words):
            return index
    return None


def extract_movies(html: str, page_title: str) -> tuple[list[dict], list[str]]:
    """Movies and series names found in one page. Returns (movie rows, series names)."""
    movies, series_names = [], []
    year_heading, channel = "", ""
    for item in parse_page(html):
        if item[0] == "heading":
            _, level, text = item
            if re.fullmatch(r"(19|20)\d{2}", text):
                year_heading = text
            elif level >= 3 or "hallmark" in text.lower():
                channel = text
            continue
        rows = item[1]
        header_index = next((i for i, r in enumerate(rows) if {c.lower() for c in r} & (TITLE_HEADERS | {"series name"})), None)
        if header_index is None:
            continue
        header = rows[header_index]
        series_col = _find_column(header, "series name")
        if series_col is not None:  # table of film series (main page)
            series_names += [r[series_col].rstrip("*†‡ ").strip() for r in rows[header_index + 1:] if len(r) > series_col and r[series_col].strip()]
            continue
        title_col = next((i for i, c in enumerate(header) if c.lower() in TITLE_HEADERS), None)
        date_col = _find_column(header, "airdate", "premiere", "release", "date")
        if title_col is None:
            continue
        for row in rows[header_index + 1:]:
            if len(row) <= title_col or not row[title_col].strip() or row[title_col].lower() in TITLE_HEADERS:
                continue
            title, code = row[title_col].strip().strip('"“”').strip(), ""
            match = RE_CODE.search(title)
            if match and any(ch.isupper() for ch in match.group(1)):
                title, code = title[: match.start()].strip(), match.group(1)
            airdate = row[date_col].strip() if date_col is not None and len(row) > date_col else ""
            year = (RE_YEAR.search(airdate) or RE_YEAR.search(year_heading) or RE_YEAR.search(""))
            movies.append({
                "year": year.group() if year else "", "title": title, "series": "", "seasonal_programming": PROGRAMMING_CODES.get(code.lower(), ""),
                "programming_code": code, "channel": channel, "original_airdate": airdate, "imdb_id": "", "source_page": page_title,
            })
    return movies, series_names


def detect_series(title: str, series_names: list[str]) -> str:
    """Series whose name starts the title ("Garage Sale Mystery: The Wedding Dress" -> "Garage Sale Mystery")."""
    normalized = normalize(re.sub(r"^(the|a)\s+", "", title, flags=re.IGNORECASE))
    for name in sorted(set(series_names), key=len, reverse=True):
        key = normalize(re.sub(r"^(the|a)\s+", "", name, flags=re.IGNORECASE))
        if len(key.split()) >= 2 and normalized.startswith(key) and len(normalized) > len(key):
            return name
    return ""


# --------------------------------------------------------------------------
# Wikipedia
# --------------------------------------------------------------------------

class WikipediaStopped(Exception):
    """Wikipedia limits the requests (or cannot be reached). What was downloaded is kept in the cache."""


class PageCache:
    """HTML of the downloaded pages, kept on disk so that a page is never downloaded twice within CACHE_DAYS."""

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
    """One Wikipedia API call. maxlag: Wikipedia asks bots to wait when its servers are busy."""
    url = f"{API_URL}?{urllib.parse.urlencode({**params, 'format': 'json', 'formatversion': 2, 'maxlag': 5})}"
    for _ in range(3):
        response = client.request(url)
        data = json.loads(response.body.decode("utf-8")) if response.body else {}
        if data.get("error", {}).get("code") == "maxlag":  # servers busy: wait and try again
            time.sleep(10)
            continue
        return data
    raise RateLimited("Wikipedia servers are busy")


def discover_pages(client: PoliteClient, prefix: str) -> list[str]:
    """Titles of the real pages of a list (redirects such as "(2000-2013)" are excluded: they give the same content)."""
    data = _api(client, action="query", list="allpages", apprefix=prefix, aplimit=50, apfilterredir="nonredirects")
    pages = [p["title"] for p in data.get("query", {}).get("allpages", [])]
    return pages or [prefix]


def fetch_list(source: str, cache: PageCache, client: PoliteClient | None = None, log=print) -> tuple[list[dict], Counter]:
    """Download (or read from the cache) every page of a list. Returns (movies, unknown programming codes)."""
    spec = SOURCES[source]
    client = client or PoliteClient(min_delay=2.0)
    try:
        pages = discover_pages(client, spec["prefix"])
        if source == "hallmark" and spec["prefix"] not in pages:
            pages.insert(0, spec["prefix"])  # the overview page also holds the table of series
        movies, series_names, seen = [], [], set()
        for number, page in enumerate(pages, 1):
            html = cache.get(page)
            origin = "cache" if html is not None else "Wikipedia"
            log(f"Reading page {number}/{len(pages)}: {page} ({origin})")
            print(f"PROGRESS {number}/{len(pages)}", flush=True)
            if html is None:
                html = _api(client, action="parse", page=page, prop="text", redirects=1).get("parse", {}).get("text", "")
                cache.put(page, html)
            page_movies, names = extract_movies(html, page)
            series_names += names
            for movie in page_movies:  # the same film can appear on the overview page and on a period page
                key = (normalize(movie["title"]), movie["year"])
                if key not in seen:
                    seen.add(key)
                    movies.append(movie)
    except RateLimited as error:
        raise WikipediaStopped(f"Wikipedia is limiting the requests ({error}). The pages already downloaded are kept: run the command again in a few minutes and it will continue.") from error
    except Unreachable as error:
        raise WikipediaStopped(f"Wikipedia cannot be reached ({error}).") from error
    for movie in movies:
        movie["series"] = detect_series(movie["title"], series_names)
    unknown = Counter(m["programming_code"] for m in movies if m["programming_code"] and not m["seasonal_programming"])
    movies.sort(key=lambda m: (m["year"], m["original_airdate"], m["title"]))
    return movies, unknown


# --------------------------------------------------------------------------
# The lists, and matching with the inventory
# --------------------------------------------------------------------------

class TvList:
    """A list loaded in memory, with the lookups used to classify films."""

    def __init__(self, entries: list[dict], production: str = ""):
        self.entries, self.production = entries, production
        self.by_imdb = {extract_imdb_id(e.get("imdb_id", "")): e for e in entries if extract_imdb_id(e.get("imdb_id", ""))}
        self.by_title = defaultdict(list)
        for entry in entries:
            self.by_title[normalize(entry["title"])].append(entry)

    @classmethod
    def load(cls, path: Path, production: str = "") -> "TvList":
        columns, rows = read_csv(path)
        if "title" not in columns:
            raise ValueError(f'{path.name}: a "title" column is required.')
        return cls([{c: row.get(c, "") for c in LIST_COLUMNS + ["notes"] if c in row} | {"title": row["title"].strip()} for row in rows if row["title"].strip()], production)

    def __len__(self) -> int:
        return len(self.entries)

    def lookup(self, film: dict) -> dict | None:
        """The list entry of an inventory film (by IMDb ID, else by title and year), or None."""
        entry = self.by_imdb.get(extract_imdb_id(film.get("imdb_id", "")))
        if entry:
            return entry
        titles = {normalize(t) for t in (film.get("title_en", ""), film.get("title_fr", ""), *parse_filename(film.get("name", "")).titles) if t}
        candidates = {id(e): e for t in titles for e in self.by_title.get(t, [])}.values()
        year = int(film["year"]) if str(film.get("year", "")).isdigit() else None
        if year:
            exact = [e for e in candidates if str(e.get("year", "")) == str(year)]
            near = [e for e in candidates if str(e.get("year", "")).isdigit() and abs(int(e["year"]) - year) <= YEAR_TOLERANCE]
            candidates = exact or near or [e for e in candidates if not str(e.get("year", "")).isdigit()]
        candidates = list(candidates)
        return candidates[0] if len(candidates) == 1 or (candidates and len({e.get("seasonal_programming") for e in candidates}) == 1) else None

    def series_catalog(self) -> dict[str, dict]:
        """{series name: {"films": count, "programmations": Counter}} (to spot small series)."""
        series: dict[str, dict] = {}
        for entry in self.entries:
            if name := entry.get("series", "").strip():
                info = series.setdefault(name, {"films": 0, "programmations": Counter()})
                info["films"] += 1
                if programming := entry.get("seasonal_programming", "").strip():
                    info["programmations"][programming] += 1
        return series


def list_path(config: dict, source: str, inventory: Path) -> Path:
    """File of a list: the path set in the configuration, else the default file name next to the inventory."""
    configured = config["tv_movies"].get(f"{source}_list", "")
    return Path(configured) if configured else inventory.with_name(SOURCES[source]["file"])


def load_lists(config: dict, inventory: Path) -> dict[str, "TvList"]:
    """{production name: list} for every list file that exists (Hallmark first)."""
    lists = {}
    for source, spec in SOURCES.items():
        path = list_path(config, source, inventory)
        if path.is_file():
            lists[spec["production"]] = TvList.load(path, spec["production"])
    return lists


def save_list(path: Path, movies: list[dict]) -> None:
    write_csv(path, LIST_COLUMNS, movies)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download TV movie lists from Wikipedia, or summarise a list.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("fetch", help="Download a list from Wikipedia")
    fetch.add_argument("source", choices=list(SOURCES))
    fetch.add_argument("-o", "--output", type=Path, default=None, help="Output CSV (default: the usual file name in the current folder)")
    fetch.add_argument("--refresh", action="store_true", help=f"Ignore the page cache (pages are kept {CACHE_DAYS} days)")
    info = commands.add_parser("info", help="Summary of a list")
    info.add_argument("file", type=Path)
    args = parser.parse_args()

    if args.command == "fetch":
        output = args.output or Path(SOURCES[args.source]["file"])
        try:
            movies, unknown = fetch_list(args.source, PageCache(output.with_name(output.stem + "_pages"), args.refresh))
        except WikipediaStopped as error:
            sys.exit(f"Error: {error}")
        if not movies:
            sys.exit("Error: no movie found: the structure of the Wikipedia pages may have changed.")
        save_list(output, movies)
        print(f"\n{len(movies)} movies written to {output}" + (f" ({sum(1 for m in movies if m['seasonal_programming'])} with a seasonal programming, {sum(1 for m in movies if m['series'])} in a series)." if args.source == "hallmark" else "."))
        if unknown:
            print("Unknown programming codes (add them to PROGRAMMING_CODES in tv_lists.py): " + ", ".join(f"{c} ({n})" for c, n in unknown.most_common()))
    else:
        tv_list = TvList.load(args.file)
        print(f"{len(tv_list)} movies; {len(tv_list.series_catalog())} series; programmings: {dict(Counter(e.get('seasonal_programming', '') or '-' for e in tv_list.entries).most_common(12))}")


if __name__ == "__main__":
    main()
