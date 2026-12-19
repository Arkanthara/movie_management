#!/usr/bin/env python3
"""Step 4 (optional): gather duplicate films in a folder to choose which to keep, then put them back.

Two files are duplicates when they have the same IMDb ID (and, for TV shows, the same episode number).
Languages and subtitles do not matter: a film in [fr] and the same film in [fr+en] are duplicates.
Only films whose imdb_status is "automatic" or "verified" are concerned: an ID still "to check" is not
reliable enough to declare a duplicate.

It is done in three moves:

  1. gather:  every duplicate film is placed in a sub-folder named after it, inside <root>/_Duplicates/,
     with all its versions side by side:
         _Duplicates/Le Parrain - The Godfather (1972) [tt0068646]/
             Le Parrain - The Godfather (1972) [fr] [SUB fr].mkv
             Le Parrain - The Godfather (1972) [fr+en].mkv
     A report duplicates_to_sort.csv gives, for each version, the size, languages, subtitles and original
     location. The original location is also kept in the inventory (column origin_path).

  2. You: open _Duplicates and DELETE the versions you do not want any more.
     Do not rename or move anything: what remains is kept.

  3. restore: the kept versions go back to their original folder, with the standard name (the number (2)
     of a duplicate disappears if it became useless). Deleted files are removed from the inventory,
     and the empty sorting folders are removed.

While a film is being sorted, rename_films.py and classify.py leave it alone.

For safety each command only PREVIEWS by default: nothing is moved until --apply is given.

Examples:
    python manage_duplicates.py gather films.csv --root "/path/to/my_films"
    python manage_duplicates.py gather films.csv --root "/path/to/my_films" --apply
    (... you delete the extra versions in _Duplicates ...)
    python manage_duplicates.py restore films.csv
    python manage_duplicates.py restore films.csv --apply
"""

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

from common import add_columns, base_name, build_name, clean_name, find_duplicates, free_path, read_csv, remove_empty_dirs, status_usable, write_csv

DUPLICATES_FOLDER = "_Duplicates"  # created inside --root (name can be changed here)
ORIGIN_COLUMN = "origin_path"      # original path of a film being sorted

REQUIRED_COLUMNS = ["name", "full_path", "folder", "audio_languages", "subtitles", "imdb_id", "imdb_status", "title_fr", "title_en", "year"]
REPORT_COLUMNS = ["film", "imdb_id", "file", "size_mb", "audio_languages", "subtitles", "origin_folder", "origin_path", "current_path"]


def load_inventory(path: Path) -> tuple[list[str], list[dict]]:
    """Read the inventory and check that find_imdb_ids.py has completed it."""
    if not path.is_file():
        sys.exit(f"Error: file not found: {path}")
    columns, rows = read_csv(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        sys.exit(f"Error: missing columns: {', '.join(missing)}.\nRun build_inventory.py and find_imdb_ids.py first.")
    add_columns(columns, rows, [ORIGIN_COLUMN])
    return columns, rows


def group_folder_name(film: dict, imdb_id: str) -> str:
    """Sub-folder name of a duplicate film: "French title - English title (year) [ttXXXXXXX]"."""
    base = clean_name(base_name(film))
    return f"{base} [{imdb_id}]" if base else imdb_id


def remove_if_empty(folder: Path) -> None:
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def gather(args: argparse.Namespace) -> None:
    if not args.root.is_dir():
        sys.exit(f"Error: '{args.root}' is not a valid folder.")
    columns, rows = load_inventory(args.inventory)
    groups = find_duplicates(rows)
    if not groups:
        print("No duplicate found.")
        return

    plan = []  # list of (group name, inventory row, old path, new path)
    skipped, reserved = [], set()
    for (imdb_id, _), films in sorted(groups.items()):
        present = []
        for film in films:
            path = Path(film["full_path"])
            if path.is_file():
                present.append((film, path))
            else:
                skipped.append(f"{path.name}: file not found")
        if len(present) < 2:
            continue
        present.sort(key=lambda p: p[1].stat().st_size, reverse=True)  # biggest first
        group_folder = args.root / DUPLICATES_FOLDER / group_folder_name(present[0][0], imdb_id)
        for film, path in present:
            new = free_path(group_folder, path.name, reserved=reserved)
            reserved.add(new)
            plan.append((group_folder.name, film, path, new))

    current = None
    for group, film, old, _ in plan:
        if group != current:
            print(f"\n{group}")
            current = group
        print(f"  {old.name}")
        print(f"      {old.stat().st_size / 1_048_576:,.0f} MB | audio: {film['audio_languages'] or '?'} | SUB: {film['subtitles'] or '-'} | from: {old.parent}")

    if skipped:
        print(f"\n{len(skipped)} file(s) skipped:", file=sys.stderr)
        for message in skipped:
            print(f"  - {message}", file=sys.stderr)

    print(f"\n{len({group for group, *_ in plan})} duplicate film(s), {len(plan)} file(s) to gather in {args.root / DUPLICATES_FOLDER}.")
    if args.remove_empty_folders:
        would_remove = remove_empty_dirs(
            {old.parent for _, _, old, _ in plan}, protected=[args.root / DUPLICATES_FOLDER], limit=args.root,
            apply=False, removed_files=[old for _, _, old, _ in plan],
        )
        print(f"{len(would_remove)} folder(s) would become empty and be removed.")
    if not args.apply:
        print("Preview only: run again with --apply to gather.")
        return

    report = []
    for group, film, old, new in plan:
        size_mb = round(old.stat().st_size / 1_048_576, 1)
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(new))
        except OSError as error:
            print(f"Failed: {old.name} ({error})", file=sys.stderr)
            continue
        report.append({
            "film": group, "imdb_id": film["imdb_id"], "file": new.name, "size_mb": size_mb,
            "audio_languages": film["audio_languages"], "subtitles": film["subtitles"],
            "origin_folder": str(old.parent), "origin_path": str(old), "current_path": str(new),
        })
        film[ORIGIN_COLUMN] = str(old)  # remember where the file came from
        film["full_path"], film["name"], film["folder"] = str(new), new.name, str(new.parent)

    write_csv(args.inventory, columns, rows)
    write_csv(args.report, REPORT_COLUMNS, report)
    if args.remove_empty_folders:
        removed = remove_empty_dirs({Path(r["origin_folder"]) for r in report}, protected=[args.root / DUPLICATES_FOLDER], limit=args.root)
        print(f"{len(removed)} empty folder(s) removed.")
    print(f"{len(report)} file(s) gathered. Inventory updated: {args.inventory}")
    print(f"Report (size, languages, original location): {args.report}")
    print(f"\nYour turn: open {args.root / DUPLICATES_FOLDER} and delete the versions you do not want.\nThen: python manage_duplicates.py restore {args.inventory} --apply")


