# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The "PROGRESS ..." lines that the commands print and that the interface turns into a progress bar."""

import json
import re

PREFIX = "PROGRESS "
PLAN_PREFIX = "PROGRESS plan="
STEP = re.compile(r"PROGRESS (\d+)/(\d+)")
SCAN = re.compile(r"PROGRESS scan=(\S+):([0-9.]+)")


def step(done: int, total: int) -> None:
    print(f"PROGRESS {done}/{total}", flush=True)


def scan(file_name: str, fraction: str) -> None:
    print(f"PROGRESS scan={file_name}:{fraction}", flush=True)


def plan(file_names: list[str]) -> None:
    """Announce the dataset files about to be read, in order."""
    print(f"{PLAN_PREFIX}{json.dumps(file_names)}", flush=True)
