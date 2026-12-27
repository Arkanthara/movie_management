# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""One panel per step: what it shows and what its buttons do. "Organize" is in organize.py."""

import shutil
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from film_library.core.imdb import datasets_state
from film_library.core.inventory import read_csv
from film_library.gui.i18n import tr
from film_library.gui.progress import CountTracker, DownloadTracker, ImdbTracker
from film_library.gui.session import DATA_FOLDER, TITLE_LANGUAGES
from film_library.gui.theme import C
from film_library.gui.widgets import (
    NeonButton,
    NeonCheck,
    add_scrollbar,
    csv_types,
    frame,
    label,
    listbox,
    open_in_system,
)

DUPLICATES_FOLDER = "_Duplicates"
DATASETS_MAX_AGE = 30  # days: older datasets are downloaded again by the "Download" button
HISTORY_PATTERNS = [  # the first pattern that recognises a file wins
    ("rename_history_*.csv", "Renaming"),
    ("classification_history_*.csv", "Organizing"),
    ("duplicates_history_*.csv", "Duplicates restore"),
    ("undo_history_*.csv", "Undo"),
    ("duplicates_to_sort.csv", "Duplicates gather"),
]


class Panel(tk.Frame):
    """A step: its entry in the left column, a title, an explanation, then its own widgets."""

    key = number = title = subtitle = heading = help = ""

    def __init__(self, parent, app):
        super().__init__(parent, bg=parent["bg"])
        self.app, self.settings = app, app.settings
        label(self, tr(self.heading), "mauve", "title", anchor="w").pack(anchor="w")
        self.description = label(self, tr(self.help), "muted", justify="left", anchor="w", wraplength=700)
        self.description.pack(anchor="w", pady=(2, 8))
        self.build()

    def build(self) -> None:
        raise NotImplementedError

    def refresh(self) -> None:
        """Update what depends on files on disk."""

    def action(self, parent, text: str, command, color: str = "mauve") -> NeonButton:
        """A button greyed out while a command runs."""
        button = NeonButton(parent, tr(text), command, color)
        self.app.lockable.append(button)
        button.set_enabled(not self.app.runner.busy)
        return button

    def buttons(self, *buttons: tuple, title: str = "") -> None:
        """A row of actions given as (text, command, color)."""
        if title:
            label(self, tr(title), font="bold").pack(anchor="w", pady=(8, 3))
        row = frame(self)
        row.pack(anchor="w", pady=(4, 0))
        for text, command, color in buttons:
            self.action(row, text, command, color).pack(side="left", padx=(0, 10))

    def check(self, text: str, variable: tk.BooleanVar, help_text: str = "") -> None:
        help_text = tr(help_text) if help_text else ""
        NeonCheck(self, tr(text), variable, help_text).pack(anchor="w", pady=(0, 4))


class InventoryPanel(Panel):
    key, number, title, subtitle = "inventory", "1", "Inventory", "List or update the files"
    heading = "1 · Inventory"
    help = (
        "Scans the films folder (sub-folders included) and notes, for each video, the embedded audio languages and "
        "subtitles (with ffprobe). Only films are listed. If the CSV already exists it is UPDATED without losing "
        "your work: films you deleted are removed, new ones are added (only they are analysed), and a film you "
        "moved by hand keeps its IMDb ID."
    )

    def build(self) -> None:
        self.buttons(
            ("CREATE / UPDATE THE INVENTORY", self.create, "mauve"),
            ("CLEAN THE CSV (KEEP ONLY FILMS)", self.clean, "green"),
            ("REBUILD FROM SCRATCH…", lambda: self.create(rebuild=True), "muted"),
        )

    def create(self, rebuild: bool = False) -> None:
        library, csv = self.app.library_path(), self.app.csv_path(must_exist=False)
        if not library or not csv:
            return
        arguments = ["inventory", library, "-o", csv]
        if csv.exists():
            if rebuild and not messagebox.askyesno(
                tr("Rebuild everything?"),
                tr(
                    "The existing CSV will be replaced: the IMDb IDs, fixes and studios already found will be LOST.\n\n"
                    'To keep your work, use "Create / update the inventory" instead.\n\nRebuild anyway?'
                ),
            ):
                return
            arguments.append("--overwrite" if rebuild else "--update")
        if (rebuild or not csv.exists()) and shutil.which("ffprobe") is None:
            self.app.warn(tr("ffprobe was not found. Install FFmpeg (see the README) then try again."))
            return
        self.app.run(self.key, arguments, CountTracker(tr("Analysing files")), after_success=self.app.refresh_stats)

    def clean(self) -> None:
        if csv := self.app.csv_path():
            self.app.run(self.key, ["inventory", "--clean", "-o", csv], after_success=self.app.refresh_stats)


