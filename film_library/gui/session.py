# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""What the interface remembers: its settings, and the classification settings being edited."""

import os
import re
import sys
import tkinter as tk
from pathlib import Path

from film_library.core.files import read_json, write_json
from film_library.core.rules import CONFIG_NAME, ConfigError, Rules, load_config, save_config

PACKAGE = Path(__file__).resolve().parents[1]
FROZEN = bool(getattr(sys, "frozen", False))  # standalone executable


def _data_folder() -> Path:
    """Where the settings are kept, and the default inventory: the package folder when run from the
    sources, else the configuration folder of the user."""
    if not FROZEN and (PACKAGE.parent / "pyproject.toml").is_file():
        return PACKAGE
    if sys.platform == "win32":
        folder = Path(os.environ.get("APPDATA", Path.home() / ".config")) / "FilmLibrary"
    else:
        folder = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "film-library"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


DATA_FOLDER = _data_folder()
TITLE_LANGUAGES = {
    "fr": "French", "en": "English", "de": "German", "es": "Spanish", "it": "Italian", "pt": "Portuguese",
    "ja": "Japanese",
}  # fmt: skip


class Settings:
    """gui_settings.json. Most settings are tkinter variables, so that widgets can be bound to them."""

    VARIABLES = {
        "language": "en",
        "library": "",
        "csv": str(DATA_FOLDER / "films.csv"),
        "imdb": str(DATA_FOLDER / "imdb"),
        "classification_source": "",
        "destination": "",
        "retry": False,
        "rename_year": True,
        "studio": True,
        "keep_names": False,
        "remove_empty": False,
    }
    FILE_NAME = "gui_settings.json"

    def __init__(self, steps: list[str]):
        self.file = DATA_FOLDER / self.FILE_NAME
        data = read_json(self.file, {})
        for name, default in self.VARIABLES.items():
            variable = tk.BooleanVar if isinstance(default, bool) else tk.StringVar
            setattr(self, name, variable(value=data.get(name, default)))
        saved = data.get("title_languages", ["fr", "en"])
        self.title_languages = [code for code in saved if code in TITLE_LANGUAGES]  # in the order chosen
        self.small_series_limit = int(data.get("small_series_limit", 5))
        self.statuses = {step: data.get("statuses", {}).get(step, "idle") for step in steps}

    def save(self) -> None:
        data = {name: getattr(self, name).get() for name in self.VARIABLES}
        data["title_languages"] = self.title_languages
        data["small_series_limit"] = self.small_series_limit
        data["statuses"] = {k: "idle" if s in ("running", "error") else s for k, s in self.statuses.items()}
        try:
            write_json(self.file, data, indent=2)
        except OSError:
            pass  # e.g. read-only folder: the settings are simply not remembered


class Profile:
    """The classification.json in use: chosen from the inventory and the "only this folder" field."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.config: dict = {}
        self.editable = True  # False if the file is unreadable: it is not overwritten

    @property
    def source(self) -> str:
        return self.settings.classification_source.get().strip()

    @property
    def file(self) -> Path | None:
        csv = self.settings.csv.get().strip()
        if not csv:
            return None
        if not self.source:
            return Path(csv).with_name(CONFIG_NAME)
        folder = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(self.source).name).strip("._") or "folder"
        return Path(csv).with_name(f"classification_{folder}.json")

    @property
    def choices_file(self) -> Path | None:
        config = self.file
        return config.with_name(f"{config.stem}_choices.json") if config else None

    def load(self) -> str | None:
        """Read the configuration (defaults if absent). Returns what is wrong in the file, if anything."""
        self.editable = True
        file, source = self.file, self.source
        try:
            general = file.with_name(CONFIG_NAME) if file else None
            new_folder_profile = source and file and not file.exists() and general.exists()
            self.config = load_config(general if new_folder_profile else file)
            if new_folder_profile:  # start a folder profile from the general rules, without outer folders
                self.config["movies_folder"] = self.config["series_folder"] = self.config["tv_movies"]["folder"] = ""
            if source and file:
                # The selected folder is the root: leave out the usual outer levels.
                for settings, key, default in (
                    (self.config, "movies_folder", "Movies"),
                    (self.config, "series_folder", "Series"),
                    (self.config["tv_movies"], "folder", "TV Movies"),
                ):
                    if settings[key] == default:
                        settings[key] = ""
                if file.parent.is_dir():
                    save_config(file, self.config)
        except ConfigError as error:
            self.config = load_config(None)
            self.editable = False  # a file the user has to fix is not overwritten
            return str(error)
        return None

    def save(self) -> str | None:
        """Write the configuration. Returns why it could not be done, if it could not."""
        file = self.file
        if not file or not file.parent.is_dir() or not self.editable:
            return None
        try:
            save_config(file, self.config)
        except (ConfigError, OSError) as error:
            return str(error)
        return None

    def rules(self) -> Rules | None:
        try:
            return Rules(self.config)
        except ConfigError:
            return None
