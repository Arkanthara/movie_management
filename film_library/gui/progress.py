# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Progress of the running command: what its output means, and the widgets that show it."""

import json
import re
import time
import tkinter as tk
from pathlib import Path
from typing import NamedTuple

from film_library.core import progress as protocol
from film_library.core.imdb import uncompressed_size
from film_library.gui.i18n import tr
from film_library.gui.theme import C, blend
from film_library.gui.widgets import NeonButton, bordered, frame, label

ELAPSED_REFRESH_S = 1
REMAINING_REFRESH_S = 5
SILENT_AFTER_S = 20  # then say that the command is still running


class Update(NamedTuple):
    fraction: float | None = None  # position of the bar
    status: str | None = None  # text above the bar
    activity: str | None = None  # what to mention if the command stays silent


class CountTracker:
    """Follows the "PROGRESS done/total" lines."""

    estimate = 0.0  # fraction done, when it is reliable enough to estimate the remaining time

    def __init__(self, what: str):
        self.what = what

    def hides(self, line: str) -> bool:
        """Lines that are not worth showing in the console."""
        return False

    def status(self, done: int, total: int) -> str:
        return f"{self.what}: {done} / {total}"

    def feed(self, line: str) -> Update | None:
        if match := protocol.STEP.match(line):
            done, total = int(match[1]), max(1, int(match[2]))
            return Update(done / total, self.status(done, total))
        return None


class DownloadTracker(CountTracker):
    def __init__(self):
        super().__init__("")

    def status(self, done: int, total: int) -> str:
        return tr("Downloading: {done} / {total} MB", done=done, total=total)

    def feed(self, line: str) -> Update | None:
        if update := super().feed(line):
            return update
        return Update(status=line.rstrip(".")) if line.startswith("Downloading") else None


class ImdbTracker:
    """The IMDb search: datasets scans, weighted by their size (90 %), then studios from Wikidata (10 %)."""

    SCANS_SHARE = 0.9

    def __init__(self, folder: Path):
        self.folder = folder
        self.plan: list[tuple[str, int]] = []  # (dataset file, size) in reading order
        self.position = 0  # index of the scan in progress
        self.work_done = 0
        self.scanning = 0.0  # size already read of the scan in progress
        self.estimate = 0.0

    def hides(self, line: str) -> bool:
        return line.startswith("Reading ")

    def feed(self, line: str) -> Update | None:
        starting = Update(activity=tr("Starting IMDb lookup"))
        if line.startswith(protocol.PLAN_PREFIX):
            names = json.loads(line.removeprefix(protocol.PLAN_PREFIX))
            paths = [self.folder / name for name in names]
            self.plan = [(path.name, uncompressed_size(path) or path.stat().st_size) for path in paths]
            return self._scans(starting)
        if line.startswith("Reading "):
            return starting
        if match := protocol.SCAN.match(line):
            return self._scan(match[1], min(1.0, float(match[2])), starting)
        if line.startswith("Studios:"):
            return self._studios(line)
        return Update(activity=line) if line.startswith("Wikidata:") else None

    def _scan(self, file_name: str, fraction: float, starting: Update) -> Update:
        if self.position < len(self.plan) and self.plan[self.position][0] != file_name:  # a planned scan was skipped
            later = range(self.position, len(self.plan))
            self.position = next((i for i in later if self.plan[i][0] == file_name), self.position)
        if self.position >= len(self.plan):
            return starting
        size = self.plan[self.position][1]
        self.scanning = size * fraction
        if fraction >= 1.0:
            self.work_done += size
            self.position += 1
            self.scanning = 0.0
        return self._scans(starting)

    def _scans(self, starting: Update) -> Update:
        total = sum(size for _, size in self.plan)
        if not total:
            return starting
        fraction = min(1.0, (self.work_done + self.scanning) / total)
        self.estimate = max(self.estimate, self.SCANS_SHARE * fraction)
        return starting._replace(fraction=self.estimate)

    def _studios(self, line: str) -> Update:
        if match := re.match(r"Studios: (\d+)/(\d+)", line):
            fraction = self.SCANS_SHARE + (1 - self.SCANS_SHARE) * int(match[1]) / max(1, int(match[2]))
            self.estimate = max(self.estimate, fraction)
        elif re.match(r"Studios: \d+ film\(s\) to ask Wikidata", line):
            self.estimate = self.SCANS_SHARE
        else:
            self.estimate = max(self.estimate, self.SCANS_SHARE)
        return Update(fraction=self.estimate, activity=line)


