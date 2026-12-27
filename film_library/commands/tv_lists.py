# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Download the Hallmark or Disney Channel movie list from Wikipedia, or summarise a list."""

from collections import Counter
from pathlib import Path

from film_library.commands.common import fail, parser
from film_library.core.tvlists import SOURCES, TvList, save_list
from film_library.web.wikipedia import CACHE_DAYS, PageCache, WikipediaStopped, fetch_list


def fetch(source: str, output: Path, refresh: bool) -> None:
    try:
        movies, unknown = fetch_list(source, PageCache(output.with_name(output.stem + "_pages"), refresh))
    except WikipediaStopped as error:
        fail(str(error))
    if not movies:
        fail("no movie found: the structure of the Wikipedia pages may have changed.")
    save_list(output, movies)
    details = "."
    if source == "hallmark":
        seasonal = sum(1 for movie in movies if movie["seasonal_programming"])
        series = sum(1 for movie in movies if movie["series"])
        details = f" ({seasonal} with a seasonal programming, {series} in a series)."
    print(f"\n{len(movies)} movies written to {output}{details}")
    if unknown:
        codes = ", ".join(f"{code} ({count})" for code, count in unknown.most_common())
        print(f"Unknown programming codes (add them to PROGRAMMING_CODES in web/wikipedia.py): {codes}")


def summarise(path: Path) -> None:
    tv_list = TvList.load(path)
    programmings = Counter(entry.get("seasonal_programming", "") or "-" for entry in tv_list.entries)
    print(
        f"{len(tv_list)} movies; {len(tv_list.series_catalog())} series; "
        f"programmings: {dict(programmings.most_common(12))}"
    )


def main(argv: list[str]) -> None:
    arguments = parser("tv-lists", "Download TV movie lists from Wikipedia, or summarise a list.")
    commands = arguments.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("fetch", help="Download a list from Wikipedia")
    sub.add_argument("source", choices=list(SOURCES))
    sub.add_argument("-o", "--output", type=Path, help="Output CSV (default: the usual name, in this folder)")
    sub.add_argument("--refresh", action="store_true", help=f"Ignore the page cache (kept {CACHE_DAYS} days)")
    commands.add_parser("info", help="Summary of a list").add_argument("file", type=Path)
    args = arguments.parse_args(argv)
    if args.command == "fetch":
        fetch(args.source, args.output or Path(SOURCES[args.source]["file"]), args.refresh)
    else:
        summarise(args.file)
