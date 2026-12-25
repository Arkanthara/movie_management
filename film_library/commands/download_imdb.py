# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Download (or update) the IMDb datasets from https://datasets.imdbws.com/ (about 1 GB).

Only the missing files are downloaded, unless --max-age or --force is given.
"""

from pathlib import Path

from film_library.commands.common import fail, parser
from film_library.core.imdb import DATASETS_URL, DownloadError, download_datasets


def main(argv: list[str]) -> None:
    arguments = parser("download-imdb", "Download the IMDb datasets (title.basics, title.akas, title.ratings).")
    arguments.add_argument("folder", type=Path, help="Folder where the files are saved (created if needed)")
    arguments.add_argument("--max-age", type=float, metavar="DAYS", help="Download again the files older than this")
    arguments.add_argument("--force", action="store_true", help="Download all files again")
    args = arguments.parse_args(argv)
    try:
        count = download_datasets(args.folder, args.max_age, args.force)
    except DownloadError as error:
        fail(
            f"download failed ({error}).\nCheck your Internet connection, "
            f"or download the files by hand from {DATASETS_URL}"
        )
    if count:
        print(f"Done: {count} file(s) downloaded into {args.folder}.")
    else:
        print("Done: nothing to download, everything is up to date.")