class ImdbPanel(Panel):
    key, number, title, subtitle = "imdb", "2", "IMDb ID", "Identify each film"
    heading = "2 · Find the IMDb IDs"
    help = (
        "Links each film to its IMDb ID, French and English titles, year, genres, rating and studio. Doubtful cases "
        'are marked "to check": open the CSV, fix imdb_id (or write "ok" in imdb_status), save, close Excel, then '
        "run this step again. Reading title.akas takes several minutes: that is normal."
    )

    def build(self) -> None:
        line = frame(self)
        line.pack(anchor="w", pady=(0, 8))
        label(line, tr("IMDb datasets:"), font="bold").pack(side="left")
        self.datasets = label(line, color="muted")
        self.datasets.pack(side="left", padx=10)
        self.action(line, "DOWNLOAD / UPDATE", self.download, "green").pack(side="left")
        self.check(
            'Search again the films "to check" that I did not touch',
            self.settings.retry,
            "Use it after fixing a file name.",
        )
        self.check(
            "Look up the production company (Wikidata, needs Internet)",
            self.settings.studio,
            "Asked once per film then kept in studios_cache.json. "
            "To enter one by hand: local_studios.csv (imdb_id;studio).",
        )
        self.buttons(("RUN THE SEARCH", self.search, "mauve"), ("OPEN THE CSV (manual check)", self.open_csv, "pink"))

    def _folder(self) -> Path:
        return Path(self.settings.imdb.get().strip() or ".")

    def refresh(self) -> None:
        state = datasets_state(self._folder())
        if missing := [name.removeprefix("title.") for name, info in state.items() if info is None]:
            self.datasets.config(text=tr("missing: {names}", names=", ".join(missing)), fg=C["amber"])
        else:
            age = max(info[0] for info in state.values())
            text = tr("{count} files present (oldest: {days} day(s))", count=len(state), days=f"{age:.0f}")
            self.datasets.config(text=text, fg=C["green"])

    def download(self) -> None:
        folder = self.settings.imdb.get().strip()
        if not folder:
            self.app.warn(tr('Enter the folder where the IMDb datasets are saved (field "IMDb datasets folder").'))
            return
        if not messagebox.askyesno(
            tr("Download the IMDb datasets"),
            tr(
                "Missing files, or files older than {days} days, will be downloaded from datasets.imdbws.com "
                "(up to about 1 GB) into:\n{folder}\n\nContinue?",
                days=DATASETS_MAX_AGE,
                folder=folder,
            ),
        ):
            return
        arguments = ["download-imdb", folder, "--max-age", DATASETS_MAX_AGE]
        self.app.run(self.key, arguments, DownloadTracker(), after_success=self.refresh, on_rail=False)

    def search(self) -> None:
        if not (csv := self.app.csv_path()):
            return
        folder = self._folder()
        if any(state is None for state in datasets_state(folder).values()):
            if messagebox.askyesno(
                tr("IMDb datasets missing"),
                tr("The IMDb files are not (all) in:\n{folder}\n\nDownload them now (about 1 GB)?", folder=folder),
            ):
                self.download()
            return
        arguments = ["identify", csv, "--imdb-dir", folder]
        if self.settings.retry.get():
            arguments.append("--retry")
        if not self.settings.studio.get():
            arguments.append("--no-studio")
        tracker = ImdbTracker(Path(self.settings.imdb.get()))
        self.app.run(self.key, arguments, tracker, after_success=self.app.refresh_stats)

    def open_csv(self) -> None:
        if csv := self.app.csv_path():
            open_in_system(csv)


