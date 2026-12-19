#!/usr/bin/env python3
"""Step 1: build (or update, or clean) the inventory CSV of a film library.

The inventory lists the VIDEO FILES found in the library (sub-folders included; recycle bins are
ignored), one row per film, with the audio and subtitle languages embedded in the file (read with ffprobe).
Folders and non-video files (.nfo, .srt, .jpg...) are not listed.

Requirement: ffprobe (shipped with FFmpeg) must be installed and reachable in the PATH.
    - Linux (Debian/Ubuntu): sudo apt install ffmpeg
    - macOS:                 brew install ffmpeg
    - Windows:               winget install ffmpeg

Next steps: find_imdb_ids.py, then rename_films.py.

Update: if the CSV already exists, --update brings it up to date without losing any of your work:
    - films you deleted (or that are no longer in the folder) are removed from the CSV;
    - new files are added (only they are analysed with ffprobe: it is fast);
    - a file you moved by hand (same name, same size) keeps its IMDb ID and all its columns;
    - everything else (IMDb ID, manual fixes, studio...) is kept as it is.
If the folder cannot be found or is empty (unplugged disk?), nothing is modified.

Clean: --clean removes from an existing CSV everything that is not a film (folders, non-video files,
recycle-bin content), without scanning the disk. Older inventories contained such rows.

Examples:
    python build_inventory.py /path/to/my_films -o films.csv
    python build_inventory.py /path/to/my_films -o films.csv --update
    python build_inventory.py --clean -o films.csv
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from common import KNOWN_LANGUAGES, is_film_row, is_trash_folder, is_video, read_csv, write_csv

COLUMNS = ["name", "folder", "full_path", "size_mb", "audio_languages", "other_audio_languages", "subtitles", "other_subtitles"]


def read_languages(file: Path, stream_type: str) -> list[str]:
    """Language codes of the tracks of a file, via ffprobe.

    stream_type is "a" for audio or "s" for subtitles. A track without a language tag is "und".
    """
    command = ["ffprobe", "-v", "error", "-select_streams", stream_type, "-show_entries", "stream_tags=language", "-of", "json", str(file)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        streams = json.loads(result.stdout).get("streams", [])
    except (subprocess.CalledProcessError, json.JSONDecodeError) as error:
        print(f"Warning: cannot read {file} ({error})", file=sys.stderr)
        return []
    return [stream.get("tags", {}).get("language", "und").lower() for stream in streams]


def classify_languages(codes: list[str]) -> tuple[str, str]:
    """Split codes into (known languages found, other languages), as text."""
    known = [name for name, (_, variants) in KNOWN_LANGUAGES.items() if variants & set(codes)]
    known_codes = set().union(*(variants for _, variants in KNOWN_LANGUAGES.values()))
    others = sorted({"undetermined" if code == "und" else code for code in codes if code not in known_codes})
    return ", ".join(known), ", ".join(others)


def build_row(path: Path) -> dict:
    """The CSV row of a video file."""
    row = dict.fromkeys(COLUMNS, "")
    row.update(name=path.name, folder=str(path.parent), full_path=str(path), size_mb=round(path.stat().st_size / 1_048_576, 1))
    row["audio_languages"], row["other_audio_languages"] = classify_languages(read_languages(path, "a"))
    row["subtitles"], row["other_subtitles"] = classify_languages(read_languages(path, "s"))
    return row


def list_films(folder: Path) -> tuple[list[Path], int]:
    """All video files under `folder`, recycle bins excluded (their content is never listed).

    Returns (sorted paths, number of recycle-bin folders skipped).
    """
    paths, skipped = [], 0
    for current, sub_folders, files in os.walk(folder):
        kept = [name for name in sub_folders if not is_trash_folder(name)]
        skipped += len(sub_folders) - len(kept)
        sub_folders[:] = kept  # os.walk does not enter the removed folders
        paths += [Path(current) / name for name in files if is_video(Path(name))]
    return sorted(paths), skipped


def _size(value) -> float | None:
    """Size in MB, rounded (accepts the text of a CSV, with a comma or a dot as decimal separator)."""
    try:
        return round(float(str(value).replace(",", ".")), 1)
    except ValueError:
        return None


def clean_rows(columns: list[str], rows: list[dict]) -> tuple[list[str], list[dict], int]:
    """Keep only the film rows. Returns (columns without "type", kept rows, number of rows removed)."""
    kept = [row for row in rows if is_film_row(row)]
    return [c for c in columns if c != "type"], kept, len(rows) - len(kept)


def merge_with_previous(paths: list[Path], previous_csv: Path):
    """Bring the inventory up to date from the previous CSV.

    Returns (columns, kept rows {path: row}, new files to analyse, report). New files have no row yet:
    the caller adds them after analysis. A file moved by hand (same name, same size, a single
    candidate) takes back its whole previous row, IMDb ID included.
    """
    old_columns, old_rows = read_csv(previous_csv)
    columns, old_rows, non_films = clean_rows(old_columns, old_rows)
    columns += [c for c in COLUMNS if c not in columns]
    previous = {row["full_path"]: row for row in old_rows}
    present = {str(p) for p in paths}
    vanished = {p: r for p, r in previous.items() if p not in present}

    by_signature = defaultdict(list)  # (name, size) -> vanished paths
    for path, row in vanished.items():
        by_signature[(row["name"], _size(row["size_mb"]))].append(path)

    kept, new_files, moved = {}, [], 0
    for path in paths:
        old = previous.get(str(path))
        if old is not None:
            kept[str(path)] = {**dict.fromkeys(columns, ""), **old, "folder": str(path.parent)}
            continue
        candidates = by_signature.get((path.name, _size(path.stat().st_size / 1_048_576)), [])
        if len(candidates) == 1:  # a single vanished file looks like this one: it was moved
            old = vanished.pop(candidates.pop())
            kept[str(path)] = {**dict.fromkeys(columns, ""), **old, "full_path": str(path), "folder": str(path.parent)}
            moved += 1
        else:
            new_files.append(path)
    report = {"removed": list(vanished.values()), "moved": moved, "unchanged": len(kept) - moved, "non_films": non_films}
    return columns, kept, new_files, report


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build, update or clean the CSV inventory of a film library.")
    parser.add_argument("folder", type=Path, nargs="?", help="Root folder of the film library (not needed with --clean)")
    parser.add_argument("-o", "--output", type=Path, default=Path("films.csv"), help="Output CSV file (default: films.csv)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--update", action="store_true", help="Update the existing CSV: remove vanished files, add new ones, keep everything else")
    group.add_argument("--overwrite", action="store_true", help="Replace the output CSV if it exists (IMDb columns already filled will be lost)")
    group.add_argument("--clean", action="store_true", help="Remove everything that is not a film from the existing CSV (no disk scan)")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()

    if args.clean:
        if not args.output.is_file():
            sys.exit(f"Error: file not found: {args.output}")
        columns, rows = read_csv(args.output)
        columns, kept, removed = clean_rows(columns, rows)
        write_csv(args.output, columns, kept)
        print(f"Clean: {removed} non-film row(s) removed, {len(kept)} film(s) kept in {args.output}.")
        return

    if args.folder is None or not args.folder.is_dir():
        sys.exit(f"Error: '{args.folder}' is not a valid folder.")
    exists = args.output.exists()
    if exists and not (args.overwrite or args.update):
        sys.exit(
            f"Error: {args.output} already exists (it may hold work in progress).\n"
            "Add --update to bring it up to date while keeping your work, or --overwrite to rebuild it from scratch."
        )

    paths, skipped = list_films(args.folder)
    if args.update and exists and not paths:
        sys.exit(f"Error: no film found in '{args.folder}' (unplugged disk?). Nothing was modified.")
    print(f"{len(paths)} film file(s) found, analysing...")
    if skipped:
        print(f"Recycle bins ignored: {skipped} folder(s) ($RECYCLE.BIN, .Trash...) not scanned.")

    updating = args.update and exists
    kept, to_analyse, report, columns = {}, paths, None, COLUMNS
    if updating:
        columns, kept, to_analyse, report = merge_with_previous(paths, args.output)
        print(f"{len(kept)} already known, {len(to_analyse)} new to analyse.")
    if to_analyse and shutil.which("ffprobe") is None:
        sys.exit("Error: ffprobe not found. Install FFmpeg (see the header of this script).")

    new_rows = {}
    step = max(1, len(to_analyse) // 200)  # one progress line every ~0.5%
    for number, path in enumerate(to_analyse, 1):
        new_rows[str(path)] = {**dict.fromkeys(columns, ""), **build_row(path)}
        if number % step == 0 or number == len(to_analyse):
            print(f"PROGRESS {number}/{len(to_analyse)}", flush=True)  # read by the graphical interface

    rows = [kept.get(str(p)) or new_rows[str(p)] for p in paths]  # same order as the folder walk
    write_csv(args.output, columns, rows)

    if report:
        print(f"\nInventory updated: {args.output}")
        print(f"  - {len(new_rows)} film(s) added, {report['moved']} moved file(s) recognised, {report['unchanged']} unchanged")
        print(f"  - {len(report['removed'])} film(s) removed from the inventory (deleted or not found)")
        for row in report["removed"][:30]:
            print(f"      - {row['name']}")
        if len(report["removed"]) > 30:
            print(f"      ... and {len(report['removed']) - 30} more")
        if report["non_films"]:
            print(f"  - {report['non_films']} non-film row(s) cleaned out")
    else:
        print(f"Done: {len(rows)} film(s) in {args.output}")


if __name__ == "__main__":
    main()