def restore(args: argparse.Namespace) -> None:
    columns, rows = load_inventory(args.inventory)
    sorting = [film for film in rows if film[ORIGIN_COLUMN]]
    if not sorting:
        print("No film is being sorted.")
        return

    restored, deleted, reserved = [], [], set()
    for film in sorting:
        path, origin = Path(film["full_path"]), Path(film[ORIGIN_COLUMN])
        if not path.is_file():  # deleted by the user during the sort
            deleted.append((film, path))
            continue
        name = origin.name
        if not args.keep_names and (film["title_fr"] or film["title_en"]) and status_usable(film["imdb_status"]):
            name = build_name(film, path.suffix)  # standard name (drops a number (2) that became useless)
        new = free_path(origin.parent, name, reserved=reserved)
        reserved.add(new)
        restored.append((film, path, new))

    # Preview, film by film (the sorting folder bears the name of the film).
    groups = sorted({p.parent.name for _, p, _ in restored} | {p.parent.name for _, p in deleted})
    for group in groups:
        print(f"\n{group}")
        for _, path, new in restored:
            if path.parent.name == group:
                note = f"  (renamed: {new.name})" if new.name != path.name else ""
                print(f"  keeps     : {path.name}{note}\n              -> {new.parent}")
        for _, path in deleted:
            if path.parent.name == group:
                print(f"  deleted   : {path.name}")
        if not any(p.parent.name == group for _, p, _ in restored):
            print("  WARNING: no version of this film is kept!")

    print(f"\n{len(restored)} file(s) to restore, {len(deleted)} deleted file(s) to remove from the inventory.")
    if not args.apply:
        print("Preview only: run again with --apply to put the files back.")
        return

    history = []
    for film, path, new in restored:
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(new))
        except OSError as error:
            print(f"Failed: {path.name} ({error})", file=sys.stderr)
            continue
        history.append({"action": "restored", "from": str(path), "to": str(new)})
        film["full_path"], film["name"], film["folder"] = str(new), new.name, str(new.parent)
        film[ORIGIN_COLUMN] = ""

    for film, path in deleted:
        history.append({"action": "deleted", "from": str(path), "to": ""})
    deleted_ids = {id(film) for film, _ in deleted}
    rows = [row for row in rows if id(row) not in deleted_ids]

    write_csv(args.inventory, columns, rows)
    history_path = args.history or Path(f"duplicates_history_{datetime.now():%Y%m%d_%H%M%S}.csv")
    write_csv(history_path, ["action", "from", "to"], history)

    # Clean-up: empty sorting folders, then _Duplicates if it is empty.
    for folder in {p.parent for _, p, _ in restored} | {p.parent for _, p in deleted}:
        remove_if_empty(folder)
        if folder.parent.name == DUPLICATES_FOLDER:
            remove_if_empty(folder.parent)

    print(f"{len(history) - len(deleted)} file(s) restored, {len(deleted)} removed from the inventory.")
    print(f"Inventory updated: {args.inventory}\nHistory: {history_path}")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gather duplicate films to choose which to keep, then put them back.")
    commands = parser.add_subparsers(dest="command", required=True)

    cmd_gather = commands.add_parser("gather", help="Gather the duplicates in the sorting folder")
    cmd_gather.add_argument("inventory", type=Path, help="CSV completed by find_imdb_ids.py (modified in place)")
    cmd_gather.add_argument("--root", type=Path, required=True, help=f"Folder in which to create {DUPLICATES_FOLDER} (usually the library folder)")
    cmd_gather.add_argument("--report", type=Path, default=Path("duplicates_to_sort.csv"), help="CSV describing each version (default: duplicates_to_sort.csv)")
    cmd_gather.add_argument("--remove-empty-folders", action="store_true", help="Remove the original folders left empty (never the root folder)")
    cmd_gather.add_argument("--apply", action="store_true", help="Really move the files (without it: preview only)")
    cmd_gather.set_defaults(function=gather)

    cmd_restore = commands.add_parser("restore", help="Put the kept versions back to their original place")
    cmd_restore.add_argument("inventory", type=Path, help="Inventory CSV (modified in place)")
    cmd_restore.add_argument("--keep-names", action="store_true", help="Put each file back under its original name instead of the standard name")
    cmd_restore.add_argument("--apply", action="store_true", help="Really put the files back (without it: preview only)")
    cmd_restore.add_argument("--history", type=Path, default=None, help="History CSV (default: duplicates_history_<date>.csv)")
    cmd_restore.set_defaults(function=restore)
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    args.function(args)


if __name__ == "__main__":
    main()
