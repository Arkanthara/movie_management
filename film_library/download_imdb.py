#!/usr/bin/env python3
"""Download (or update) the IMDb datasets needed by this project from https://datasets.imdbws.com/.

Only three files are downloaded (see imdb_data.py): title.basics, title.akas and title.ratings, about
1 GB in total. They are kept as they are (.tsv.gz, do not unzip them). IMDb refreshes them every day,
but an update every few weeks is plenty.

By default only missing files are downloaded.
    --max-age N   also download again the files older than N days
    --force       download everything again

Examples:
    python download_imdb.py ./imdb
    python download_imdb.py ./imdb --max-age 30
"""

import argparse
import sys
from pathlib import Path

from imdb_data import DownloadError, download_datasets


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the IMDb datasets needed by this project (title.basics, title.akas, title.ratings).")
    parser.add_argument("folder", type=Path, help="Folder where the files are saved (created if needed)")
    parser.add_argument("--max-age", type=float, default=None, metavar="DAYS", help="Download again the files older than this number of days")
    parser.add_argument("--force", action="store_true", help="Download all files again")
    args = parser.parse_args()
    try:
        count = download_datasets(args.folder, args.max_age, args.force)
    except DownloadError as error:
        sys.exit(f"Error: download failed ({error}).\nCheck your Internet connection, or download the files by hand from https://datasets.imdbws.com/")
    print(f"Done: {count} file(s) downloaded into {args.folder}." if count else "Done: nothing to download, everything is up to date.")


if __name__ == "__main__":
    main()
