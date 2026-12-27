# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Video files, recycle bins, safe moves and small JSON files."""

import json
import shutil
import sys
from pathlib import Path

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts", ".flv", ".webm"}
# Recycle bins and system folders of Windows, macOS, Linux and NAS: never scanned nor touched.
TRASH_FOLDERS = {
    "$recycle.bin", "recycler", "recycled", "system volume information", "#recycle", "@recycle", ".trash", ".trashes",
    ".recycle",
}  # fmt: skip


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS


def is_trash_folder(name: str) -> bool:
    lower = name.lower()
    return lower in TRASH_FOLDERS or lower.startswith(".trash-")


def in_trash(path: str | Path) -> bool:
    """True if the path is, or is inside, a recycle bin."""
    return any(is_trash_folder(part) for part in Path(path).parts)


def is_inside(path: str | Path, folder: Path) -> bool:
    """True if `path` is somewhere below `folder` (which must be resolved)."""
    return folder in Path(path).resolve().parents


def free_path(folder: Path, name: str, current: Path | None = None, reserved=()) -> Path:
    """folder/name, or "name (2)", "name (3)"... if that path is already taken.

    Taken means: in `reserved` (given during this run), or existing without being the `current` file.
    """
    stem, extension = Path(name).stem, Path(name).suffix
    number = 1
    while True:
        candidate = folder / (name if number == 1 else f"{stem} ({number}){extension}")
        exists_elsewhere = candidate.exists() and not (current is not None and candidate.samefile(current))
        if candidate not in reserved and not exists_elsewhere:
            return candidate
        number += 1


def move(old: Path, new: Path) -> bool:
    """Move a file, creating the destination folder. A failure is reported and returns False."""
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(new))
    except OSError as error:
        print(f"Failed: {old.name} ({error})", file=sys.stderr)
        return False
    return True


def remove_empty_dirs(folders, protected=(), limit=None, apply=True, removed_files=()) -> list[Path]:
    """Remove the given folders if empty, then their parents while they are empty too.

    - protected: folders that must never be removed.
    - limit: the library folder, never removed nor exceeded. Without it, parents are left alone.
    - apply=False: simulation, `removed_files` being considered already gone.
    Returns the folders removed (or that would be).
    """
    protected = {Path(p).resolve() for p in protected if p}
    limit = Path(limit).resolve() if limit else None
    gone = {Path(p) for p in removed_files}
    removed = []
    for current in sorted(set(folders), key=lambda d: len(d.parts), reverse=True):
        while True:
            try:
                real = current.resolve()
                if not current.is_dir() or current in gone or real in protected:
                    break
                if limit and (real == limit or limit not in real.parents):
                    break
                if any(child not in gone for child in current.iterdir()):
                    break
                if apply:
                    current.rmdir()
                else:
                    gone.add(current)
            except OSError:
                break
            removed.append(current)
            if limit is None:
                break
            current = current.parent
    return removed


def read_json(path: Path, default):
    """Content of a JSON file, or `default` if it is missing, unreadable or of another type."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def write_json(path: Path, data, **options) -> None:
    """Write through a temporary file, so that a half-written file is never left behind."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, **options) + "\n", encoding="utf-8")
    temporary.replace(path)
