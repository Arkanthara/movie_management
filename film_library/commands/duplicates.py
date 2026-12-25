# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Step 4: gather duplicate films to choose which to keep, then put them back (preview unless --apply).

Duplicates have the same IMDb ID (and episode), whatever their languages. "gather" puts all versions side
by side in <root>/_Duplicates/<film>/; delete the unwanted ones (do not rename or move anything), then
"restore" puts the others back, with the standard name. Meanwhile the other steps leave these films alone.
"""

import argparse
from pathlib import Path

from film_library.commands.common import fail, load_inventory, parser, report_skipped, timestamped
from film_library.core.files import free_path, move, remove_empty_dirs
from film_library.core.inventory import add_columns, find_duplicates, set_location, status_usable, write_csv
from film_library.core.naming import base_name, build_name, clean_name

DUPLICATES_FOLDER = "_Duplicates"  # created inside --root
ORIGIN_COLUMN = "origin_path"  # original path of a film being sorted
REQUIRED_COLUMNS = [
    "name", "full_path", "folder", "audio_languages", "subtitles", "imdb_id", "imdb_status", "title_fr", "title_en",
    "year",
]  # fmt: skip
REPORT_COLUMNS = [
    "film", "imdb_id", "file", "size_mb", "audio_languages", "subtitles", "origin_folder", "origin_path",
    "current_path",
]  # fmt: skip
HISTORY_COLUMNS = ["action", "from", "to"]


def _load(path: Path) -> tuple[list[str], list[dict]]:
    columns, rows = load_inventory(path, REQUIRED_COLUMNS, '\nRun the "inventory" and "identify" commands first.')
    add_columns(columns, rows, [ORIGIN_COLUMN])
    return columns, rows


def _group_folder(film: dict, imdb_id: str) -> str:
    """ "French title - English title (year) [ttXXXXXXX]"."""
    base = clean_name(base_name(film))
    return f"{base} [{imdb_id}]" if base else imdb_id


def plan_gather(groups: dict, sorting_folder: Path):
    """Returns (plan [(group name, film, old path, new path)], skipped messages)."""
    plan, skipped, reserved = [], [], set()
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
        present.sort(key=lambda item: item[1].stat().st_size, reverse=True)  # biggest first
        group_folder = sorting_folder / _group_folder(present[0][0], imdb_id)
        for film, path in present:
            new = free_path(group_folder, path.name, reserved=reserved)
            reserved.add(new)
            plan.append((group_folder.name, film, path, new))
    return plan, skipped


def gather(args: argparse.Namespace) -> None:
    if not args.root.is_dir():
        fail(f"'{args.root}' is not a valid folder.")
    columns, rows = _load(args.inventory)
    groups = find_duplicates(rows)
    if not groups:
        print("No duplicate found.")
        return
    sorting_folder = args.root / DUPLICATES_FOLDER
    plan, skipped = plan_gather(groups, sorting_folder)

    current = None
    for group, film, old, _ in plan:
        if group != current:
            print(f"\n{group}")
            current = group
        print(f"  {old.name}")
        print(
            f"      {old.stat().st_size / 1_048_576:,.0f} MB | audio: {film['audio_languages'] or '?'} | "
            f"SUB: {film['subtitles'] or '-'} | from: {old.parent}"
        )
    report_skipped(skipped, "file(s)")
    print(
        f"\n{len({group for group, *_ in plan})} duplicate film(s), {len(plan)} file(s) to gather in {sorting_folder}."
    )
    old_paths = [old for _, _, old, _ in plan]
    cleanup = {"protected": [sorting_folder], "limit": args.root}
    if args.remove_empty_folders:
        emptied = remove_empty_dirs({p.parent for p in old_paths}, **cleanup, apply=False, removed_files=old_paths)
        print(f"{len(emptied)} folder(s) would become empty and be removed.")
    if not args.apply:
        print("Preview only: run again with --apply to gather.")
        return

    report = []
    for group, film, old, new in plan:
        size = round(old.stat().st_size / 1_048_576, 1)
        if not move(old, new):
            continue
        report.append(
            {
                "film": group,
                "imdb_id": film["imdb_id"],
                "file": new.name,
                "size_mb": size,
                "audio_languages": film["audio_languages"],
                "subtitles": film["subtitles"],
                "origin_folder": str(old.parent),
                "origin_path": str(old),
                "current_path": str(new),
            }
        )
        film[ORIGIN_COLUMN] = str(old)  # remember where the file came from
        set_location(film, new)
    write_csv(args.inventory, columns, rows)
    write_csv(args.report, REPORT_COLUMNS, report)
    if args.remove_empty_folders:
        removed = remove_empty_dirs({Path(row["origin_folder"]) for row in report}, **cleanup)
        print(f"{len(removed)} empty folder(s) removed.")
    print(f"{len(report)} file(s) gathered. Inventory updated: {args.inventory}")
    print(f"Report (size, languages, original location): {args.report}")
    print(f"\nYour turn: open {sorting_folder} and delete the versions you do not want.")
    print(f'Then run the command: duplicates restore "{args.inventory}" --apply')


def plan_restore(sorting: list[dict], keep_names: bool):
    """Returns (restored [(film, current path, new path)], deleted [(film, path)])."""
    restored, deleted, reserved = [], [], set()
    for film in sorting:
        path, origin = Path(film["full_path"]), Path(film[ORIGIN_COLUMN])
        if not path.is_file():  # deleted by the user during the sort
            deleted.append((film, path))
            continue
        name = origin.name
        if not keep_names and (film["title_fr"] or film["title_en"]) and status_usable(film["imdb_status"]):
            name = build_name(film, path.suffix)  # standard name (drops a number (2) that became useless)
        new = free_path(origin.parent, name, reserved=reserved)
        reserved.add(new)
        restored.append((film, path, new))
    return restored, deleted


def print_restore(restored: list, deleted: list) -> None:
    """Preview, film by film (the sorting folder bears the name of the film)."""
    groups = {path.parent.name for _, path, _ in restored} | {path.parent.name for _, path in deleted}
    for group in sorted(groups):
        print(f"\n{group}")
        kept = [(path, new) for _, path, new in restored if path.parent.name == group]
        for path, new in kept:
            note = f"  (renamed: {new.name})" if new.name != path.name else ""
            print(f"  keeps     : {path.name}{note}\n              -> {new.parent}")
        for _, path in deleted:
            if path.parent.name == group:
                print(f"  deleted   : {path.name}")
        if not kept:
            print("  WARNING: no version of this film is kept!")


def restore(args: argparse.Namespace) -> None:
    columns, rows = _load(args.inventory)
    sorting = [film for film in rows if film[ORIGIN_COLUMN]]
    if not sorting:
        print("No film is being sorted.")
        return
    restored, deleted = plan_restore(sorting, args.keep_names)
    print_restore(restored, deleted)
    print(f"\n{len(restored)} file(s) to restore, {len(deleted)} deleted file(s) to remove from the inventory.")
    if not args.apply:
        print("Preview only: run again with --apply to put the files back.")
        return

    history = []
    for film, path, new in restored:
        if not move(path, new):
            continue
        history.append({"action": "restored", "from": str(path), "to": str(new)})
        set_location(film, new)
        film[ORIGIN_COLUMN] = ""
    history += [{"action": "deleted", "from": str(path), "to": ""} for _, path in deleted]
    deleted_ids = {id(film) for film, _ in deleted}
    write_csv(args.inventory, columns, [row for row in rows if id(row) not in deleted_ids])
    history_path = args.history or timestamped("duplicates_history")
    write_csv(history_path, HISTORY_COLUMNS, history)

    # Clean-up: empty sorting folders, then _Duplicates if it is empty.
    folders = {path.parent for _, path, _ in restored} | {path.parent for _, path in deleted}
    remove_empty_dirs(folders | {f.parent for f in folders if f.parent.name == DUPLICATES_FOLDER})
    print(f"{len(history) - len(deleted)} file(s) restored, {len(deleted)} removed from the inventory.")
    print(f"Inventory updated: {args.inventory}\nHistory: {history_path}")


def main(argv: list[str]) -> None:
    arguments = parser("duplicates", "Gather duplicate films to choose which to keep, then put them back.")
    commands = arguments.add_subparsers(dest="command", required=True)

    sub = commands.add_parser("gather", help="Gather the duplicates in the sorting folder")
    sub.add_argument("inventory", type=Path, help='CSV completed by "identify" (modified in place)')
    sub.add_argument("--root", type=Path, required=True, help=f"Folder in which to create {DUPLICATES_FOLDER}")
    sub.add_argument("--report", type=Path, default=Path("duplicates_to_sort.csv"), help="CSV describing each version")
    sub.add_argument("--remove-empty-folders", action="store_true", help="Remove the folders left empty (never root)")
    sub.add_argument("--apply", action="store_true", help="Really move the files (without it: preview only)")
    sub.set_defaults(function=gather)

    sub = commands.add_parser("restore", help="Put the kept versions back to their original place")
    sub.add_argument("inventory", type=Path, help="Inventory CSV (modified in place)")
    sub.add_argument("--keep-names", action="store_true", help="Restore the original names, not the standard ones")
    sub.add_argument("--apply", action="store_true", help="Really put the files back (without it: preview only)")
    sub.add_argument("--history", type=Path, help="History CSV (default: duplicates_history_<date>.csv)")
    sub.set_defaults(function=restore)

    args = arguments.parse_args(argv)
    args.function(args)
