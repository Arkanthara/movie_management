#!/usr/bin/env python3
"""Graphical interface (dark pastel theme) for the film library tools.

Start it with:
    python gui.py          (Windows: double-click Launch_GUI.bat)

This file must stay in the same folder as the other scripts. Nothing to install: tkinter ships with
Python. Each step starts the matching script in the background; its output is shown in the console of the
window, with a progress bar. The choice windows are in gui_dialogs.py, the widgets in gui_widgets.py.
The interface is in English; the "Français" selector (top right) switches it to French (texts in i18n_fr.py).

Interface settings are kept in gui_settings.json; the classification settings (studios, categories...) in
classification.json next to the inventory CSV (see classification.py).
"""

import json
import importlib
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

SCRIPTS_FOLDER = Path(__file__).resolve().parent
FROZEN = bool(getattr(sys, "frozen", False))
if sys.platform == "win32":
    APP_DATA_FOLDER = Path(os.environ.get("APPDATA", Path.home() / ".config")) / "FilmLibrary"
else:
    APP_DATA_FOLDER = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "film-library"
APP_DATA_FOLDER.mkdir(parents=True, exist_ok=True)
TOOL_NAMES = {
    "build_inventory", "find_imdb_ids", "rename_films", "manage_duplicates", "classify",
    "undo_history", "download_imdb", "tv_lists", "tv_lookup",
}
sys.path.insert(0, str(SCRIPTS_FOLDER))
try:
    from classification import (
        CONFIG_NAME, ConfigError, Rules, load_choices, load_config, make_plan, save_choices, save_config, statistics,
        sync_classics,
    )
    from common import find_duplicates, is_film_row, read_csv, status_usable, tsv_uncompressed_size, write_csv
    from gui_dialogs import AmbiguousDialog, CategoriesDialog, GroupEditDialog, GroupsDialog, SmallSeriesDialog
    from gui_widgets import C, NeonButton, NeonCheck, ChoiceGroup, PathField, ProgressBar, TextField, blend, open_in_system, python_executable, style_ttk
    from tv_lists import SOURCES, TvList, list_path, load_lists
    from tv_lookup import CACHE_NAME as SITES_CACHE, candidates, pending
    from i18n import LANGUAGES, get_language, set_language, tr
    from imdb_data import datasets_state
except ImportError as error:
    print(f"Error: program file not found ({error}). Keep all the scripts in the same folder.")
    raise SystemExit(1)

SETTINGS_FILE = APP_DATA_FOLDER / "gui_settings.json" if FROZEN else SCRIPTS_FOLDER / "gui_settings.json"
DUPLICATES_FOLDER = "_Duplicates"
DATASETS_MAX_AGE = 30  # days: older datasets are downloaded again by the "Download" button
ELAPSED_REFRESH_INTERVAL_MS = 1_000
TIMER_REFRESH_INTERVAL_MS = 5_000
TITLE_LANGUAGES = [("fr", "French"), ("en", "English"), ("de", "German"), ("es", "Spanish"), ("it", "Italian"), ("pt", "Portuguese"), ("ja", "Japanese")]

STEPS = [  # (key, number, title, subtitle)
    ("inventory", "1", "Inventory", "List or update the files"),
    ("imdb", "2", "IMDb ID", "Identify each film"),
    ("rename", "3", "Rename", "Apply the standard name"),
    ("duplicates", "4", "Duplicates", "Sort the extra copies"),
    ("organize", "5", "Organize", "By studio, genre or TV movie"),
    ("undo", "↩", "Go back", "Undo an operation"),
]
HISTORY_PATTERNS = [  # the first pattern that recognises a file wins
    ("rename_history_*.csv", "Renaming"), ("classification_history_*.csv", "Organizing"), ("duplicates_history_*.csv", "Duplicates restore"),
    ("undo_history_*.csv", "Undo"), ("duplicates_to_sort.csv", "Duplicates gather"),
]
STATUS_COLOR = {"idle": "muted", "running": "mauve", "ok": "green", "preview": "amber", "error": "red"}


