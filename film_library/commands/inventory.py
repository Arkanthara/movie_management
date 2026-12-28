# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Step 1: build, update or clean the inventory CSV of a film library.

One row per video file (sub-folders included, recycle bins ignored), with the audio and subtitle
languages embedded in the file, read with ffprobe (part of FFmpeg).
"""

import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from film_library.commands.common import fail, parser, require_file
from film_library.core import progress
from film_library.core.files import is_trash_folder, is_video
from film_library.core.inventory import is_film_row, read_csv, write_csv
from film_library.core.naming import KNOWN_LANGUAGES

COLUMNS = [
    "name", "folder", "full_path", "size_mb", "audio_languages", "other_audio_languages", "subtitles",
    "other_subtitles",
]  # fmt: skip


def read_languages(file: Path) -> tuple[list[str], list[str]]:
    """Language codes of the audio and subtitle tracks; "und" for a track without a tag."""
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type:stream_tags=language",
        "-of",
        "json",
        str(file),
    ]
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, **options)
        streams = json.loads(result.stdout).get("streams", [])
    except (subprocess.CalledProcessError, json.JSONDecodeError) as error:
        print(f"Warning: cannot read {file} ({error})", file=sys.stderr)
        return [], []

    languages = {"audio": [], "subtitle": []}
    for stream in streams:
        if stream_type := stream.get("codec_type"):
            if stream_type in languages:
                languages[stream_type].append((stream.get("tags") or {}).get("language", "und").lower())
    return languages["audio"], languages["subtitle"]


def classify_languages(codes: list[str]) -> tuple[str, str]:
    """(tracked languages found, other languages), as text."""
    known = [name for name, (_, variants) in KNOWN_LANGUAGES.items() if variants & set(codes)]
    known_codes = set().union(*(variants for _, variants in KNOWN_LANGUAGES.values()))
    others = sorted({"undetermined" if code == "und" else code for code in codes if code not in known_codes})
    return ", ".join(known), ", ".join(others)


def size_mb(size_in_bytes: int) -> float:
    return round(size_in_bytes / 1_048_576, 1)


def build_row(path: Path) -> dict:
    audio_codes, subtitle_codes = read_languages(path)
    audio, other_audio = classify_languages(audio_codes)
    subtitles, other_subtitles = classify_languages(subtitle_codes)
    values = [
        path.name,
        str(path.parent),
        str(path),
        size_mb(path.stat().st_size),
        audio,
        other_audio,
        subtitles,
        other_subtitles,
    ]
    return dict(zip(COLUMNS, values))


def list_films(folder: Path) -> tuple[list[Path], int]:
    """(sorted video files under `folder`, number of recycle-bin folders not entered)."""
    paths, skipped = [], 0
    for current, sub_folders, files in os.walk(folder):
        kept = [name for name in sub_folders if not is_trash_folder(name)]
        skipped += len(sub_folders) - len(kept)
        sub_folders[:] = kept  # os.walk does not enter the removed folders
        paths += [Path(current) / name for name in files if is_video(Path(name))]
    return sorted(paths), skipped


def _csv_size(value) -> float | None:
    """Size read from a CSV (comma or dot as decimal separator)."""
    try:
        return round(float(str(value).replace(",", ".")), 1)
    except ValueError:
        return None


def clean_rows(columns: list[str], rows: list[dict]) -> tuple[list[str], list[dict], int]:
    """Keep only the films. Returns (columns without "type", kept rows, number of rows removed)."""
    kept = [row for row in rows if is_film_row(row)]
    return [column for column in columns if column != "type"], kept, len(rows) - len(kept)


def merge_with_previous(paths: list[Path], previous_csv: Path):
    """Update the previous inventory without losing anything.

    Returns (columns, kept rows {path: row}, new files to analyse, report). A file moved by hand (same
    name and size, a single candidate) takes back its whole previous row, IMDb ID included.
    """
    columns, old_rows, non_films = clean_rows(*read_csv(previous_csv))
    columns += [column for column in COLUMNS if column not in columns]
    previous = {row["full_path"]: row for row in old_rows}
    present = {str(path) for path in paths}
    vanished = {path: row for path, row in previous.items() if path not in present}
    by_signature = defaultdict(list)  # (name, size) -> vanished paths
    for path, row in vanished.items():
        by_signature[(row["name"], _csv_size(row["size_mb"]))].append(path)

    kept, new_files, moved = {}, [], 0
    for path in paths:
        old = previous.get(str(path))
        if old is None:
            candidates = by_signature.get((path.name, size_mb(path.stat().st_size)), [])
            if len(candidates) == 1:  # a single vanished file looks like this one: it was moved
                old = vanished.pop(candidates.pop())
                moved += 1
        if old is None:
            new_files.append(path)
        else:
            kept[str(path)] = {**dict.fromkeys(columns, ""), **old, "full_path": str(path), "folder": str(path.parent)}
    report = {
        "removed": list(vanished.values()),
        "moved": moved,
        "unchanged": len(kept) - moved,
        "non_films": non_films,
    }
    return columns, kept, new_files, report


def print_report(report: dict, added: int) -> None:
    removed = report["removed"]
    print(f"  - {added} film(s) added, {report['moved']} moved file(s) recognised, {report['unchanged']} unchanged")
    print(f"  - {len(removed)} film(s) removed from the inventory (deleted or not found)")
    for row in removed[:30]:
        print(f"      - {row['name']}")
    if len(removed) > 30:
        print(f"      ... and {len(removed) - 30} more")
    if report["non_films"]:
        print(f"  - {report['non_films']} non-film row(s) cleaned out")


def main(argv: list[str]) -> None:
    arguments = parser("inventory", "Build, update or clean the CSV inventory of a film library.")
    arguments.add_argument("folder", type=Path, nargs="?", help="Folder of the films (not needed with --clean)")
    arguments.add_argument(
        "-o", "--output", type=Path, default=Path("films.csv"), help="Inventory (default: films.csv)"
    )
    group = arguments.add_mutually_exclusive_group()
    group.add_argument(
        "--update",
        action="store_true",
        help="Update the CSV: remove vanished files, add new ones, keep everything else",
    )
    group.add_argument("--overwrite", action="store_true", help="Replace the CSV (the columns filled will be lost)")
    group.add_argument("--clean", action="store_true", help="Remove all but the films from the CSV (no disk scan)")
    args = arguments.parse_args(argv)

    if args.clean:
        require_file(args.output)
        columns, kept, removed = clean_rows(*read_csv(args.output))
        write_csv(args.output, columns, kept)
        print(f"Clean: {removed} non-film row(s) removed, {len(kept)} film(s) kept in {args.output}.")
        return

    if args.folder is None or not args.folder.is_dir():
        fail(f"'{args.folder}' is not a valid folder.")
    exists = args.output.exists()
    if exists and not (args.overwrite or args.update):
        fail(
            f"{args.output} already exists (it may hold work in progress).\n"
            "Add --update to bring it up to date while keeping your work, or --overwrite to rebuild it from scratch."
        )
    updating = args.update and exists
    paths, skipped = list_films(args.folder)
    if updating and not paths:
        fail(f"no film found in '{args.folder}' (unplugged disk?). Nothing was modified.")
    print(f"{len(paths)} film file(s) found, analysing...")
    if skipped:
        print(f"Recycle bins ignored: {skipped} folder(s) ($RECYCLE.BIN, .Trash...) not scanned.")

    columns, kept, to_analyse, report = COLUMNS, {}, paths, None
    if updating:
        columns, kept, to_analyse, report = merge_with_previous(paths, args.output)
        print(f"{len(kept)} already known, {len(to_analyse)} new to analyse.")
    if to_analyse and shutil.which("ffprobe") is None:
        fail("ffprobe not found. Install FFmpeg (see the README).")

    new_rows = {}
    every = max(1, len(to_analyse) // 200)  # one progress line every ~0.5%
    for number, path in enumerate(to_analyse, 1):
        new_rows[str(path)] = {**dict.fromkeys(columns, ""), **build_row(path)}
        if number % every == 0 or number == len(to_analyse):
            progress.step(number, len(to_analyse))
    rows = [kept.get(str(path)) or new_rows[str(path)] for path in paths]  # same order as the folder walk
    write_csv(args.output, columns, rows)

    if report:
        print(f"\nInventory updated: {args.output}")
        print_report(report, len(new_rows))
    else:
        print(f"Done: {len(rows)} film(s) in {args.output}")
