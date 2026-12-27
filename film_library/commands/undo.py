# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Go back: undo a rename or a move from its history CSV (preview unless --apply).

Understood: rename, classification, duplicates and undo histories, and duplicates_to_sort.csv. Files are
put back in reverse order; one that moved since, or whose old place is taken, is skipped and reported.
Deleted files cannot come back. An undo writes its own history, so it can be undone too.
"""

import os
import sys
from pathlib import Path

from film_library.commands.common import fail, parser, report_skipped, require_file, timestamped
from film_library.core.files import move, remove_empty_dirs
from film_library.core.inventory import add_columns, read_csv, set_location, write_csv

HISTORY_COLUMNS = ["old_path", "new_path"]
PATH_KINDS = ("classification", "rename", "undo")  # recognised by the name of the file


def read_operations(path: Path) -> tuple[str, list[tuple[Path, Path]], list[str]]:
    """Returns (kind, [(current location, old location)] in reverse order, warnings)."""
    columns, rows = read_csv(path)
    warnings = []
    if {"old_path", "new_path"} <= set(columns):
        operations = [(Path(row["new_path"]), Path(row["old_path"])) for row in rows if row["new_path"]]
        kind = next((kind for kind in PATH_KINDS if kind in path.name.lower()), "move")
    elif {"action", "from", "to"} <= set(columns):
        operations = [(Path(row["to"]), Path(row["from"])) for row in rows if row["action"] == "restored"]
        deleted = (row for row in rows if row["action"] == "deleted")
        warnings = [f"{Path(row['from']).name}: deleted by you, cannot be restored" for row in deleted]
        kind = "restore"
    elif {"origin_path", "current_path"} <= set(columns):
        operations = [(Path(row["current_path"]), Path(row["origin_path"])) for row in rows]
        kind = "gather"
    else:
        fail(f"{path} is not a recognised history (columns: {', '.join(columns)}).")
    return kind, operations[::-1], warnings


def clean_up(folders: set[Path], library: Path | None, apply: bool = True, removed_files=()) -> list[Path]:
    """Remove empty folders. Inside the library we walk up while empty; outside (e.g. a destination
    folder) only the folder itself is removed, never its parents."""
    base = library.resolve() if library else None
    inside = {folder for folder in folders if base and base in folder.resolve().parents}
    options = {"apply": apply, "removed_files": removed_files}
    return remove_empty_dirs(inside, limit=base, **options) + remove_empty_dirs(folders - inside, **options)


def plan_undo(operations: list, warnings: list[str]):
    """Returns (plan [(current, old)], skipped messages)."""
    plan, skipped, reserved = [], list(warnings), set()
    for current, back in operations:
        if not current.is_file():
            skipped.append(f"{current.name}: not found where the history says ({current.parent})")
        elif back in reserved or (back.exists() and not back.samefile(current)):
            skipped.append(f"{back.name}: the old location is already taken ({back.parent})")
        else:
            reserved.add(back)
            plan.append((current, back))
    return plan, skipped


def update_row(row: dict, kind: str, current: Path, back: Path) -> None:
    set_location(row, back)
    if kind == "classification" and "classification_folder" in row:
        row["classification_folder"] = ""
    elif kind == "gather" and "origin_path" in row:
        row["origin_path"] = ""
    elif kind == "restore":  # the film is being sorted again
        row["origin_path"] = str(current.parent / back.name)


def main(argv: list[str]) -> None:
    arguments = parser("undo", "Undo a rename or a move from its history CSV.")
    arguments.add_argument("history", type=Path, help="History CSV to undo")
    arguments.add_argument("--inventory", type=Path, help="Inventory CSV to update (recommended)")
    arguments.add_argument("--remove-empty-folders", action="store_true", help="Remove the folders left empty")
    arguments.add_argument("--library", type=Path, help="Library folder: limit of the empty-folder cleanup")
    arguments.add_argument("--apply", action="store_true", help="Really undo (without it: preview)")
    arguments.add_argument("--output", type=Path, help="History of the undo (default: undo_history_<date>.csv)")
    args = arguments.parse_args(argv)

    require_file(args.history)
    if args.inventory:
        require_file(args.inventory)
    kind, operations, warnings = read_operations(args.history)
    print(f'History "{kind}": {len(operations)} operation(s) to undo.')

    columns, rows, index = [], [], {}
    if args.inventory:
        columns, rows = read_csv(args.inventory)
        if kind == "restore":
            add_columns(columns, rows, ["origin_path"])
        index = {os.path.normcase(row.get("full_path", "")): row for row in rows}

    plan, skipped = plan_undo(operations, warnings)
    for current, back in plan:
        new_name = f"  (as {back.name})" if back.name != current.name else ""
        print(f"{current.name}\n  -> {back.parent}{new_name}")
    report_skipped(skipped, "item(s)")
    if args.remove_empty_folders:
        files = [current for current, _ in plan]
        emptied = clean_up({f.parent for f in files}, args.library, apply=False, removed_files=files)
        print(f"\n{len(emptied)} folder(s) would become empty and be removed.")
    print(f"\n{len(plan)} file(s) to put back.")
    if not args.apply:
        print("Preview only: run again with --apply to undo.")
        return

    history, sources = [], set()
    for current, back in plan:
        if not move(current, back):
            continue
        history.append({"old_path": str(current), "new_path": str(back)})
        sources.add(current.parent)
        if (row := index.get(os.path.normcase(str(current)))) is not None:
            update_row(row, kind, current, back)
        elif args.inventory:
            print(
                f"Warning: {current.name} is not in the inventory (file put back, inventory unchanged)", file=sys.stderr
            )

    if args.inventory:
        write_csv(args.inventory, columns, rows)
    output = args.output or timestamped("undo_history")
    write_csv(output, HISTORY_COLUMNS, history)
    updated = f" Inventory updated: {args.inventory}" if args.inventory else ""
    print(f"{len(history)} file(s) put back.{updated}")
    print(f"Undo history: {output}")
    if args.remove_empty_folders:
        print(f"{len(clean_up(sources, args.library))} empty folder(s) removed.")