class Application:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Film Library")
        root.configure(bg=C["bg"])
        root.geometry("1240x1010")
        root.minsize(1020, 700)
        try:  # sharp rendering on high-density Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass

        families = set(tkfont.families())
        ui = next((f for f in ("Bahnschrift", "Segoe UI", "Ubuntu", "Helvetica Neue", "DejaVu Sans") if f in families), "TkDefaultFont")
        mono = next((f for f in ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono") if f in families), "TkFixedFont")
        self.f_ui = tkfont.Font(family=ui, size=10)
        self.f_bold = tkfont.Font(family=ui, size=10, weight="bold")
        self.f_title = tkfont.Font(family=ui, size=16, weight="bold")
        self.f_big = tkfont.Font(family=ui, size=24, weight="bold")
        self.f_logo = tkfont.Font(family=ui, size=22, weight="bold")
        self.f_mono = tkfont.Font(family=mono, size=10)
        style_ttk(root)

        # Interface settings (folders, options) and variables that outlive a rebuild of the window.
        settings = self._load_settings()
        set_language(settings.get("language", "en"))
        self.v_language = tk.StringVar(value=get_language())
        self.v_library = tk.StringVar(value=settings.get("library", ""))
        default_data_folder = APP_DATA_FOLDER if FROZEN else SCRIPTS_FOLDER
        self.v_csv = tk.StringVar(value=settings.get("csv", str(default_data_folder / "films.csv")))
        self.v_imdb = tk.StringVar(value=settings.get("imdb", str(default_data_folder / "imdb")))
        self.v_classification_source = tk.StringVar(value=settings.get("classification_source", ""))
        saved_languages = settings.get("title_languages", ["fr", "en"])
        self.title_language_codes = [code for code, _ in TITLE_LANGUAGES if code in saved_languages]
        self.v_rename_year = tk.BooleanVar(value=settings.get("rename_year", True))
        self.v_destination = tk.StringVar(value=settings.get("destination", ""))
        self.v_retry = tk.BooleanVar(value=settings.get("retry", False))
        self.v_studio = tk.BooleanVar(value=settings.get("studio", True))
        self.v_keep_names = tk.BooleanVar(value=settings.get("keep_names", False))
        self.v_remove_empty = tk.BooleanVar(value=settings.get("remove_empty", False))
        self.small_series_limit = int(settings.get("small_series_limit", 5))
        self.statuses = {key: settings.get("statuses", {}).get(key, "idle") for key, *_ in STEPS}
        self.histories: list[Path] = []
        self.skip_lists_prompt = False

        # Classification settings: `self.config` is the content of classification.json.
        self.config: dict = {}
        self.config_editable = True   # False if classification.json is unreadable: it is not overwritten
        self.bindings: list[tuple[tk.Variable, tuple]] = []
        self._loading = False
        self.v_mode, self.v_by_studio, self.v_by_genre, self.v_tv_separate = tk.StringVar(), tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self.v_tv_folder, self.v_tv_other = tk.StringVar(), tk.StringVar()
        self._bind(self.v_mode, "mode")
        self._bind(self.v_by_studio, "by_studio")
        self._bind(self.v_by_genre, "by_genre")
        self._bind(self.v_tv_separate, "tv_movies", "separate")
        self._bind(self.v_tv_folder, "tv_movies", "folder")
        self._bind(self.v_tv_other, "tv_movies", "other_folder")

        # Running a script in the background.
        self.queue: queue.Queue = queue.Queue()
        self.process: subprocess.Popen | None = None
        self.interrupted = False
        self.running_step = ""
        self.update_rail = True
        self.is_preview = False
        self.started = 0.0
        self.last_output_at = 0.0
        self.last_output_text = ""
        self.previews: set[str] = set()
        self.tracker = None
        self.tracker_state: dict = {}
        self.action_buttons: list[NeonButton] = []
        self.selected_step = "inventory"
        self.after_success = None

        self.v_language.trace_add("write", lambda *_: self._switch_language())
        self.v_csv.trace_add("write", lambda *_: self.root.after(400, self._csv_changed))
        self.v_imdb.trace_add("write", lambda *_: self.root.after(400, self._refresh_datasets_state))
        self.v_classification_source.trace_add("write", lambda *_: self.root.after(400, self._scope_changed))
        self.build()
        self._pump()
        self._pulse(True)
        root.protocol("WM_DELETE_WINDOW", self._quit)

    # ---------------------------------------------------------------- interface settings
    def _load_settings(self) -> dict:
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_settings(self) -> None:
        data = {
            "language": get_language(), "library": self.v_library.get(), "csv": self.v_csv.get(), "imdb": self.v_imdb.get(),
            "classification_source": self.v_classification_source.get(),
            "destination": self.v_destination.get(), "retry": self.v_retry.get(),
            "title_languages": self.title_language_codes, "rename_year": self.v_rename_year.get(),
            "studio": self.v_studio.get(), "keep_names": self.v_keep_names.get(), "remove_empty": self.v_remove_empty.get(),
            "small_series_limit": self.small_series_limit,
            "statuses": {k: ("idle" if s in ("running", "error") else s) for k, s in self.statuses.items()},
        }
        try:
            SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _quit(self) -> None:
        if self.process and not messagebox.askyesno(tr("Quit"), tr("A step is running. Interrupt it and quit?")):
            return
        if self.process:
            self.process.terminate()
        self._save_settings()
        self.root.destroy()

    def _switch_language(self) -> None:
        if self.process:
            messagebox.showwarning(tr("Language"), tr("Wait for the running step to finish before changing the language."))
            self.v_language.set(get_language())
            return
        set_language(self.v_language.get())
        self._save_settings()
        self.build()

    # ---------------------------------------------------------------- building the window
    def build(self) -> None:
        """(Re)build the whole window. Called at start and when the language changes (the variables are kept)."""
        for child in self.root.winfo_children():
            child.destroy()
        self.action_buttons = []
        self._build_header()
        self._build_settings()
        self._build_body()
        self.load_config()
        self.select_step(self.selected_step)
        self.refresh_stats()
        self._refresh_datasets_state()
        self._refresh_lists_state()

    def _build_header(self) -> None:
        bar = tk.Frame(self.root, bg=C["bg"])
        bar.pack(fill="x", padx=18, pady=(10, 0))
        canvas = tk.Canvas(bar, height=62, bg=C["bg"], highlightthickness=0)
        canvas.pack(side="left", fill="x", expand=True)
        canvas.create_text(21, 26, text="FILM LIBRARY", anchor="w", font=self.f_logo, fill=blend(C["mauve"], C["bg"], 0.7))
        canvas.create_text(18, 23, text="FILM LIBRARY", anchor="w", font=self.f_logo, fill=C["pink"])
        canvas.create_text(270, 30, anchor="w", font=self.f_ui, fill=C["muted"], text=tr("inventory  >  IMDb  >  renaming  >  duplicates  >  organizing"))

        def draw_line(_e=None):
            canvas.delete("line")
            width = canvas.winfo_width()
            for x in range(0, width, 6):
                canvas.create_rectangle(x, 56, x + 4, 58, fill=blend(C["mauve"], C["pink"], x / max(1, width)), outline="", tags="line")
        canvas.bind("<Configure>", draw_line)
        ChoiceGroup(bar, list(LANGUAGES.items()), self.v_language, self.f_ui, bg=C["bg"]).pack(side="right", anchor="n", pady=8)

    def _build_settings(self) -> None:
        frame = tk.Frame(self.root, bg=C["panel"], highlightthickness=1, highlightbackground=C["line"])
        frame.pack(fill="x", padx=18, pady=(8, 0))
        inner = tk.Frame(frame, bg=C["panel"])
        inner.pack(fill="x", padx=12, pady=8)
        inner.columnconfigure(0, weight=1)
        inner.columnconfigure(1, weight=1)
        fields = [(tr("Films folder"), self.v_library, "folder"), (tr("Inventory CSV"), self.v_csv, "csv_output"), (tr("IMDb datasets folder"), self.v_imdb, "folder")]
        for index, (label, variable, kind) in enumerate(fields):
            PathField(inner, label, variable, kind, self.f_ui).grid(row=index // 2, column=index % 2, sticky="ew", padx=(0, 14) if index % 2 == 0 else 0, pady=3)

    def _build_body(self) -> None:
        body = tk.Frame(self.root, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=18, pady=10)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        rail = tk.Frame(body, bg=C["panel"], width=262, highlightthickness=1, highlightbackground=C["line"])
        rail.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        rail.grid_propagate(False)
        tk.Label(rail, text=tr("STEPS"), bg=C["panel"], fg=C["muted"], font=self.f_bold).pack(anchor="w", padx=14, pady=(12, 6))
        self.rail_items: dict[str, dict] = {}
        for key, number, title, subtitle in STEPS:
            self._rail_item(rail, key, number, tr(title), tr(subtitle))
        legend = tk.Frame(rail, bg=C["panel"])
        legend.pack(side="bottom", fill="x", padx=14, pady=12)
        for text, color in ((tr("to do"), "muted"), (tr("running"), "mauve"), (tr("done"), "green"), (tr("preview done"), "amber"), (tr("error"), "red")):
            line = tk.Frame(legend, bg=C["panel"])
            line.pack(anchor="w")
            tk.Label(line, text="●", fg=C[color], bg=C["panel"], font=self.f_ui).pack(side="left")
            tk.Label(line, text=" " + text, fg=C["muted"], bg=C["panel"], font=self.f_ui).pack(side="left")

        right = tk.Frame(body, bg=C["bg"])
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1, minsize=200)
        right.rowconfigure(3, weight=2, minsize=160)

        tiles = tk.Frame(right, bg=C["bg"])
        tiles.grid(row=0, column=0, sticky="ew")
        self.tiles: dict[str, tk.Label] = {}
        self.tile_captions: dict[str, tk.Label] = {}
        for index, (key, caption, color) in enumerate([
            ("films", tr("films"), "mauve"), ("sure", tr("sure IDs"), "green"), ("check", tr("to check"), "amber"),
            ("unsearched", tr("not searched"), "muted"), ("duplicates", tr("duplicate films"), "pink"), ("organized", tr("organized films"), "mauve"),
        ]):
            tiles.columnconfigure(index, weight=1, uniform="tile")
            tile = tk.Frame(tiles, bg=C["panel"], highlightthickness=1, highlightbackground=C["line"])
            tile.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 8, 0))
            number = tk.Label(tile, text="-", bg=C["panel"], fg=C[color], font=self.f_big)
            number.pack(anchor="w", padx=12, pady=(6, 0))
            label = tk.Label(tile, text=caption, bg=C["panel"], fg=C["muted"], font=self.f_ui)
            label.pack(anchor="w", padx=12, pady=(0, 8))
            self.tiles[key], self.tile_captions[key] = number, label

        self.panel_area = tk.Frame(right, bg=C["panel"], highlightthickness=1, highlightbackground=C["line"])
        self.panel_area.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self.panel_area.columnconfigure(0, weight=1)
        self.panel_area.rowconfigure(0, weight=1)
        self.panel_canvas = tk.Canvas(self.panel_area, bg=C["panel"], highlightthickness=0, borderwidth=0)
        self.panel_canvas.grid(row=0, column=0, sticky="nsew")
        panel_scroll = ttk.Scrollbar(self.panel_area, orient="vertical", command=self.panel_canvas.yview)
        panel_scroll.grid(row=0, column=1, sticky="ns")
        self.panel_canvas.configure(yscrollcommand=panel_scroll.set)
        self.panel_container = tk.Frame(self.panel_canvas, bg=C["panel"])
        self.panel_container.columnconfigure(0, weight=1)
        self.panel_window = self.panel_canvas.create_window((0, 0), window=self.panel_container, anchor="nw")
        self.panel_container.bind("<Configure>", lambda _e: self.panel_canvas.configure(scrollregion=self.panel_canvas.bbox("all")))

        def resize_panel(event):
            self.panel_canvas.itemconfigure(self.panel_window, width=event.width)
            for description in self.descriptions:
                description.config(wraplength=max(300, event.width - 60))
        self.panel_canvas.bind("<Configure>", resize_panel)

        def panel_wheel(event):
            self.panel_canvas.yview_scroll(-int(event.delta / 120), "units")
        self.panel_canvas.bind("<Enter>", lambda _e: self.panel_canvas.bind_all("<MouseWheel>", panel_wheel))
        self.panel_canvas.bind("<Leave>", lambda _e: self.panel_canvas.unbind_all("<MouseWheel>"))

        self.panels: dict[str, tk.Frame] = {}
        self.descriptions: list[tk.Label] = []
        builders = {"inventory": self._panel_inventory, "imdb": self._panel_imdb, "rename": self._panel_rename,
                    "duplicates": self._panel_duplicates, "organize": self._panel_organize, "undo": self._panel_undo}
        for key, *_ in STEPS:
            frame = tk.Frame(self.panel_container, bg=C["panel"])
            frame.grid(row=0, column=0, sticky="nsew", padx=16, pady=12)
            builders[key](frame)
            self.panels[key] = frame

        progress = tk.Frame(right, bg=C["bg"])
        progress.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        progress.columnconfigure(0, weight=1)
        self.l_status = tk.Label(progress, text=tr("Ready."), bg=C["bg"], fg=C["text"], font=self.f_bold, anchor="w")
        self.l_status.grid(row=0, column=0, sticky="w")
        timers = tk.Frame(progress, bg=C["bg"])
        timers.grid(row=0, column=1, sticky="e", padx=(8, 0))
        timer_values: list[tk.Label] = []
        for column, label in enumerate(("Time spent", "Time remaining")):
            timer = tk.Frame(timers, bg=C["panel"], highlightthickness=1, highlightbackground=C["line"])
            timer.grid(row=0, column=column, padx=(0, 4) if column == 0 else 0)
            tk.Label(timer, text=tr(label), width=14, bg=C["panel"], fg=C["muted"],
                     font=self.f_ui, anchor="center").pack(padx=8, pady=(4, 0))
            value = tk.Label(timer, text="--:--", width=8, bg=C["panel"], fg=C["text"],
                             font=self.f_bold, anchor="center")
            value.pack(padx=8, pady=(0, 4))
            timer_values.append(value)
        self.l_elapsed_time = timer_values[0]
        self.l_remaining_time = timer_values[1]
        self.bar = ProgressBar(progress)
        self.bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.b_stop = NeonButton(progress, "STOP", self.stop, C["red"], bg=C["bg"], font=self.f_bold)
        self.b_stop.config(pady=2)
        self.b_stop.grid(row=1, column=1, padx=(8, 0), pady=(4, 0))
        self.b_stop.set_enabled(bool(self.process))

        console_frame = tk.Frame(right, bg=C["console"], highlightthickness=1, highlightbackground=C["line"])
        console_frame.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        console_frame.columnconfigure(0, weight=1)
        console_frame.rowconfigure(0, weight=1)
        old = getattr(self, "console_text", "")
        self.console = tk.Text(console_frame, bg=C["console"], fg="#cfc9ff", font=self.f_mono, relief="flat", wrap="word", height=8, insertbackground=C["mauve"],
                               selectbackground=C["panel2"], padx=10, pady=8, state="disabled", highlightthickness=0)
        self.console.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(console_frame, orient="vertical", command=self.console.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.console.config(yscrollcommand=scroll.set)
        for name, color in (("err", C["red"]), ("warn", C["amber"]), ("ok", C["green"]), ("arrow", "#b7bdf8"), ("title", C["pink"]), ("muted", C["muted"])):
            self.console.tag_config(name, foreground=color)
        clear = NeonButton(console_frame, tr("clear"), self._clear_console, C["muted"], bg=C["console"], font=self.f_ui)
        clear.config(padx=8, pady=0)
        clear.place(relx=1.0, x=-26, y=4, anchor="ne")
        self._write(old or tr("Welcome. Fill in the 3 fields at the top, then follow the steps from top to bottom.") + "\n", "" if old else "muted")

    def _rail_item(self, rail, key, number, title, subtitle) -> None:
        frame = tk.Frame(rail, bg=C["panel"], cursor="hand2")
        frame.pack(fill="x", pady=1)
        stripe = tk.Frame(frame, bg=C["panel"], width=3)
        stripe.pack(side="left", fill="y")
        dot = tk.Label(frame, text="●", bg=C["panel"], fg=C["muted"], font=self.f_ui)
        dot.pack(side="left", padx=(10, 6))
        texts = tk.Frame(frame, bg=C["panel"])
        texts.pack(side="left", fill="x", pady=7)
        l_title = tk.Label(texts, text=f"{number}  {title}", bg=C["panel"], fg=C["text"], font=self.f_bold, anchor="w")
        l_title.pack(anchor="w")
        l_sub = tk.Label(texts, text=subtitle, bg=C["panel"], fg=C["muted"], font=self.f_ui, anchor="w")
        l_sub.pack(anchor="w")
        widgets = [frame, stripe, dot, texts, l_title, l_sub]
        for widget in widgets:
            widget.bind("<Button-1>", lambda _e, k=key: self.select_step(k))
        self.rail_items[key] = {"widgets": widgets, "stripe": stripe, "dot": dot}

    # ---------------------------------------------------------------- panels
    def _panel_header(self, frame, title, text) -> None:
        tk.Label(frame, text=title, bg=C["panel"], fg=C["mauve"], font=self.f_title, anchor="w").pack(anchor="w")
        description = tk.Label(frame, text=text, bg=C["panel"], fg=C["muted"], font=self.f_ui, justify="left", anchor="w", wraplength=700)
        description.pack(anchor="w", pady=(2, 8))
        self.descriptions.append(description)

    def _button_row(self, frame, buttons, title="", lockable=True) -> tk.Frame:
        """A row of buttons (text, color, command). Action buttons are greyed out while a script runs."""
        if title:
            tk.Label(frame, text=title, bg=C["panel"], fg=C["text"], font=self.f_bold).pack(anchor="w", pady=(8, 3))
        row = tk.Frame(frame, bg=C["panel"])
        row.pack(anchor="w", pady=(4, 0))
        for text, color, command in buttons:
            button = NeonButton(row, tr(text), command, color, font=self.f_bold)
            button.pack(side="left", padx=(0, 10))
            if lockable:
                self.action_buttons.append(button)
                button.set_enabled(not self.process)
        return row

    def _check(self, frame, text, variable, help_text="") -> NeonCheck:
        check = NeonCheck(frame, tr(text), variable, self.f_ui, tr(help_text) if help_text else "")
        check.pack(anchor="w", pady=(0, 4))
        return check

    def _panel_inventory(self, frame) -> None:
        self._panel_header(frame, tr("1 · Inventory"), tr(
            "Scans the films folder (sub-folders included) and notes, for each video, the embedded audio languages and subtitles (with ffprobe). "
            "Only films are listed. If the CSV already exists it is UPDATED without losing your work: films you deleted are removed, new ones are added "
            "(only they are analysed), and a film you moved by hand keeps its IMDb ID."))
        self._button_row(frame, [("CREATE / UPDATE THE INVENTORY", C["mauve"], self.act_inventory), ("CLEAN THE CSV (KEEP ONLY FILMS)", C["green"], self.act_clean_csv),
                                 ("REBUILD FROM SCRATCH…", C["muted"], lambda: self.act_inventory(rebuild=True))])

    def _panel_imdb(self, frame) -> None:
        self._panel_header(frame, tr("2 · Find the IMDb IDs"), tr(
            "Links each film to its IMDb ID, French and English titles, year, genres, rating and studio. Doubtful cases are marked \"to check\": open the CSV, "
            "fix imdb_id (or write \"ok\" in imdb_status), save, close Excel, then run this step again. Reading title.akas takes several minutes: that is normal."))
        line = tk.Frame(frame, bg=C["panel"])
        line.pack(anchor="w", pady=(0, 8))
        tk.Label(line, text=tr("IMDb datasets:"), bg=C["panel"], fg=C["text"], font=self.f_bold).pack(side="left")
        self.l_datasets = tk.Label(line, text="", bg=C["panel"], fg=C["muted"], font=self.f_ui)
        self.l_datasets.pack(side="left", padx=10)
        button = NeonButton(line, tr("DOWNLOAD / UPDATE"), self.act_download_datasets, C["green"], font=self.f_bold)
        button.pack(side="left")
        self.action_buttons.append(button)
        self._check(frame, "Search again the films \"to check\" that I did not touch", self.v_retry, "Use it after fixing a file name.")
        self._check(frame, "Look up the production company (Wikidata, needs Internet)", self.v_studio,
                    "Asked once per film then kept in studios_cache.json. To enter one by hand: local_studios.csv (imdb_id;studio).")
        self._button_row(frame, [("RUN THE SEARCH", C["mauve"], self.act_imdb), ("OPEN THE CSV (manual check)", C["pink"], self.act_open_csv)])

    def _panel_rename(self, frame) -> None:
        self._panel_header(frame, tr("3 · Rename the films"), tr(
            "Choose which IMDb titles to include and their order. This applies to every film, regardless of its audio tracks. Titles unavailable in IMDb are skipped."))
        options = tk.Frame(frame, bg=C["panel"])
        options.pack(fill="x", pady=(10, 4))
        tk.Label(options, text=tr("Title languages"), bg=C["panel"], fg=C["text"], font=self.f_bold).pack(anchor="w")
        choices = tk.Frame(options, bg=C["panel"])
        choices.pack(anchor="w", pady=(3, 5))
        list_style = {"selectmode": "browse", "height": 5, "width": 20, "exportselection": False,
                      "bg": C["bg"], "fg": C["text"], "selectbackground": C["mauve"],
                      "font": self.f_ui, "relief": "flat", "activestyle": "none"}
        self.available_title_languages = tk.Listbox(choices, **list_style)
        self.available_title_languages.pack(side="left")
        controls = tk.Frame(choices, bg=C["panel"])
        controls.pack(side="left", padx=8)
        NeonButton(controls, tr("ADD →"), self._add_title_language, C["mauve"], font=self.f_ui).pack(pady=3)
        NeonButton(controls, tr("← REMOVE"), self._remove_title_language, C["pink"], font=self.f_ui).pack(pady=3)
        self.selected_title_languages = tk.Listbox(choices, **list_style)
        self.selected_title_languages.pack(side="left")
        order_controls = tk.Frame(choices, bg=C["panel"])
        order_controls.pack(side="left", padx=8)
        NeonButton(order_controls, tr("UP"), lambda: self._move_title_language(-1), C["mauve"], font=self.f_ui).pack(pady=3)
        NeonButton(order_controls, tr("DOWN"), lambda: self._move_title_language(1), C["mauve"], font=self.f_ui).pack(pady=3)
        self._refresh_title_languages()
        NeonCheck(options, tr("Include year"), self.v_rename_year, self.f_ui).pack(anchor="w")
        self._button_row(frame, [("PREVIEW", C["mauve"], lambda: self.act_rename(False)), ("APPLY", C["pink"], lambda: self.act_rename(True))])

    def _refresh_title_languages(self) -> None:
        names = dict(TITLE_LANGUAGES)
        self.available_title_languages.delete(0, "end")
        for code, name in TITLE_LANGUAGES:
            if code not in self.title_language_codes:
                self.available_title_languages.insert("end", f"{name} ({code})")
        self.selected_title_languages.delete(0, "end")
        for code in self.title_language_codes:
            self.selected_title_languages.insert("end", f"{names[code]} ({code})")

    def _add_title_language(self) -> None:
        if selection := self.available_title_languages.curselection():
            label = self.available_title_languages.get(selection[0])
            code = label.rsplit("(", 1)[1].rstrip(")")
            self.title_language_codes.append(code)
            self._refresh_title_languages()
            self.selected_title_languages.selection_set("end")
            self._save_settings()

    def _remove_title_language(self) -> None:
        if selection := self.selected_title_languages.curselection():
            del self.title_language_codes[selection[0]]
            self._refresh_title_languages()
            self._save_settings()

    def _move_title_language(self, direction: int) -> None:
        if not (selection := self.selected_title_languages.curselection()):
            return
        index = selection[0]
        target = index + direction
        if 0 <= target < len(self.title_language_codes):
            self.title_language_codes[index], self.title_language_codes[target] = self.title_language_codes[target], self.title_language_codes[index]
            self._refresh_title_languages()
            self.selected_title_languages.selection_set(target)
            self._save_settings()

    def _panel_duplicates(self, frame) -> None:
        self._panel_header(frame, tr("4 · Sort the duplicates"), tr(
            "Two files are duplicates when they have the same IMDb ID (languages and subtitles do not matter). Three moves: gather the copies in _Duplicates, "
            "delete by hand the ones you no longer want, then put the kept versions back in place."))
        self._button_row(frame, [("PREVIEW", C["mauve"], lambda: self.act_duplicates("gather", False)), ("GATHER", C["pink"], lambda: self.act_duplicates("gather", True))], tr("1 · Gather the duplicates"))
        self._button_row(frame, [("OPEN THE _Duplicates FOLDER", C["green"], self.act_open_duplicates)], tr("2 · You delete the extra versions"))
        self._button_row(frame, [("PREVIEW", C["mauve"], lambda: self.act_duplicates("restore", False)), ("RESTORE", C["pink"], lambda: self.act_duplicates("restore", True))], tr("3 · Put the kept versions back"))
        tk.Frame(frame, bg=C["panel"], height=6).pack()
        self._check(frame, "Put back under the original name (without renaming to the standard format)", self.v_keep_names)
        self._check(frame, "When gathering: remove the original folders left empty", self.v_remove_empty)

    def _panel_organize(self, frame) -> None:
        self._panel_header(frame, tr("5 · Organize the films"), tr(
            "Puts your films into folders. Choose a mode, then do a PREVIEW (nothing is moved) before you APPLY. Leave the source folder empty to classify all films; "
            "choose a folder to create its genre or studio subfolders inside it, using separate saved rules."))
        PathField(frame, tr("Classify only this folder"), self.v_classification_source, "folder", self.f_ui,
                  help_text=tr("Empty = all films. A separate classification.json is used for this folder.")).pack(fill="x", pady=(0, 8))
        ChoiceGroup(frame, [("standard", tr("Standard: by studio and/or by genre")), ("tv_movies", tr("TV movies: Hallmark, Reel One...") )], self.v_mode, self.f_ui).pack(anchor="w", pady=(0, 8))
        areas = tk.Frame(frame, bg=C["panel"])
        areas.pack(anchor="w", fill="x")
        areas.columnconfigure(0, weight=1)
        self.standard_area, self.tv_area = tk.Frame(areas, bg=C["panel"]), tk.Frame(areas, bg=C["panel"])
        self.standard_area.grid(row=0, column=0, sticky="w")
        self.tv_area.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        self.l_studios_summary = self._option_row(self.standard_area, "By studio", self.v_by_studio, "CHOOSE STUDIOS…", self.dialog_studios)
        self.l_genres_summary = self._option_row(self.standard_area, "By genre", self.v_by_genre, "CHOOSE CATEGORIES…", self.dialog_categories, ("AMBIGUOUS FILMS…", self.act_settle_ambiguous))
        tk.Frame(self.standard_area, bg=C["panel"]).pack()
        NeonCheck(self.standard_area, tr("Keep TV movies apart (Hallmark, Reel One...)"), self.v_tv_separate, self.f_ui).pack(anchor="w", pady=(0, 4))

        TextField(self.tv_area, tr("TV movies folder"), self.v_tv_folder, self.f_ui, width=18, label_width=24).pack(anchor="w", pady=2)
        row = tk.Frame(self.tv_area, bg=C["panel"])
        row.pack(anchor="w", pady=1)
        tk.Label(row, text=tr("Productions"), bg=C["panel"], fg=C["muted"], font=self.f_ui, width=24, anchor="w").pack(side="left")
        NeonButton(row, tr("CHOOSE PRODUCTIONS…"), self.dialog_productions, C["green"], font=self.f_bold).pack(side="left")
        self.l_productions_summary = tk.Label(row, text="", bg=C["panel"], fg=C["muted"], font=self.f_ui)
        self.l_productions_summary.pack(side="left", padx=10)
        row = tk.Frame(self.tv_area, bg=C["panel"])
        row.pack(anchor="w", pady=1)
        tk.Label(row, text=tr("Channel websites"), bg=C["panel"], fg=C["muted"], font=self.f_ui, width=24, anchor="w").pack(side="left")
        button = NeonButton(row, tr("CHECK THE WEBSITES"), self.act_check_sites, C["mauve"], font=self.f_bold)
        button.pack(side="left")
        self.action_buttons.append(button)
        NeonButton(row, tr("MAJOR STUDIOS…"), self.dialog_major_studios, C["green"], font=self.f_bold).pack(side="left", padx=10)
        self.l_sites_summary = tk.Label(row, text="", bg=C["panel"], fg=C["muted"], font=self.f_ui)
        self.l_sites_summary.pack(side="left")
        row = tk.Frame(self.tv_area, bg=C["panel"])
        row.pack(anchor="w", pady=1)
        tk.Label(row, text=tr("Series"), bg=C["panel"], fg=C["muted"], font=self.f_ui, width=24, anchor="w").pack(side="left")
        NeonButton(row, tr("SMALL SERIES…"), self.dialog_small_series, C["green"], font=self.f_bold).pack(side="left")
        self.l_series_summary = tk.Label(row, text="", bg=C["panel"], fg=C["muted"], font=self.f_ui)
        self.l_series_summary.pack(side="left", padx=10)
        self.other_folder_field = TextField(self.tv_area, tr("Other films go to folder"), self.v_tv_other, self.f_ui, width=18, help_text=tr("(empty = they stay where they are)"), label_width=24)
        self.other_folder_field.pack(anchor="w", pady=2)

        tk.Frame(frame, bg=C["line"], height=1).pack(fill="x", pady=(10, 6))
        tk.Label(frame, text=tr("Wikipedia lists (tell which films are Hallmark or Disney Channel movies)"), bg=C["panel"], fg=C["text"], font=self.f_bold).pack(anchor="w")
        self.list_labels: dict[str, tk.Label] = {}
        for source, label in (("hallmark", "Hallmark list"), ("disney", "Disney Channel list")):
            row = tk.Frame(frame, bg=C["panel"])
            row.pack(anchor="w", pady=1)
            tk.Label(row, text=tr(label), bg=C["panel"], fg=C["muted"], font=self.f_ui, width=24, anchor="w").pack(side="left")
            download = NeonButton(row, tr("DOWNLOAD FROM WIKIPEDIA"), lambda s=source: self.act_download_list(s), C["mauve"], font=self.f_bold)
            download.pack(side="left")
            self.action_buttons.append(download)
            NeonButton(row, tr("CHOOSE A FILE…"), lambda s=source: self.act_choose_list(s), C["pink"], font=self.f_bold).pack(side="left", padx=10)
            self.list_labels[source] = tk.Label(row, text="", bg=C["panel"], fg=C["muted"], font=self.f_ui)
            self.list_labels[source].pack(side="left")
        tk.Frame(frame, bg=C["line"], height=1).pack(fill="x", pady=(6, 8))
        self.destination_field = PathField(frame, tr("Destination folder"), self.v_destination, "folder", self.f_ui, help_text=tr("Empty = the films folder."))
        if not self.v_classification_source.get().strip():
            self.destination_field.pack(fill="x", pady=(0, 4))
        self._check(frame, "Remove the folders left empty after the move", self.v_remove_empty)
        self._button_row(frame, [("PREVIEW", C["mauve"], lambda: self.act_organize(False)), ("APPLY", C["pink"], lambda: self.act_organize(True))])

    def _option_row(self, parent, text, variable, button_text, command, second=None) -> tk.Label:
        """A check box, its "choose..." button, an optional second button, and a summary. Returns the summary label."""
        row = tk.Frame(parent, bg=C["panel"])
        row.pack(anchor="w", pady=(0, 4), fill="x")
        NeonCheck(row, tr(text), variable, self.f_ui).pack(side="left")
        NeonButton(row, tr(button_text), command, C["green"], font=self.f_bold).pack(side="left", padx=10)
        if second:
            NeonButton(row, tr(second[0]), second[1], C["amber"], font=self.f_bold).pack(side="left")
        summary = tk.Label(row, text="", bg=C["panel"], fg=C["muted"], font=self.f_ui)
        summary.pack(side="left", padx=10)
        return summary

    def _panel_undo(self, frame) -> None:
        self._panel_header(frame, tr("↩ Go back"), tr(
            "Undoes a rename, an organization or a duplicates sort from its history CSV: every file goes back to its old place and the inventory is updated. "
            "Histories are those of the folder of the inventory CSV. An undo writes its own history, so it can be undone too."))
        area = tk.Frame(frame, bg=C["panel"])
        area.pack(fill="x")
        self.history_list = tk.Listbox(area, height=5, bg=C["panel2"], fg=C["text"], font=self.f_mono, selectbackground=C["mauve"], selectforeground=C["bg"], activestyle="none",
                                       highlightthickness=1, highlightbackground=C["line"], highlightcolor=C["mauve"], bd=0, exportselection=False)
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.history_list.yview)
        self.history_list.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.history_list.pack(side="left", fill="x", expand=True)
        tk.Frame(frame, bg=C["panel"], height=6).pack()
        self._check(frame, "Remove the folders left empty after the undo", self.v_remove_empty)
        self._button_row(frame, [("UNDO PREVIEW", C["mauve"], lambda: self.act_undo(False)), ("UNDO THIS OPERATION", C["pink"], lambda: self.act_undo(True)),
                                 ("REFRESH", C["green"], self.refresh_histories), ("OTHER FILE…", C["muted"], self.choose_history)])

    # ---------------------------------------------------------------- classification settings (classification.json)
    def _config_file(self) -> Path | None:
        text = self.v_csv.get().strip()
        if not text:
            return None
        source = self.v_classification_source.get().strip()
        if source:
            folder_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(source).name).strip("._") or "folder"
            return Path(text).with_name(f"classification_{folder_name}.json")
        return Path(text).with_name(CONFIG_NAME)

    def _choices_file(self) -> Path | None:
        config = self._config_file()
        return config.with_name(f"{config.stem}_choices.json") if config else None

    def _scope_changed(self) -> None:
        source = self.v_classification_source.get().strip()
        if not self.process and (not source or Path(source).is_dir()):
            self.load_config()
        if hasattr(self, "destination_field") and self.destination_field.winfo_exists():
            if source:
                self.destination_field.pack_forget()
            else:
                self.destination_field.pack(fill="x", pady=(0, 4))

    def _bind(self, variable: tk.Variable, *path: str) -> None:
        """Link a variable to a key of the configuration: every change is written there, then saved."""
        def update(*_):
            if self._loading:
                return
            target = self.config
            for key in path[:-1]:
                target = target[key]
            value = variable.get()
            target[path[-1]] = value.strip() if isinstance(value, str) else value
            self.save_config()
            self._update_visibility()
        variable.trace_add("write", update)
        self.bindings.append((variable, path))

    def load_config(self) -> None:
        """Read classification.json (defaults if absent) and refresh every linked widget."""
        file = self._config_file()
        self.config_editable = True
        try:
            source = self.v_classification_source.get().strip()
            global_file = Path(self.v_csv.get()).with_name(CONFIG_NAME) if source and self.v_csv.get().strip() else None
            if source and file and not file.exists() and global_file and global_file.exists():
                self.config = load_config(global_file)
                self.config["movies_folder"] = ""
                self.config["series_folder"] = ""
                self.config["tv_movies"]["folder"] = ""
                save_config(file, self.config)  # start a folder profile from the general rules
            else:
                self.config = load_config(file or Path("."))
            if source:
                # Scoped classifications use their selected folder as the root, so omit the usual outer levels.
                if self.config["movies_folder"] == "Movies":
                    self.config["movies_folder"] = ""
                if self.config["series_folder"] == "Series":
                    self.config["series_folder"] = ""
                if self.config["tv_movies"]["folder"] == "TV Movies":
                    self.config["tv_movies"]["folder"] = ""
                save_config(file, self.config)
        except ConfigError as error:
            self.config = load_config(Path("."))
            self.config_editable = False  # a file the user has to fix is not overwritten
            messagebox.showwarning(tr("classification.json needs fixing"), f"{error}\n\n" + tr("Fix the file (or delete it to start again). Until then, the classification settings are not saved."))
        self._loading = True
        for variable, path in self.bindings:
            value = self.config
            for key in path:
                value = value[key]
            variable.set(value if value is not None else "")
        self._loading = False
        self._update_visibility()
        self._update_summaries()

    def save_config(self) -> None:
        file = self._config_file()
        if not file or not file.parent.is_dir() or not self.config_editable:
            return
        try:
            save_config(file, self.config)
        except (ConfigError, OSError) as error:
            self._write(tr("Warning: classification settings not saved ({error})", error=error) + "\n", "warn")

    def _apply_changes(self, changes: dict) -> None:
        """Called by the choice windows once validated."""
        self.config.update(changes)
        self.save_config()
        self._update_summaries()

    def _update_visibility(self) -> None:
        """Only show the settings useful for the chosen mode."""
        tv_mode = self.v_mode.get() == "tv_movies"
        if not hasattr(self, "tv_area") or not self.tv_area.winfo_exists():
            return
        self.standard_area.grid() if not tv_mode else self.standard_area.grid_remove()
        self.tv_area.grid() if (tv_mode or self.v_tv_separate.get()) else self.tv_area.grid_remove()
        self.other_folder_field.pack(anchor="w", pady=2) if tv_mode else self.other_folder_field.pack_forget()

    def _update_summaries(self) -> None:
        if not hasattr(self, "l_studios_summary") or not self.l_studios_summary.winfo_exists():
            return
        c = self.config
        self.l_studios_summary.config(text=tr("{count} group(s)", count=len(c["studio_groups"])) if c["studio_groups"] else tr("no group"))
        csv = self._csv_path(must_exist=False, quiet=True)
        film_count = 0
        if csv and csv.is_file():
            try:
                film_count = statistics(self._scope_rows(read_csv(csv)[1]))["films"]
            except (OSError, ValueError):
                pass
        self.l_genres_summary.config(text=tr("{count} category(ies) · {films} film(s)", count=len(c["categories"]), films=film_count))
        self.l_productions_summary.config(text=", ".join(p["name"] for p in c["tv_movies"]["productions"]) or tr("none"))
        n = len(c["tv_movies"]["series_by_programming"])
        self.l_series_summary.config(text=tr("{count} exception(s)", count=n) if n else tr("no exception"), fg=C["green"] if n else C["muted"])

    # ---------------------------------------------------------------- Wikipedia lists and website checks
    def _list_path(self, source: str) -> Path | None:
        csv = self._csv_path(must_exist=False, quiet=True)
        return list_path(self.config, source, csv) if csv else None

    def _refresh_lists_state(self) -> None:
        if not hasattr(self, "list_labels") or not self.list_labels["hallmark"].winfo_exists():
            return
        for source, label in self.list_labels.items():
            path = self._list_path(source)
            if path and path.is_file():
                try:
                    count = len(TvList.load(path))
                    age = (time.time() - path.stat().st_mtime) / 86400
                    label.config(text=tr("{count} movies · {name} · updated {days} day(s) ago", count=count, name=path.name, days=f"{age:.0f}"), fg=C["green"])
                except (ValueError, OSError) as error:
                    label.config(text=str(error), fg=C["red"])
            else:
                label.config(text=tr("not downloaded"), fg=C["amber"])
        self._refresh_sites_state()

    def _refresh_sites_state(self) -> None:
        csv = self._csv_path(must_exist=False, quiet=True)
        if not hasattr(self, "l_sites_summary") or not self.l_sites_summary.winfo_exists() or not csv or not csv.is_file():
            return
        try:
            count = sum(1 for r in read_csv(csv)[1] if r.get("tv_production"))
        except Exception:  # noqa: BLE001
            return
        self.l_sites_summary.config(text=tr("{count} film(s) identified", count=count) if count else "")

    def act_download_list(self, source: str, after=None) -> None:
        path = self._list_path(source)
        if path:
            self.run("organize", "tv_lists.py", ["fetch", source, "-o", path], tracker=self.track_progress(tr("Wikipedia pages")), rail=False,
                     after_success=lambda: (self._after_list_download(), after() if after else None))

    def _after_list_download(self) -> None:
        self.skip_lists_prompt = False
        self._refresh_lists_state()

    def act_choose_list(self, source: str) -> None:
        choice = filedialog.askopenfilename(title=tr("Choose a file"), filetypes=[(tr("CSV files"), "*.csv"), (tr("All files"), "*.*")])
        if choice:
            self.config["tv_movies"][f"{source}_list"] = choice
            self.save_config()
            self._refresh_lists_state()

    def _ensure_lists(self) -> bool:
        """Offer to download the Wikipedia lists the current settings need. False = a download was started (try again after)."""
        rules, csv = self._rules(), self._csv_path(must_exist=False, quiet=True)
        if not rules or not csv or self.skip_lists_prompt:
            return True
        needed = []
        if rules.tv_active:
            needed.append("hallmark")
        if (rules.by_studio or rules.tv_active) and any(group == "Disney Channel" for group, _ in rules.studio_groups):
            needed.append("disney")
        missing = [source for source in needed if not list_path(self.config, source, csv).is_file()]
        if not missing:
            return True
        names = ", ".join(tr(SOURCES[source]["production"]) for source in missing)
        if messagebox.askyesno(tr("Wikipedia lists missing"), tr("These lists are not downloaded yet: {names}.\n\nWithout them, Hallmark films cannot be sorted by seasonal programming and series, and "
                                                              "Disney Channel Original Movies cannot be told apart from other Disney films.\n\nYes: download them from Wikipedia now.\nNo: go on without.", names=names)):
            first, rest = missing[0], missing[1:]
            self.act_download_list(first, after=(lambda: self.act_download_list(rest[0])) if rest else None)
            return False
        self.skip_lists_prompt = True
        return True

    def act_check_sites(self) -> None:
        csv, rules, rows = self._csv_path(), self._rules(), self._rows(("imdb_status",))
        if not csv or not rules or rows is None:
            return
        todo = pending(candidates(rows, rules, load_lists(self.config, csv)), rules, csv.with_name(SITES_CACHE))
        if not todo:
            messagebox.showinfo(tr("Channel websites"), tr("Nothing to look up: every candidate film has already been checked."))
            return
        sites = ", ".join(urllib_host(url) for _, url in rules.site_checks)
        if not messagebox.askyesno(tr("Check the channel websites"), tr(
                "{count} film(s) may be Hallmark or Reel One TV movies. They will be looked up on {sites}, one request every 2 seconds (about {minutes} minute(s) in total; "
                "at most 300 requests per run, so run it again if needed). Each answer is remembered: a film is never asked twice.\n\nContinue?",
                count=len(todo), sites=sites, minutes=max(1, round(len(todo) * 2 * 2.3 / 60)))):
            return
        self.run("organize", "tv_lookup.py", ["check", csv], tracker=self.track_progress(tr("Films looked up")), rail=False, after_success=self._refresh_sites_state)

    def dialog_major_studios(self) -> None:
        if (rows := self._rows()) is None:
            return
        rows = self._scope_rows(rows)

        def done(group: dict) -> None:
            self._apply_changes({"tv_movies": {**self.config["tv_movies"], "major_studios": group["studios"]}})
        GroupEditDialog(self, None, tr("Major studios"), {"name": "-", "studios": self.config["tv_movies"]["major_studios"]}, statistics(rows)["studios"], done, name_editable=False,
                        help_text=tr("Films of these studios are never looked up on the channel websites (they are not TV movies of the productions above). Select the studios to treat as major ones."))

    # ---------------------------------------------------------------- choice windows
    def _rows(self, required=("genres", "studio")) -> list[dict] | None:
        csv = self._csv_path()
        if not csv:
            return None
        try:
            columns, rows = read_csv(csv)
        except Exception as error:  # noqa: BLE001
            self._warn(tr("Cannot read the inventory:\n{error}", error=error))
            return None
        if any(c not in columns for c in required):
            self._warn(tr("The inventory does not have the genres and studio columns yet: run step 2 (IMDb ID) first."))
            return None
        return rows

    def _scope_rows(self, rows: list[dict]) -> list[dict]:
        """Rows inside the selected source folder, or all rows when no folder is selected."""
        text = self.v_classification_source.get().strip()
        if not text:
            return rows
        source = Path(text).resolve()
        return [row for row in rows if is_film_row(row) and source in Path(row["full_path"]).resolve().parents]

    def _rules(self) -> Rules | None:
        try:
            return Rules(self.config)
        except ConfigError:
            return None

    def dialog_studios(self) -> None:
        if (rows := self._rows()) is None:
            return
        rows = self._scope_rows(rows)
        counts = statistics(rows)["studios"]

        def extra(parent, row):
            frame = tk.Frame(parent, bg=C["bg"])
            frame.grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
            tk.Label(frame, text=tr("Films of the other studios (or with no known studio)"), bg=C["bg"], fg=C["text"], font=self.f_bold).pack(anchor="w")
            v_other, v_folder = tk.StringVar(value=self.config["other_studios"]), tk.StringVar(value=self.config["other_studios_folder"])
            ChoiceGroup(frame, [("leave", tr("stay where they are")), ("no_studio_folder", tr("no studio folder (by genre only)")), ("folder", tr("in the folder:"))], v_other, self.f_ui, bg=C["bg"]).pack(anchor="w")
            TextField(frame, "", v_folder, self.f_ui, width=24, bg=C["bg"]).pack(anchor="w")
            return lambda: {"other_studios": v_other.get(), "other_studios_folder": v_folder.get().strip()}

        def done(groups, more):
            self._apply_changes({"studio_groups": groups, **more})
        GroupsDialog(self, tr("Studio groups"), tr("Gather studios under one folder name (e.g. Walt Disney Pictures + Pixar → \"Disney\"). Studios you do not list are not given a "
                                                  "folder of their own: choose below what happens to their films."), self.config["studio_groups"], counts, done, extra=extra)

    def dialog_productions(self) -> None:
        if (rows := self._rows()) is None:
            return
        rows = self._scope_rows(rows)
        GroupsDialog(self, tr("TV movie productions"), tr("Companies whose films are TV movies (Hallmark, Reel One Entertainment, Johnson Production Group...). Each production gets its own "
                                                         "folder. Films are recognised through the studio column (Wikidata); Hallmark films are also recognised through the Hallmark list."),
                     self.config["tv_movies"]["productions"], statistics(rows)["studios"],
                     lambda groups, _more: self._apply_changes({"tv_movies": {**self.config["tv_movies"], "productions": groups}}))

    def dialog_categories(self) -> None:
        if (rows := self._rows()) is None:
            return
        rows = self._scope_rows(rows)
        csv = self._csv_path()

        def done(changes):
            self._apply_changes(changes)
            columns, all_rows = read_csv(csv)  # the "Classic" genre is kept up to date in the inventory
            rules = self._rules()
            if rules and sync_classics(self._scope_rows(all_rows), rules.classic_votes, rules.classic_rating):
                write_csv(csv, columns, all_rows)
                self._write(tr('Genre "Classic" updated in the inventory.') + "\n", "ok")
                self.refresh_stats()
        CategoriesDialog(self, self.config, statistics(rows), rows, done)

    def dialog_small_series(self) -> None:
        csv = self._csv_path()
        hallmark = load_lists(self.config, csv).get("Hallmark") if csv else None
        if hallmark is None:
            self._warn(tr("Download the Hallmark list first (button \"Download from Wikipedia\")."))
            return
        if (rows := self._rows(("imdb_id",))) is None:
            return
        rows = self._scope_rows(rows)
        catalog, owned = hallmark.series_catalog(), {}
        for film in filter(is_film_row, rows):
            entry = hallmark.lookup(film)
            if entry and entry.get("series") and not film.get("origin_path") and status_usable(film["imdb_status"]):
                owned.setdefault(entry["series"], set()).add(film["name"])
        series = {name: {"films": catalog[name]["films"], "owned": len(names), "programmations": catalog[name]["programmations"]} for name, names in owned.items() if name in catalog}
        if not series:
            self._warn(tr("No Hallmark series film found in your inventory.\n\nCheck that step 2 is done, that the films are \"automatic\" or \"verified\", and that the Hallmark list is downloaded."))
            return

        def done(chosen: list[str], limit: int) -> None:
            self.small_series_limit = limit
            self._apply_changes({"tv_movies": {**self.config["tv_movies"], "series_by_programming": chosen}})
            self._save_settings()
        SmallSeriesDialog(self, series, self.config["tv_movies"]["series_by_programming"], self.small_series_limit, done)

    # ---------------------------------------------------------------- actions: steps 1 to 4
    def _confirm_apply(self, key: str, verb: str) -> bool:
        if key not in self.previews and not messagebox.askyesno(tr("No preview"), tr("You have not done a preview for this step yet.\nI would start there. Apply anyway?")):
            return False
        return messagebox.askyesno(tr("Confirm"), tr("This operation will {verb} files on disk (a history lets you go back).\n\nContinue?", verb=verb))

    def act_inventory(self, rebuild: bool = False) -> None:
        library, csv = self._library_path(), self._csv_path(must_exist=False)
        if not library or not csv:
            return
        arguments: list = [library, "-o", csv]
        if csv.exists():
            if rebuild:
                if not messagebox.askyesno(tr("Rebuild everything?"), tr("The existing CSV will be replaced: the IMDb IDs, fixes and studios already found will be LOST.\n\n"
                                                                         "To keep your work, use \"Create / update the inventory\" instead.\n\nRebuild anyway?")):
                    return
                arguments.append("--overwrite")
            else:
                arguments.append("--update")
        if (rebuild or not csv.exists()) and shutil.which("ffprobe") is None:
            self._warn(tr("ffprobe was not found. Install FFmpeg (see the README) then try again."))
            return
        self.run("inventory", "build_inventory.py", arguments, tracker=self.track_progress(tr("Analysing files")), after_success=self.refresh_stats)

    def act_clean_csv(self) -> None:
        if csv := self._csv_path():
            self.run("inventory", "build_inventory.py", ["--clean", "-o", csv], after_success=self.refresh_stats)

    def _datasets_ready(self) -> Path | None:
        folder = Path(self.v_imdb.get().strip() or ".")
        if any(state is None for state in datasets_state(folder).values()):
            if messagebox.askyesno(tr("IMDb datasets missing"), tr("The IMDb files are not (all) in:\n{folder}\n\nDownload them now (about 1 GB)?", folder=folder)):
                self.act_download_datasets()
            return None
        return folder

    def act_download_datasets(self) -> None:
        text = self.v_imdb.get().strip()
        if not text:
            self._warn(tr("Enter the folder where the IMDb datasets are saved (field \"IMDb datasets folder\")."))
            return
        if not messagebox.askyesno(tr("Download the IMDb datasets"), tr("Missing files, or files older than {days} days, will be downloaded from datasets.imdbws.com "
                                                                        "(up to about 1 GB) into:\n{folder}\n\nContinue?", days=DATASETS_MAX_AGE, folder=text)):
            return
        self.run("imdb", "download_imdb.py", [text, "--max-age", DATASETS_MAX_AGE], tracker=self.track_download, after_success=self._refresh_datasets_state, rail=False)

    def _refresh_datasets_state(self) -> None:
        if not hasattr(self, "l_datasets") or not self.l_datasets.winfo_exists():
            return
        state = datasets_state(Path(self.v_imdb.get().strip() or "."))
        missing = [name.removeprefix("title.") for name, info in state.items() if info is None]
        if missing:
            self.l_datasets.config(text=tr("missing: {names}", names=", ".join(missing)), fg=C["amber"])
        else:
            age = max(info[0] for info in state.values())
            self.l_datasets.config(text=tr("{count} files present (oldest: {days} day(s))", count=len(state), days=f"{age:.0f}"), fg=C["green"])

    def act_imdb(self) -> None:
        csv = self._csv_path()
        folder = self._datasets_ready() if csv else None
        if not csv or not folder:
            return
        arguments: list = [csv, "--imdb-dir", folder]
        if self.v_retry.get():
            arguments.append("--retry")
        if not self.v_studio.get():
            arguments.append("--no-studio")
        self.run("imdb", "find_imdb_ids.py", arguments, tracker=self.track_phases, after_success=self.refresh_stats)

    def act_open_csv(self) -> None:
        if csv := self._csv_path():
            open_in_system(csv)

    def act_rename(self, apply: bool) -> None:
        csv = self._csv_path()
        if not csv:
            return
        arguments: list = [csv]
        languages = self.title_language_codes
        if not languages:
            self._warn(tr("Choose at least one title language."))
            return
        self.title_language_codes = languages
        arguments += ["--title-languages", ",".join(languages), "--imdb-dir", self.v_imdb.get().strip() or str(SCRIPTS_FOLDER / "imdb")]
        if not self.v_rename_year.get():
            arguments.append("--no-year")
        if apply:
            if not self._confirm_apply("rename", tr("rename")):
                return
            arguments.append("--apply")
        self.run("rename", "rename_films.py", arguments, preview=not apply)

    def act_duplicates(self, command: str, apply: bool) -> None:
        csv = self._csv_path()
        if not csv:
            return
        arguments: list = [command, csv]
        if command == "gather":
            library = self._library_path()
            if not library:
                return
            arguments += ["--root", library]
            if self.v_remove_empty.get():
                arguments.append("--remove-empty-folders")
        elif self.v_keep_names.get():
            arguments.append("--keep-names")
        if apply:
            if not self._confirm_apply("duplicates", tr("move") if command == "gather" else tr("put back")):
                return
            arguments.append("--apply")
        self.run("duplicates", "manage_duplicates.py", arguments, preview=not apply)

    def act_open_duplicates(self) -> None:
        library = self._library_path()
        if not library:
            return
        folder = library / DUPLICATES_FOLDER
        if folder.is_dir():
            open_in_system(folder)
        else:
            self._warn(tr("The folder {folder} does not exist yet.\nRun \"Gather\" first (with apply).", folder=folder))

    # ---------------------------------------------------------------- actions: organizing
    def _plan(self):
        """Compute the plan inside the application (moves nothing). Returns the Plan, or None after explaining why."""
        csv, library = self._csv_path(), self._library_path()
        if not csv or not library:
            return None
        try:
            rules = Rules(self.config)
            if (rows := self._rows()) is None:
                return None
            source = Path(self.v_classification_source.get().strip()) if self.v_classification_source.get().strip() else None
            target_rows = [row for row in rows if is_film_row(row) and source.resolve() in Path(row["full_path"]).resolve().parents] if source else rows
            sync_classics(target_rows, rules.classic_votes, rules.classic_rating)
            root = source or Path(self.v_destination.get().strip() or library)
            return make_plan(rows, rules, root, load_lists(self.config, csv),
                             load_choices(self._choices_file()), source)
        except (ConfigError, ValueError) as error:
            self._warn(str(error))
            return None

    def act_organize(self, apply: bool) -> None:
        csv, library = self._csv_path(), self._library_path()
        if not csv or not library:
            return
        if not self.config_editable:
            self._warn(tr("classification.json is unreadable: fix it (or delete it), then switch to another CSV or restart the interface."))
            return
        if not self._ensure_lists():
            return
        source_text = self.v_classification_source.get().strip()
        source = Path(source_text) if source_text else None
        if source and (not source.is_dir() or (source.resolve() != library.resolve() and library.resolve() not in source.resolve().parents)):
            self._warn(tr("Choose an existing folder inside the films folder."))
            return
        root = source or Path(self.v_destination.get().strip() or library)
        arguments: list = ["run", csv, "--root", root, "--library", library,
                          "--config", self._config_file(), "--choices", self._choices_file()]
        if source:
            arguments += ["--source", source]
        if self.v_remove_empty.get():
            arguments.append("--remove-empty-folders")
        if apply:
            plan = self._plan()
            if plan is None:
                return
            if plan.ambiguous and not messagebox.askyesno(tr("Ambiguous films"), tr("{count} film(s) match several categories of equal priority and will NOT be moved until you choose "
                                                                                    "(button \"Ambiguous films…\").\n\nApply anyway for all the others?", count=len(plan.ambiguous))):
                return
            if not self._confirm_apply("organize", tr("move")):
                return
            arguments.append("--apply")
        self.run("organize", "classify.py", arguments, preview=not apply, after_success=None if apply else self._offer_to_settle)

    def _offer_to_settle(self) -> None:
        """After a preview: if ambiguous films remain, offer to settle them right now."""
        plan = self._plan()
        if plan and plan.ambiguous and messagebox.askyesno(tr("Ambiguous films"), tr("{count} film(s) match several categories of equal priority.\n\nSettle them now?", count=len(plan.ambiguous))):
            self.act_settle_ambiguous()

    def act_settle_ambiguous(self) -> None:
        plan = self._plan()
        if plan is None:
            return
        if not plan.ambiguous:
            messagebox.showinfo(tr("Ambiguous films"), tr("No ambiguous film with your current settings."))
            return
        file = self._choices_file()

        def done(choices: dict) -> None:
            save_choices(file, choices)
            self._write(tr("Choices saved in {name}. Run the preview again to see the result.", name=file.name) + "\n", "ok")
        AmbiguousDialog(self, plan.ambiguous, load_choices(file), done)

    # ---------------------------------------------------------------- histories and undo
    def refresh_histories(self) -> None:
        text = self.v_csv.get().strip()
        folder = Path(text).parent if text else None
        manual = [h for h in self.histories if folder is None or h.parent != folder]
        found, seen = [], set()
        if folder and folder.is_dir():
            for pattern, label in HISTORY_PATTERNS:
                for file in folder.glob(pattern):
                    if file not in seen:
                        seen.add(file)
                        found.append((file.stat().st_mtime, file, label))
        found += [(h.stat().st_mtime, h, "Chosen file") for h in manual if h.is_file()]
        found.sort(key=lambda t: t[0], reverse=True)
        self.histories = [file for _, file, _ in found]
        self.history_list.delete(0, "end")
        for date, file, label in found:
            try:
                count = tr("{count} line(s)", count=len(read_csv(file)[1]))
            except Exception:  # noqa: BLE001
                count = tr("unreadable")
            self.history_list.insert("end", f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(date))}   {tr(label):<22} {count:<14} {file.name}")
        if self.histories:
            self.history_list.selection_set(0)
        else:
            self.history_list.insert("end", tr("No history found next to the inventory CSV."))

    def choose_history(self) -> None:
        choice = filedialog.askopenfilename(title=tr("History file"), filetypes=[(tr("CSV files"), "*.csv"), (tr("All files"), "*.*")])
        if choice:
            self.histories.insert(0, Path(choice))
            self.refresh_histories()

    def act_undo(self, apply: bool) -> None:
        csv = self._csv_path()
        if not csv:
            return
        selection = self.history_list.curselection()
        if not self.histories or not selection:
            self._warn(tr("First choose a history in the list."))
            return
        arguments: list = [self.histories[selection[0]], "--inventory", csv]
        if library := self.v_library.get().strip():
            arguments += ["--library", library]
        if self.v_remove_empty.get():
            arguments.append("--remove-empty-folders")
        if apply:
            if not self._confirm_apply("undo", tr("put back to their old place")):
                return
            arguments.append("--apply")
        self.run("undo", "undo_history.py", arguments, preview=not apply)

    # ---------------------------------------------------------------- progress
    def track_progress(self, label: str):
        def track(line: str) -> None:
            if match := re.match(r"PROGRESS (\d+)/(\d+)", line):
                done, total = int(match[1]), max(1, int(match[2]))
                self.bar.determinate(done / total)
                self.l_status.config(text=f"{label}: {done} / {total}", fg=C["mauve"])
        return track

    def track_download(self, line: str) -> None:
        if match := re.match(r"PROGRESS (\d+)/(\d+)", line):
            done, total = int(match[1]), max(1, int(match[2]))
            self.bar.determinate(done / total)
            self.l_status.config(text=tr("Downloading: {done} / {total} MB", done=done, total=total), fg=C["mauve"])
        elif line.startswith("Downloading"):
            self.l_status.config(text=line.rstrip("."), fg=C["mauve"])

    def track_phases(self, line: str) -> None:
        """Map weighted IMDb dataset scans and studio lookups onto the progress bar."""
        state = self.tracker_state
        if line.startswith("PROGRESS plan="):
            names = json.loads(line.partition("=")[2])
            folder = Path(self.v_imdb.get())
            state["plan"] = [
                (name, tsv_uncompressed_size(folder / name) or (folder / name).stat().st_size)
                for name in names
            ]
            state["total_work"] = sum(size for _, size in state["plan"])
            self.last_output_text = tr("Starting IMDb lookup")
            self._update_imdb_progress()
        elif line.startswith("Reading "):
            self.last_output_text = tr("Starting IMDb lookup")
        elif match := re.match(r"PROGRESS scan=(\S+):([0-9.]+)", line):
            self.last_output_text = tr("Starting IMDb lookup")
            file_name, scan_fraction = match[1], min(1.0, float(match[2]))
            scan_index = state.get("scan_index", 0)
            plan = state.get("plan", [])
            if scan_index < len(plan) and plan[scan_index][0] != file_name:
                scan_index = next((i for i in range(scan_index, len(plan)) if plan[i][0] == file_name), scan_index)
                state["scan_index"] = scan_index
            if scan_index < len(plan):
                state["current_scan"] = (file_name, plan[scan_index][1])
                state["scan_fraction"] = scan_fraction
                if scan_fraction >= 1.0:
                    state["work_done"] = state.get("work_done", 0) + plan[scan_index][1]
                    state["scan_index"] = scan_index + 1
                    state["current_scan"] = None
                    state["scan_fraction"] = 0.0
                self._update_imdb_progress()
        elif line.startswith("Studios:"):
            self.last_output_text = line
            if match := re.match(r"Studios: (\d+) film\(s\) to ask Wikidata", line):
                state["studio_total"] = int(match[1])
                self.bar.determinate(0.9)
                state["progress"] = 0.9
            elif match := re.match(r"Studios: (\d+)/(\d+)", line):
                fraction = 0.9 + 0.1 * int(match[1]) / max(1, int(match[2]))
                state["progress"] = max(state.get("progress", 0.0), fraction)
                self.bar.determinate(state["progress"])
            else:
                self.bar.determinate(0.9)
                state["progress"] = max(state.get("progress", 0.0), 0.9)
        elif line.startswith("Wikidata:"):
            self.last_output_text = line

    def _update_imdb_progress(self) -> None:
        state = self.tracker_state
        total_work = state.get("total_work", 0)
        if not total_work:
            return
        work_done = state.get("work_done", 0)
        if current := state.get("current_scan"):
            work_done += current[1] * state.get("scan_fraction", 0.0)
        fraction = min(1.0, work_done / total_work)
        state["progress"] = max(state.get("progress", 0.0), 0.9 * fraction)
        self.bar.determinate(state["progress"])

    # ---------------------------------------------------------------- dashboard
    def refresh_stats(self) -> None:
        csv = Path(self.v_csv.get().strip() or "x")
        if not hasattr(self, "tiles") or not csv.is_file():
            if hasattr(self, "tiles"):
                for label in self.tiles.values():
                    label.config(text="-")
            return
        try:
            columns, rows = read_csv(csv)
            films = list(filter(is_film_row, rows))
            has_status = "imdb_status" in columns
            sure = sum(1 for r in films if status_usable(r.get("imdb_status", "")))
            check = sum(1 for r in films if r.get("imdb_status") == "to check")
            unsearched = sum(1 for r in films if not r.get("imdb_status", "").strip() and not r.get("imdb_id", "").strip())
            organized = sum(1 for r in films if r.get("classification_folder", "").strip())
            duplicates = len(find_duplicates(rows)) if has_status else "-"
        except Exception:  # noqa: BLE001  (CSV open elsewhere, malformed...)
            return
        percent = f" · {sure / len(films):.0%}" if films and has_status else ""
        values = {"films": len(films), "sure": sure, "check": check, "unsearched": unsearched if has_status else "-", "duplicates": duplicates, "organized": organized}
        for key, value in values.items():
            self.tiles[key].config(text=str(value))
        self.tile_captions["sure"].config(text=tr("sure IDs") + percent)

    def _csv_changed(self) -> None:
        self.load_config()
        self.refresh_stats()
        self._refresh_lists_state()
        self.skip_lists_prompt = False

    # ---------------------------------------------------------------- navigation and states
    def select_step(self, key: str) -> None:
        self.selected_step = key
        for other, panel in self.panels.items():  # only the chosen panel takes room
            panel.grid() if other == key else panel.grid_remove()
        self.panel_canvas.yview_moveto(0)
        if key == "undo":
            self.refresh_histories()
        self._paint_rail()

    def _paint_rail(self, pulse=True) -> None:
        for key, item in self.rail_items.items():
            selected = key == self.selected_step
            bg = C["panel2"] if selected else C["panel"]
            for widget in item["widgets"]:
                widget.config(bg=bg)
            item["stripe"].config(bg=C["pink"] if selected else bg)
            status = self.statuses.get(key, "idle")
            color = C[STATUS_COLOR[status]]
            if status == "running" and not pulse:
                color = blend(color, bg, 0.7)
            item["dot"].config(fg=color)

    def _pulse(self, state: bool) -> None:
        if "running" in self.statuses.values():
            self._paint_rail(state)
        self.root.after(450, lambda: self._pulse(not state))

    def set_status(self, key: str, status: str) -> None:
        if not self.update_rail:  # side script (download, Hallmark list): no step to colour
            return
        self.statuses[key] = status
        self._paint_rail()

    # ---------------------------------------------------------------- console
    def _write(self, text: str, tag: str = "") -> None:
        self.console.config(state="normal")
        self.console.insert("end", text, tag)
        if int(self.console.index("end-1c").split(".")[0]) > 6000:
            self.console.delete("1.0", "1000.0")
        self.console.see("end")
        self.console.config(state="disabled")

    def _clear_console(self) -> None:
        self.console.config(state="normal")
        self.console.delete("1.0", "end")
        self.console.config(state="disabled")

    @staticmethod
    def _tag(line: str) -> str:
        lower = line.lower().strip()
        if lower.startswith(("error", "failed", "traceback")) or "cannot" in lower[:40]:
            return "err"
        if lower.startswith("warning"):
            return "warn"
        if lower.startswith("->") or "  ->" in line[:6]:
            return "arrow"
        if re.search(r"^done|updated|moved|renamed|restored|gathered|written|history|downloaded", lower):
            return "ok"
        return ""

    # ---------------------------------------------------------------- running a script
    def _warn(self, message: str) -> None:
        messagebox.showwarning(tr("To fix before running"), message)

    def _csv_path(self, must_exist: bool = True, quiet: bool = False) -> Path | None:
        text = self.v_csv.get().strip()
        if not text:
            if not quiet:
                self._warn(tr("Enter the inventory CSV (field at the top)."))
            return None
        path = Path(text)
        if must_exist and not path.is_file():
            if not quiet:
                self._warn(tr("The inventory CSV does not exist yet:\n{path}\n\nRun step 1 (Inventory) first.", path=path))
            return None
        return path

    def _library_path(self) -> Path | None:
        text = self.v_library.get().strip()
        if not text or not Path(text).is_dir():
            self._warn(tr("Enter the films folder (field at the top): it must exist."))
            return None
        return Path(text)

    def run(self, key: str, script: str, arguments: list, tracker=None, preview=False, after_success=None, cwd=None, rail: bool = True) -> None:
        """Run a script in the background. rail=False: the progress is not shown on the step of the left column."""
        if self.process:
            return
        if FROZEN:
            command = [sys.executable, "--film-library-tool", Path(script).stem, *map(str, arguments)]
        else:
            command = [python_executable(), "-u", str(SCRIPTS_FOLDER / script), *map(str, arguments)]
        csv_parent = Path(self.v_csv.get()).parent if self.v_csv.get().strip() else SCRIPTS_FOLDER
        cwd = cwd or (csv_parent if csv_parent.is_dir() else SCRIPTS_FOLDER)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform.startswith("win") else {}
        self._write("\n> " + " ".join(f'"{c}"' if " " in c else c for c in [Path(script).name, *map(str, arguments)]) + "\n", "title")
        try:
            self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                            encoding="utf-8", errors="replace", bufsize=1, cwd=str(cwd), env=env, **options)
        except OSError as error:
            self._write(tr("Could not start: {error}", error=error) + "\n", "err")
            return
        self.interrupted, self.running_step, self.started, self.update_rail = False, key, time.time(), rail
        self.last_elapsed_update = self.last_timer_update = time.monotonic()
        self.last_output_at, self.last_output_text = time.monotonic(), tr("Starting…")
        self.after_success, self.is_preview = after_success, preview
        self.tracker, self.tracker_state = tracker, {"work_done": 0, "scan_index": 0, "progress": 0.0}
        self.set_status(key, "running")
        self._lock(True)
        self.l_status.config(text=tr("Starting…"), fg=C["mauve"])
        self.l_elapsed_time.config(text=self._format_timer(0))
        self.l_remaining_time.config(text="--:--")
        self.bar.indeterminate()
        threading.Thread(target=self._read_output, args=(self.process,), daemon=True).start()

    def _read_output(self, process: subprocess.Popen) -> None:
        try:
            for line in process.stdout:
                self.queue.put(("line", line.rstrip("\r\n")))
        except OSError as error:
            self.queue.put(("line", f"Output reader error: {error}"))
        finally:
            self.queue.put(("end", process.wait()))

    def _lock(self, busy: bool) -> None:
        for button in self.action_buttons:
            if button.winfo_exists():
                button.set_enabled(not busy)
        if self.b_stop.winfo_exists():
            self.b_stop.set_enabled(busy)

    def stop(self) -> None:
        process = self.process
        if not process or process.poll() is not None:
            return
        self.interrupted = True
        self.b_stop.set_enabled(False)
        self.l_status.config(text=tr("Stopping…"), fg=C["amber"])
        self._write(tr("Stopping the running step...") + "\n", "warn")
        try:
            process.terminate()
        except OSError as error:
            self.interrupted = False
            self.b_stop.set_enabled(True)
            message = tr("Could not stop: {error}", error=error)
            self.l_status.config(text=message, fg=C["red"])
            self._write(message + "\n", "err")

    def _pump(self) -> None:
        try:
            for _ in range(400):
                kind, value = self.queue.get_nowait()
                self._handle_line(value) if kind == "line" else self._finish(value)
        except queue.Empty:
            pass
        if self.process and self.l_elapsed_time.winfo_exists():
            elapsed = int(time.time() - self.started)
            now = time.monotonic()
            if now - self.last_elapsed_update >= ELAPSED_REFRESH_INTERVAL_MS / 1000:
                self.l_elapsed_time.config(text=self._format_timer(elapsed))
                self.last_elapsed_update = now
            if now - self.last_timer_update >= TIMER_REFRESH_INTERVAL_MS / 1000:
                progress = self.tracker_state.get("progress", 0.0) if self.running_step == "imdb" else 0.0
                if elapsed >= 10 and progress >= 0.02 and progress < 1:
                    remaining = int(elapsed * (1 - progress) / progress)
                    self.l_remaining_time.config(text=self._format_timer(remaining))
                else:
                    self.l_remaining_time.config(text="--:--")
                self.last_timer_update = now
            silent = int(time.monotonic() - self.last_output_at)
            if silent >= 20:
                self.l_status.config(text=tr("Still running: {activity} (no output for {seconds} s)",
                                             activity=self.last_output_text[:90], seconds=silent), fg=C["amber"])
        self.root.after(60, self._pump)

    @staticmethod
    def _format_timer(seconds: int) -> str:
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"

    def _handle_line(self, line: str) -> None:
        self.last_output_at, self.last_output_text = time.monotonic(), line or self.last_output_text
        if line.startswith("PROGRESS "):
            if self.tracker:
                self.tracker(line)
            return
        if self.running_step == "imdb" and line.startswith("Reading "):
            if self.tracker:
                self.tracker(line)
            return
        self._write(line + "\n", self._tag(line))
        if self.tracker and line.strip():
            self.tracker(line)

    def _finish(self, code: int) -> None:
        key = self.running_step
        self.process = None
        elapsed = int(time.time() - self.started)
        self.l_elapsed_time.config(text=self._format_timer(elapsed))
        self.l_remaining_time.config(text="00:00" if not self.interrupted and code == 0 else "--:--")
        duration = f"{elapsed // 60} min {elapsed % 60:02d} s" if elapsed >= 60 else f"{elapsed} s"
        if self.interrupted:
            self.set_status(key, "error")
            self.bar.finished(False)
            self.l_status.config(text=tr("Interrupted after {duration}.", duration=duration), fg=C["amber"])
            self._write(tr("— interrupted after {duration} —", duration=duration) + "\n", "warn")
        elif code == 0:
            self.set_status(key, "preview" if self.is_preview else "ok")
            if self.is_preview:
                self.previews.add(key)
            self.bar.finished(True)
            self.l_status.config(text=tr("Preview finished in {duration}: nothing was modified.", duration=duration) if self.is_preview else tr("Finished in {duration}.", duration=duration),
                                 fg=C["amber"] if self.is_preview else C["green"])
            self._write(tr("— finished in {duration} —", duration=duration) + "\n", "ok")
            if self.after_success:
                self.after_success()
        else:
            self.set_status(key, "error")
            self.bar.finished(False)
            self.l_status.config(text=tr("Failed (code {code}) after {duration}. Read the console.", code=code, duration=duration), fg=C["red"])
            self._write(tr("— failed (code {code}) —", code=code) + "\n", "err")
        self._lock(False)
        self._save_settings()
        self.refresh_stats()
        if hasattr(self, "history_list") and self.history_list.winfo_exists():
            self.refresh_histories()


def urllib_host(url: str) -> str:
    """"https://www.hallmarkchannel.com/{slug}" -> "hallmarkchannel.com"."""
    return url.split("//", 1)[-1].split("/", 1)[0].removeprefix("www.")


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--film-library-tool":
        # PyInstaller's windowed bootloader has no console streams. The child process still
        # receives stdout/stderr pipes from the GUI, so reconnect those descriptors here.
        if sys.stdout is None:
            sys.stdout = os.fdopen(1, "w", encoding="utf-8", buffering=1, closefd=False)
        if sys.stderr is None:
            sys.stderr = os.fdopen(2, "w", encoding="utf-8", buffering=1, closefd=False)
        tool = sys.argv[2]
        if tool not in TOOL_NAMES:
            raise SystemExit(f"Unknown tool: {tool}")
        sys.argv = [f"{tool}.py", *sys.argv[3:]]
        importlib.import_module(tool).main()
        return
    root = tk.Tk()
    Application(root)
    root.mainloop()


if __name__ == "__main__":
    main()