class RenamePanel(Panel):
    key, number, title, subtitle = "rename", "3", "Rename", "Apply the standard name"
    heading = "3 · Rename the films"
    help = (
        "Choose which IMDb titles to include and their order. This applies to every film, regardless of its audio "
        "tracks. Titles unavailable in IMDb are skipped."
    )

    def build(self) -> None:
        options = frame(self)
        options.pack(fill="x", pady=(10, 4))
        label(options, tr("Title languages"), font="bold").pack(anchor="w")
        choices = frame(options)
        choices.pack(anchor="w", pady=(3, 5))
        self.available = self._language_list(choices)
        self._side_buttons(choices, ("ADD →", self.add, "mauve"), ("← REMOVE", self.remove, "pink"))
        self.selected = self._language_list(choices)
        self._side_buttons(choices, ("UP", lambda: self.move(-1), "mauve"), ("DOWN", lambda: self.move(1), "mauve"))
        NeonCheck(options, tr("Include year"), self.settings.rename_year).pack(anchor="w")
        self.buttons(("PREVIEW", lambda: self.rename(False), "mauve"), ("APPLY", lambda: self.rename(True), "pink"))
        self._show_languages()

    @staticmethod
    def _language_list(parent) -> tk.Listbox:
        box = listbox(parent, "bg", "ui", selectmode="browse", height=5, width=20)
        box.pack(side="left")
        return box

    @staticmethod
    def _side_buttons(parent, *buttons: tuple) -> None:
        column = frame(parent)
        column.pack(side="left", padx=8)
        for text, command, color in buttons:
            NeonButton(column, tr(text), command, color, font="ui").pack(pady=3)

    def _show_languages(self) -> None:
        chosen = self.settings.title_languages
        self.unused = [code for code in TITLE_LANGUAGES if code not in chosen]
        for box, codes in ((self.available, self.unused), (self.selected, chosen)):
            box.delete(0, "end")
            box.insert("end", *[f"{TITLE_LANGUAGES[code]} ({code})" for code in codes])

    def _changed(self, select=None) -> None:
        self._show_languages()
        if select is not None:
            self.selected.selection_set(select)
        self.settings.save()

    def add(self) -> None:
        if selection := self.available.curselection():
            self.settings.title_languages.append(self.unused[selection[0]])
            self._changed(select="end")

    def remove(self) -> None:
        if selection := self.selected.curselection():
            del self.settings.title_languages[selection[0]]
            self._changed()

    def move(self, step: int) -> None:
        languages = self.settings.title_languages
        if not (selection := self.selected.curselection()):
            return
        index, target = selection[0], selection[0] + step
        if 0 <= target < len(languages):
            languages[index], languages[target] = languages[target], languages[index]
            self._changed(select=target)

    def rename(self, apply: bool) -> None:
        if not (csv := self.app.csv_path()):
            return
        if not self.settings.title_languages:
            self.app.warn(tr("Choose at least one title language."))
            return
        imdb = self.settings.imdb.get().strip() or DATA_FOLDER / "imdb"
        languages = ",".join(self.settings.title_languages)
        arguments = ["rename", csv, "--title-languages", languages, "--imdb-dir", imdb]
        if not self.settings.rename_year.get():
            arguments.append("--no-year")
        if apply:
            if not self.app.confirm_apply(self.key, tr("rename")):
                return
            arguments.append("--apply")
        self.app.run(self.key, arguments, preview=not apply)


class DuplicatesPanel(Panel):
    key, number, title, subtitle = "duplicates", "4", "Duplicates", "Sort the extra copies"
    heading = "4 · Sort the duplicates"
    help = (
        "Two files are duplicates when they have the same IMDb ID (languages and subtitles do not matter). Three "
        "moves: gather the copies in _Duplicates, delete by hand the ones you no longer want, then put the kept "
        "versions back in place."
    )

    def build(self) -> None:
        self.buttons(
            ("PREVIEW", lambda: self.sort("gather", False), "mauve"),
            ("GATHER", lambda: self.sort("gather", True), "pink"),
            title="1 · Gather the duplicates",
        )
        self.buttons(
            ("OPEN THE _Duplicates FOLDER", self.open_folder, "green"), title="2 · You delete the extra versions"
        )
        self.buttons(
            ("PREVIEW", lambda: self.sort("restore", False), "mauve"),
            ("RESTORE", lambda: self.sort("restore", True), "pink"),
            title="3 · Put the kept versions back",
        )
        frame(self, height=6).pack()
        self.check(
            "Put back under the original name (without renaming to the standard format)", self.settings.keep_names
        )
        self.check("When gathering: remove the original folders left empty", self.settings.remove_empty)

    def sort(self, command: str, apply: bool) -> None:
        if not (csv := self.app.csv_path()):
            return
        arguments = ["duplicates", command, csv]
        if command == "gather":
            if not (library := self.app.library_path()):
                return
            arguments += ["--root", library]
            if self.settings.remove_empty.get():
                arguments.append("--remove-empty-folders")
        elif self.settings.keep_names.get():
            arguments.append("--keep-names")
        if apply:
            if not self.app.confirm_apply(self.key, tr("move") if command == "gather" else tr("put back")):
                return
            arguments.append("--apply")
        self.app.run(self.key, arguments, preview=not apply)

    def open_folder(self) -> None:
        if not (library := self.app.library_path()):
            return
        folder = library / DUPLICATES_FOLDER
        if folder.is_dir():
            open_in_system(folder)
        else:
            self.app.warn(
                tr('The folder {folder} does not exist yet.\nRun "Gather" first (with apply).', folder=folder)
            )