class ProgressBar(tk.Canvas):
    """Segmented gradient bar: idle, determinate, indeterminate, done or error."""

    def __init__(self, parent, height: int = 24):
        super().__init__(
            parent, height=height, bg=C["console"], highlightthickness=1, highlightbackground=C["line"], bd=0
        )
        self.mode, self.fraction, self.t = "idle", 0.0, 0.0
        self.bind("<Configure>", lambda _e: self.draw())
        self._animate()

    def set(self, mode: str, fraction: float = 0.0) -> None:
        self.mode, self.fraction = mode, max(0.0, min(1.0, fraction))
        self.draw()

    def _animate(self) -> None:
        self.t = (self.t + 0.02) % 1.0
        if self.mode == "indeterminate":
            self.draw()
        self.after(40, self._animate)

    def _segments(self, x0: float, x1: float, color) -> None:
        width, x = self.winfo_width(), x0
        while x < x1:
            self.create_rectangle(x, 4, min(x + 5, x1), self.winfo_height() - 4, fill=color(x / width), outline="")
            x += 7

    def draw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        if width < 20:
            return

        def gradient(t: float) -> str:
            return blend(C["mauve"], C["pink"], t)

        edge = None
        if self.mode in ("determinate", "done"):
            edge = width * self.fraction
            self._segments(0, edge, gradient)
        elif self.mode == "error":
            self._segments(0, width, lambda _t: C["red"])
        elif self.mode == "indeterminate":
            block = width * 0.22
            start = self.t * (width + block) - block
            self._segments(max(0, start), min(width, start + block), gradient)
        if edge and 0 < edge < width:  # bright dot at the end of the bar
            self.create_line(edge, 2, edge, self.winfo_height() - 2, fill=blend(C["mauve"], "#ffffff", 0.7), width=2)


def format_timer(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


class ProgressArea(tk.Frame):
    """Status line, timers, progress bar and STOP button."""

    def __init__(self, parent, on_stop):
        super().__init__(parent, bg=parent["bg"])
        self.started = self.elapsed_shown = self.remaining_shown = self.output_at = 0.0
        self.activity = ""
        self.columnconfigure(0, weight=1)
        self.status = label(self, tr("Ready."), font="bold", anchor="w")
        self.status.grid(row=0, column=0, sticky="w")
        timers = frame(self)
        timers.grid(row=0, column=1, sticky="e", padx=(8, 0))
        self.elapsed = self._timer(timers, 0, tr("Time spent"))
        self.remaining = self._timer(timers, 1, tr("Time remaining"))
        self.bar = ProgressBar(self)
        self.bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.stop_button = NeonButton(self, "STOP", on_stop, "red", pady=2)
        self.stop_button.grid(row=1, column=1, padx=(8, 0), pady=(4, 0))
        self.stop_button.set_enabled(False)

    def _timer(self, parent, column: int, title: str) -> tk.Label:
        box = bordered(parent)
        box.grid(row=0, column=column, padx=(0, 4) if column == 0 else 0)
        label(box, title, "muted", width=14, anchor="center").pack(padx=8, pady=(4, 0))
        value = label(box, "--:--", font="bold", width=8, anchor="center")
        value.pack(padx=8, pady=(0, 4))
        return value

    def show_status(self, text: str, color: str) -> None:
        self.status.config(text=text, fg=C[color])

    def start(self) -> None:
        self.started = time.time()
        self.elapsed_shown = self.remaining_shown = self.output_at = time.monotonic()
        self.activity = tr("Starting…")
        self.show_status(self.activity, "mauve")
        self.elapsed.config(text=format_timer(0))
        self.remaining.config(text="--:--")
        self.bar.set("indeterminate")

    def seconds(self) -> int:
        return int(time.time() - self.started)

    def output(self, line: str) -> None:
        """A line arrived from the command."""
        self.output_at, self.activity = time.monotonic(), line or self.activity

    def show(self, update: Update) -> None:
        if update.fraction is not None:
            self.bar.set("determinate", update.fraction)
        if update.status is not None:
            self.show_status(update.status, "mauve")
        if update.activity is not None:
            self.activity = update.activity

    def tick(self, estimate: float) -> None:
        """Refresh the timers while a command runs; `estimate` is the fraction done, or 0 if unknown."""
        elapsed, now = self.seconds(), time.monotonic()
        if now - self.elapsed_shown >= ELAPSED_REFRESH_S:
            self.elapsed.config(text=format_timer(elapsed))
            self.elapsed_shown = now
        if now - self.remaining_shown >= REMAINING_REFRESH_S:
            known = elapsed >= 10 and 0.02 <= estimate < 1
            self.remaining.config(text=format_timer(int(elapsed * (1 - estimate) / estimate)) if known else "--:--")
            self.remaining_shown = now
        silent = int(now - self.output_at)
        if silent >= SILENT_AFTER_S:
            text = tr(
                "Still running: {activity} (no output for {seconds} s)", activity=self.activity[:90], seconds=silent
            )
            self.show_status(text, "amber")

    def finish(self, message: str, color: str, succeeded: bool) -> None:
        self.elapsed.config(text=format_timer(self.seconds()))
        self.remaining.config(text="00:00" if succeeded else "--:--")
        self.bar.set("done" if succeeded else "error", 1.0)
        self.show_status(message, color)
