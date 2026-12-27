# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The main window: header, folders, steps, dashboard, progress and console."""

import csv
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox

from film_library import APP_NAME, COPYRIGHT, REPOSITORY, __version__
from film_library.core.inventory import STATUS_CHECK, find_duplicates, is_film_row, read_csv, status_usable
from film_library.gui.i18n import LANGUAGES, get_language, set_language, tr
from film_library.gui.organize import OrganizePanel
from film_library.gui.panels import DuplicatesPanel, ImdbPanel, InventoryPanel, Panel, RenamePanel, UndoPanel
from film_library.gui.progress import ProgressArea
from film_library.gui.runner import Runner
from film_library.gui.session import DATA_FOLDER, Settings
from film_library.gui.theme import FONTS, C, blend, load_fonts, style_ttk
from film_library.gui.widgets import (
    ChoiceGroup,
    Console,
    PathField,
    bordered,
    frame,
    label,
    scrolling_area,
)

STEPS: list[type[Panel]] = [InventoryPanel, ImdbPanel, RenamePanel, DuplicatesPanel, OrganizePanel, UndoPanel]
STATUS_COLOR = {"idle": "muted", "running": "mauve", "ok": "green", "preview": "amber", "error": "red"}
LEGEND = [("to do", "idle"), ("running", "running"), ("done", "ok"), ("preview done", "preview"), ("error", "error")]
TILES = [  # (key, caption, color)
    ("films", "films", "mauve"), ("sure", "sure IDs", "green"), ("check", "to check", "amber"),
    ("unsearched", "not searched", "muted"), ("duplicates", "duplicate films", "pink"),
    ("organized", "organized films", "mauve"),
]  # fmt: skip
DELAY_AFTER_TYPING_MS = 400
PULSE_MS = 450


@dataclass
class Job:
    """What is known about the command running."""

    step: str
    tracker: object  # turns output lines into progress (see progress.py), or None
    preview: bool
    after_success: Callable | None
    on_rail: bool  # show its state on the step in the left column


def read_dashboard(inventory: Path) -> tuple[dict, str]:
    """(values of the tiles, share of sure IDs) from the inventory."""
    columns, rows = read_csv(inventory)
    films = list(filter(is_film_row, rows))
    has_status = "imdb_status" in columns
    sure = sum(status_usable(film.get("imdb_status", "")) for film in films)
    unsearched = sum(not film.get("imdb_status", "").strip() and not film.get("imdb_id", "").strip() for film in films)
    values = {
        "films": len(films),
        "sure": sure,
        "check": sum(film.get("imdb_status") == STATUS_CHECK for film in films),
        "unsearched": unsearched if has_status else "-",
        "duplicates": len(find_duplicates(rows)) if has_status else "-",
        "organized": sum(bool(film.get("classification_folder", "").strip()) for film in films),
    }
    return values, f" · {sure / len(films):.0%}" if films and has_status else ""