class UndoPanel(Panel):
    key, number, title, subtitle = "undo", "↩", "Go back", "Undo an operation"
    heading = "↩ Go back"
    help = (
        "Undoes a rename, an organization or a duplicates sort from its history CSV: every file goes back to its "
        "old place and the inventory is updated. Histories are those of the folder of the inventory CSV. An undo "
        "writes its own history, so it can be undone too."
    )

    def build(self) -> None:
        self.histories: list[Path] = []  # the files listed, newest first
        area = frame(self)
        area.pack(fill="x")
        self.list = listbox(
            area,
            "panel2",
            height=5,
            selectforeground=C["bg"],
            highlightthickness=1,
            highlightbackground=C["line"],
            highlightcolor=C["mauve"],
            bd=0,
        )
        add_scrollbar(self.list, fill="x", expand=True)
        frame(self, height=6).pack()
        self.check("Remove the folders left empty after the undo", self.settings.remove_empty)
        self.buttons(
            ("UNDO PREVIEW", lambda: self.undo(False), "mauve"),
            ("UNDO THIS OPERATION", lambda: self.undo(True), "pink"),
            ("REFRESH", self.refresh, "green"),
            ("OTHER FILE…", self.choose, "muted"),
        )

    def refresh(self) -> None:
        csv = self.settings.csv.get().strip()
        folder = Path(csv).parent if csv else None
        found = {}  # file -> what it is
        if folder and folder.is_dir():
            for pattern, kind in HISTORY_PATTERNS:
                for file in folder.glob(pattern):
                    found.setdefault(file, kind)
        for file in self.app.chosen_histories:
            if file.is_file():
                found.setdefault(file, "Chosen file")
        self.histories = sorted(found, key=lambda file: file.stat().st_mtime, reverse=True)
        self.list.delete(0, "end")
        for file in self.histories:
            try:
                count = tr("{count} line(s)", count=len(read_csv(file)[1]))
            except Exception:
                count = tr("unreadable")
            date = time.strftime("%Y-%m-%d %H:%M", time.localtime(file.stat().st_mtime))
            self.list.insert("end", f"{date}   {tr(found[file]):<22} {count:<14} {file.name}")
        if self.histories:
            self.list.selection_set(0)
        else:
            self.list.insert("end", tr("No history found next to the inventory CSV."))

    def choose(self) -> None:
        if choice := filedialog.askopenfilename(title=tr("History file"), filetypes=csv_types()):
            file = Path(choice)
            self.app.chosen_histories.add(file)
            self.refresh()
            if file in self.histories:
                self.list.selection_clear(0, "end")
                self.list.selection_set(self.histories.index(file))

    def undo(self, apply: bool) -> None:
        if not (csv := self.app.csv_path()):
            return
        selection = self.list.curselection()
        if not self.histories or not selection:
            self.app.warn(tr("First choose a history in the list."))
            return
        arguments = ["undo", self.histories[selection[0]], "--inventory", csv]
        if library := self.settings.library.get().strip():
            arguments += ["--library", library]
        if self.settings.remove_empty.get():
            arguments.append("--remove-empty-folders")
        if apply:
            if not self.app.confirm_apply(self.key, tr("put back to their old place")):
                return
            arguments.append("--apply")
        self.app.run(self.key, arguments, preview=not apply)
