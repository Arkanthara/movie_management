# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""What the command-line tools share."""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from film_library.core.inventory import read_csv


def parser(command: str, description: str) -> argparse.ArgumentParser:
    return argparse.ArgumentParser(prog=f"film-library {command}", description=description)


def fail(message: str) -> None:
    sys.exit(f"Error: {message}")


def require_file(path: Path) -> None:
    if not path.is_file():
        fail(f"file not found: {path}")


def load_inventory(path: Path, required=(), hint: str = "") -> tuple[list[str], list[dict]]:
    """Read the inventory, checking that the previous steps filled the columns needed."""
    require_file(path)
    columns, rows = read_csv(path)
    if missing := [column for column in required if column not in columns]:
        fail(f"missing columns: {', '.join(missing)}.{hint}")
    return columns, rows


def report_skipped(messages: list[str], noun: str = "film(s)") -> None:
    if messages:
        print(f"\n{len(messages)} {noun} skipped:", file=sys.stderr)
        for message in messages:
            print(f"  - {message}", file=sys.stderr)


def timestamped(prefix: str) -> Path:
    """Default name of a history file: <prefix>_<date>_<time>.csv."""
    return Path(f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}.csv")
