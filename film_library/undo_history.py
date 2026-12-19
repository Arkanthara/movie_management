#!/usr/bin/env python3
"""Go back: undo a rename or a move from its history CSV.

Understood histories:
    rename_history_<date>.csv          (rename_films.py)
    classification_history_<date>.csv  (classify.py)
    duplicates_history_<date>.csv      (manage_duplicates.py restore: "restored" files go back into _Duplicates;
                                        "deleted" ones cannot come back)
    duplicates_to_sort.csv             (manage_duplicates.py gather: files go back to their original place;
                                        those deleted in the meantime are skipped)
    undo_history_<date>.csv            (a previous undo: an undo can be undone)

Every file is put back to its old location (folders are recreated if needed), in the reverse order of
the operation. A file that is no longer where the history says, or whose old location is already
taken, is skipped and reported. The inventory (columns full_path, name, folder) is updated.

For safety the script only PREVIEWS by default: nothing is moved until --apply is given. A real undo
writes its own history (undo_history_<date>.csv).

Examples:
    python undo_history.py rename_history_20260101_120000.csv --inventory films.csv
    python undo_history.py classification_history_20260101_120000.csv --inventory films.csv --apply
"""

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from common import add_columns, read_csv, remove_empty_dirs, write_csv


def read_operations(path: Path) -> tuple[str, list[tuple[Path, Path]], list[str]]:
    """Read the history. Returns (kind, [(current location, old location)], warnings), in reverse order."""
    columns, rows = read_csv(path)
    warnings: list[str] = []
    if {"old_path", "new_path"} <= set(columns):
        operations = [(Path(r["new_path"]), Path(r["old_path"])) for r in rows if r["new_path"]]
        name = path.name.lower()
        kind = "classification" if "classification" in name else "rename" if "rename" in name else "undo" if "undo" in name else "move"
    elif {"action", "from", "to"} <= set(columns):
        operations = []
        for row in rows:
            if row["action"] == "restored":
                operations.append((Path(row["to"]), Path(row["from"])))
            elif row["action"] == "deleted":
                warnings.append(f"{Path(row['from']).name}: deleted by you, cannot be restored")
        kind = "restore"
    elif {"origin_path", "current_path"} <= set(columns):
        operations = [(Path(r["current_path"]), Path(r["origin_path"])) for r in rows]
        kind = "gather"
    else:
        sys.exit(f"Error: {path} is not a recognised history (columns: {', '.join(columns)}).")
    return kind, list(reversed(operations)), warnings


def clean_up(folders: set[Path], library: Path | None, apply: bool, removed_files=()) -> list[Path]:
    """Remove empty folders. Inside the library we walk up while empty; outside (e.g. a destination
    folder) only the folder itself is removed, never its parents."""
    base = library.resolve() if library else None
    inside = {d for d in folders if base and base in d.resolve().parents}
    return (
        remove_empty_dirs(inside, limit=base, apply=apply, removed_files=removed_files)
        + remove_empty_dirs(folders - inside, apply=apply, removed_files=removed_files)
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Undo a rename or a move from its history CSV.")
    parser.add_argument("history", type=Path, help="History CSV to undo")
    parser.add_argument("--inventory", type=Path, default=None, help="Inventory CSV to update (recommended)")
    parser.add_argument("--remove-empty-folders", action="store_true", help="Remove the folders left empty after the undo")
    parser.add_argument("--library", type=Path, default=None, help="Library folder: limit of the empty-folder cleanup (never removed nor exceeded)")
    parser.add_argument("--apply", action="store_true", help="Really undo (without it: preview)")
    parser.add_argument("--output", type=Path, default=None, help="History CSV of the undo (default: undo_history_<date>.csv)")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    for file in (args.history, args.inventory):
        if file is not None and not file.is_file():
            sys.exit(f"Error: file not found: {file}")

    kind, operations, warnings = read_operations(args.history)
    print(f'History "{kind}": {len(operations)} operation(s) to undo.')

    columns, rows, index = [], [], {}
    if args.inventory:
        columns, rows = read_csv(args.inventory)
        if kind == "restore":
            add_columns(columns, rows, ["origin_path"])
        index = {os.path.normcase(row.get("full_path", "")): row for row in rows}

    plan, skipped, reserved = [], list(warnings), set()
    for current, back in operations:
        if not current.is_file():
            skipped.append(f"{current.name}: not found where the history says ({current.parent})")
        elif back in reserved or (back.exists() and not back.samefile(current)):
            skipped.append(f"{back.name}: the old location is already taken ({back.parent})")
        else:
            reserved.add(back)
            plan.append((current, back))

    for current, back in plan:
        print(f"{current.name}\n  -> {back.parent}" + (f"  (as {back.name})" if back.name != current.name else ""))
    if skipped:
        print(f"\n{len(skipped)} item(s) skipped:", file=sys.stderr)
        for message in skipped:
            print(f"  - {message}", file=sys.stderr)

    if args.remove_empty_folders:
        to_remove = clean_up({current.parent for current, _ in plan}, args.library, False, [current for current, _ in plan])
        print(f"\n{len(to_remove)} folder(s) would become empty and be removed.")
    print(f"\n{len(plan)} file(s) to put back.")
    if not args.apply:
        print("Preview only: run again with --apply to undo.")
        return

    history, sources = [], set()
    for current, back in plan:
        try:
            back.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(back))
        except OSError as error:
            print(f"Failed: {current.name} ({error})", file=sys.stderr)
            continue
        history.append({"old_path": str(current), "new_path": str(back)})
        sources.add(current.parent)
        row = index.get(os.path.normcase(str(current)))
        if row is not None:
            row["full_path"], row["name"], row["folder"] = str(back), back.name, str(back.parent)
            if kind == "classification" and "classification_folder" in row:
                row["classification_folder"] = ""
            elif kind == "gather" and "origin_path" in row:
                row["origin_path"] = ""
            elif kind == "restore":  # the film is being sorted again
                row["origin_path"] = str(current.parent / back.name)
        elif args.inventory:
            print(f"Warning: {current.name} is not in the inventory (file put back, inventory unchanged)", file=sys.stderr)

    if args.inventory:
        write_csv(args.inventory, columns, rows)
    output = args.output or Path(f"undo_history_{datetime.now():%Y%m%d_%H%M%S}.csv")
    write_csv(output, ["old_path", "new_path"], history)
    print(f"{len(history)} file(s) put back." + (f" Inventory updated: {args.inventory}" if args.inventory else ""))
    print(f"Undo history: {output}")
    if args.remove_empty_folders:
        removed = clean_up(sources, args.library, True)
        print(f"{len(removed)} empty folder(s) removed.")


if __name__ == "__main__":
    main()