class Application:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title(APP_NAME)
        root.configure(bg=C["bg"])
        root.geometry("1240x1010")
        root.minsize(1020, 700)
        try:  # sharp rendering on high-density Windows screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        load_fonts(root)
        style_ttk(root)

        # What outlives a rebuild of the window (when the language changes).
        self.settings = Settings([step.key for step in STEPS])
        set_language(self.settings.language.get())
        self.settings.language.set(get_language())
        self.selected_step = STEPS[0].key
        self.previews: set[str] = set()  # steps previewed
        self.chosen_histories: set[Path] = set()
        self.lists_declined = False  # "go on without the Wikipedia lists"
        self.job = Job("", None, False, None, True)
        self.runner = Runner(root, self._on_line, self._on_exit, self._on_tick)

        self.settings.language.trace_add("write", lambda *_: self._switch_language())
        self._when_changed(self.settings.csv, self._csv_changed)
        self._when_changed(self.settings.imdb, lambda: self.panels["imdb"].refresh())
        self._when_changed(self.settings.classification_source, lambda: self.panels["organize"].scope_changed())
        self.build()
        self._pulse(True)
        root.protocol("WM_DELETE_WINDOW", self._quit)

    def _when_changed(self, variable: tk.StringVar, callback: Callable) -> None:
        """Call back a moment after the variable changed (the user may still be typing)."""
        variable.trace_add("write", lambda *_: self.root.after(DELAY_AFTER_TYPING_MS, callback))

    # -- building the window -----------------------------------------------------

    def build(self) -> None:
        """(Re)build the whole window."""
        for child in self.root.winfo_children():
            child.destroy()
        self.lockable = []  # buttons greyed out while a command runs
        self._build_header()
        self._build_folders()
        self._build_body()
        self.panels["organize"].reload()
        self.select_step(self.selected_step)
        self.refresh_stats()
        for panel in self.panels.values():
            panel.refresh()

    def _build_header(self) -> None:
        bar = tk.Frame(self.root, bg=C["bg"])
        bar.pack(fill="x", padx=18, pady=(10, 0))
        canvas = tk.Canvas(bar, height=62, bg=C["bg"], highlightthickness=0)
        canvas.pack(side="left", fill="x", expand=True)
        for x, y, color in ((21, 26, blend(C["mauve"], C["bg"], 0.7)), (18, 23, C["pink"])):  # shadow, then title
            canvas.create_text(x, y, text=APP_NAME.upper(), anchor="w", font=FONTS["logo"], fill=color)
        steps = tr("inventory  >  IMDb  >  renaming  >  duplicates  >  organizing")
        canvas.create_text(270, 30, anchor="w", font=FONTS["ui"], fill=C["muted"], text=steps)

        def draw_line(_event=None) -> None:
            canvas.delete("line")
            width = canvas.winfo_width()
            for x in range(0, width, 6):
                color = blend(C["mauve"], C["pink"], x / max(1, width))
                canvas.create_rectangle(x, 56, x + 4, 58, fill=color, outline="", tags="line")

        canvas.bind("<Configure>", draw_line)
        ChoiceGroup(bar, list(LANGUAGES.items()), self.settings.language).pack(side="right", anchor="n", pady=8)
        about = label(bar, tr("About"), "muted", cursor="hand2")
        about.pack(side="right", anchor="n", padx=(0, 18), pady=10)
        about.bind("<Button-1>", lambda _e: self.about())

    def _build_folders(self) -> None:
        box = tk.Frame(self.root, bg=C["panel"], highlightthickness=1, highlightbackground=C["line"])
        box.pack(fill="x", padx=18, pady=(8, 0))
        inner = frame(box)
        inner.pack(fill="x", padx=12, pady=8)
        inner.columnconfigure(0, weight=1)
        inner.columnconfigure(1, weight=1)
        fields = [
            ("Films folder", self.settings.library, "folder"),
            ("Inventory CSV", self.settings.csv, "csv_output"),
            ("IMDb datasets folder", self.settings.imdb, "folder"),
        ]
        for index, (title, variable, kind) in enumerate(fields):
            field = PathField(inner, tr(title), variable, kind, DATA_FOLDER)
            padx = (0, 14) if index % 2 == 0 else 0
            field.grid(row=index // 2, column=index % 2, sticky="ew", padx=padx, pady=3)

    def _build_body(self) -> None:
        body = tk.Frame(self.root, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=18, pady=10)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        rail = bordered(body, width=262)
        rail.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        rail.grid_propagate(False)

        right = frame(body)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1, minsize=200)
        right.rowconfigure(3, weight=2, minsize=160)
        self._build_tiles(right)
        self._build_panels(right)
        self._build_rail(rail)
        self.progress = ProgressArea(right, self.stop)
        self.progress.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.progress.stop_button.set_enabled(self.runner.busy)
        self.console = Console(right)
        self.console.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        welcome = tr("Welcome. Fill in the 3 fields at the top, then follow the steps from top to bottom.")
        self.console.write(welcome + "\n", "muted")

    def _build_tiles(self, parent) -> None:
        tiles = frame(parent)
        tiles.grid(row=0, column=0, sticky="ew")
        self.tiles, self.tile_captions = {}, {}
        for index, (key, caption, color) in enumerate(TILES):
            tiles.columnconfigure(index, weight=1, uniform="tile")
            tile = bordered(tiles)
            tile.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 8, 0))
            self.tiles[key] = label(tile, "-", color, "big")
            self.tiles[key].pack(anchor="w", padx=12, pady=(6, 0))
            self.tile_captions[key] = label(tile, tr(caption), "muted")
            self.tile_captions[key].pack(anchor="w", padx=12, pady=(0, 8))

    def _build_panels(self, parent) -> None:
        def wrap_descriptions(width: int) -> None:
            for panel in self.panels.values():
                panel.description.config(wraplength=max(300, width - 60))

        area, self.panel_canvas, container = scrolling_area(parent, on_resize=wrap_descriptions)
        area.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        container.columnconfigure(0, weight=1)
        self.panels: dict[str, Panel] = {}
        for step in STEPS:
            panel = self.panels[step.key] = step(container, self)
            panel.grid(row=0, column=0, sticky="nsew", padx=16, pady=12)

    def _build_rail(self, rail) -> None:
        label(rail, tr("STEPS"), "muted", "bold").pack(anchor="w", padx=14, pady=(12, 6))
        self.rail_items = {}
        for step in STEPS:
            self._rail_item(rail, step)
        legend = frame(rail)
        legend.pack(side="bottom", fill="x", padx=14, pady=12)
        for text, status in LEGEND:
            line = frame(legend)
            line.pack(anchor="w")
            label(line, "●", STATUS_COLOR[status]).pack(side="left")
            label(line, " " + tr(text), "muted").pack(side="left")

    def _rail_item(self, rail, step: type[Panel]) -> None:
        item = tk.Frame(rail, bg=C["panel"], cursor="hand2")
        item.pack(fill="x", pady=1)
        stripe = frame(item, width=3)
        stripe.pack(side="left", fill="y")
        dot = label(item, "●", "muted")
        dot.pack(side="left", padx=(10, 6))
        texts = frame(item)
        texts.pack(side="left", fill="x", pady=7)
        title = label(texts, f"{step.number}  {tr(step.title)}", font="bold", anchor="w")
        title.pack(anchor="w")
        subtitle = label(texts, tr(step.subtitle), "muted", anchor="w")
        subtitle.pack(anchor="w")
        widgets = [item, stripe, dot, texts, title, subtitle]
        for widget in widgets:
            widget.bind("<Button-1>", lambda _e: self.select_step(step.key))
        self.rail_items[step.key] = (widgets, stripe, dot)

    # -- navigation and state ------------------------------------------------------

    def select_step(self, key: str) -> None:
        self.selected_step = key
        for other, panel in self.panels.items():  # only the chosen panel takes room
            panel.grid() if other == key else panel.grid_remove()
        self.panel_canvas.yview_moveto(0)
        if key == "undo":
            self.panels[key].refresh()
        self._paint_rail()

    def _paint_rail(self, pulse: bool = True) -> None:
        for key, (widgets, stripe, dot) in self.rail_items.items():
            selected = key == self.selected_step
            bg = C["panel2" if selected else "panel"]
            for widget in widgets:
                widget.config(bg=bg)
            stripe.config(bg=C["pink"] if selected else bg)
            status = self.settings.statuses.get(key, "idle")
            color = C[STATUS_COLOR[status]]
            dot.config(fg=blend(color, bg, 0.7) if status == "running" and not pulse else color)

    def _pulse(self, on: bool) -> None:
        """Blink the dot of the running step."""
        if "running" in self.settings.statuses.values():
            self._paint_rail(on)
        self.root.after(PULSE_MS, lambda: self._pulse(not on))

    def _set_status(self, status: str) -> None:
        if self.job.on_rail:  # side commands (download, lists) do not colour their step
            self.settings.statuses[self.job.step] = status
            self._paint_rail()

    def refresh_stats(self) -> None:
        inventory = Path(self.settings.csv.get().strip() or "x")
        if not inventory.is_file():
            for tile in self.tiles.values():
                tile.config(text="-")
            return
        try:
            values, share = read_dashboard(inventory)
        except (OSError, ValueError, KeyError, csv.Error):  # CSV open elsewhere, malformed...
            return
        for key, value in values.items():
            self.tiles[key].config(text=str(value))
        self.tile_captions["sure"].config(text=tr("sure IDs") + share)

    def _csv_changed(self) -> None:
        self.panels["organize"].reload()
        self.refresh_stats()
        self.panels["organize"].refresh()
        self.lists_declined = False

    def _switch_language(self) -> None:
        if self.runner.busy:
            messagebox.showwarning(
                tr("Language"), tr("Wait for the running step to finish before changing the language.")
            )
            self.settings.language.set(get_language())
            return
        set_language(self.settings.language.get())
        self.settings.save()
        self.build()

    def about(self) -> None:
        licence = tr("Free software released under the MIT License, without any warranty.")
        messagebox.showinfo(
            tr("About"),
            (
                f"{APP_NAME} {__version__}\n{COPYRIGHT}\n\n{licence}\n{REPOSITORY}\n\n"
                "Information courtesy of IMDb (https://www.imdb.com). Used with permission.\n"
                "TV movie lists: Wikipedia (CC BY-SA). Studios: Wikidata (CC0)."
            ),
        )

    def _quit(self) -> None:
        if self.runner.busy:
            if not messagebox.askyesno(tr("Quit"), tr("A step is running. Interrupt it and quit?")):
                return
            self.runner.process.terminate()
        self.settings.save()
        self.root.destroy()

    # -- what the panels ask for -------------------------------------------------

    def warn(self, message: str) -> None:
        messagebox.showwarning(tr("To fix before running"), message)

    def csv_path(self, must_exist: bool = True, quiet: bool = False) -> Path | None:
        """The inventory of the field at the top, or None (after a warning, unless quiet)."""
        text = self.settings.csv.get().strip()
        if not text:
            if not quiet:
                self.warn(tr("Enter the inventory CSV (field at the top)."))
            return None
        path = Path(text)
        if must_exist and not path.is_file():
            if not quiet:
                self.warn(
                    tr("The inventory CSV does not exist yet:\n{path}\n\nRun step 1 (Inventory) first.", path=path)
                )
            return None
        return path

    def library_path(self) -> Path | None:
        text = self.settings.library.get().strip()
        if not text or not Path(text).is_dir():
            self.warn(tr("Enter the films folder (field at the top): it must exist."))
            return None
        return Path(text)

    def confirm_apply(self, step: str, verb: str) -> bool:
        if step not in self.previews and not messagebox.askyesno(
            tr("No preview"), tr("You have not done a preview for this step yet.\nI would start there. Apply anyway?")
        ):
            return False
        return messagebox.askyesno(
            tr("Confirm"),
            tr("This operation will {verb} files on disk (a history lets you go back).\n\nContinue?", verb=verb),
        )

    # -- running a command ---------------------------------------------------------

    def run(
        self,
        step: str,
        arguments: list,
        tracker=None,
        preview: bool = False,
        after_success: Callable | None = None,
        on_rail: bool = True,
    ) -> None:
        """Run a command of the application in the background."""
        if self.runner.busy:
            return
        arguments = [str(argument) for argument in arguments]
        inventory = self.settings.csv.get().strip()
        folder = Path(inventory).parent if inventory else DATA_FOLDER
        echo = " ".join(f'"{a}"' if " " in a else a for a in arguments)
        self.console.write(f"\n> {echo}\n", "title")
        try:
            self.runner.start(arguments, folder if folder.is_dir() else DATA_FOLDER)
        except OSError as error:
            self.console.write(tr("Could not start: {error}", error=error) + "\n", "err")
            return
        self.job = Job(step, tracker, preview, after_success, on_rail)
        self._set_status("running")
        self._lock(True)
        self.progress.start()

    def _lock(self, busy: bool) -> None:
        for button in self.lockable:
            button.set_enabled(not busy)
        self.progress.stop_button.set_enabled(busy)

    def stop(self) -> None:
        if not self.runner.can_stop():
            return
        self.progress.stop_button.set_enabled(False)
        self.progress.show_status(tr("Stopping…"), "amber")
        self.console.write(tr("Stopping the running step...") + "\n", "warn")
        try:
            self.runner.stop()
        except OSError as error:
            self.progress.stop_button.set_enabled(True)
            message = tr("Could not stop: {error}", error=error)
            self.progress.show_status(message, "red")
            self.console.write(message + "\n", "err")

    def _on_line(self, line: str) -> None:
        self.progress.output(line)
        tracker = self.job.tracker
        if not line.startswith("PROGRESS ") and not (tracker and tracker.hides(line)):
            self.console.write(line + "\n", Console.tag_of(line))
            if not line.strip():
                return
        if tracker and (update := tracker.feed(line)):
            self.progress.show(update)

    def _on_tick(self) -> None:
        self.progress.tick(getattr(self.job.tracker, "estimate", 0.0))

    def _on_exit(self, code: int) -> None:
        job, seconds = self.job, self.progress.seconds()
        duration = f"{seconds // 60} min {seconds % 60:02d} s" if seconds >= 60 else f"{seconds} s"
        if self.runner.interrupted:
            self._set_status("error")
            self.progress.finish(tr("Interrupted after {duration}.", duration=duration), "amber", False)
            self.console.write(tr("— interrupted after {duration} —", duration=duration) + "\n", "warn")
        elif code == 0:
            self._set_status("preview" if job.preview else "ok")
            if job.preview:
                self.previews.add(job.step)
                message = tr("Preview finished in {duration}: nothing was modified.", duration=duration)
            else:
                message = tr("Finished in {duration}.", duration=duration)
            self.progress.finish(message, "amber" if job.preview else "green", True)
            self.console.write(tr("— finished in {duration} —", duration=duration) + "\n", "ok")
            if job.after_success:
                job.after_success()
        else:
            self._set_status("error")
            message = tr("Failed (code {code}) after {duration}. Read the console.", code=code, duration=duration)
            self.progress.finish(message, "red", False)
            self.console.write(tr("— failed (code {code}) —", code=code) + "\n", "err")
        self._lock(self.runner.busy)  # after_success may have started another command
        self.settings.save()
        self.refresh_stats()
        self.panels["undo"].refresh()


def run() -> None:
    root = tk.Tk()
    Application(root)
    root.mainloop()
