# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Step 5 of the interface: classification settings, Wikipedia lists, preview and apply."""

import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from film_library.core import planner
from film_library.core.files import is_inside
from film_library.core.inventory import films_in, is_film_row, read_csv, status_usable, write_csv
from film_library.core.rules import DISNEY_CHANNEL, HALLMARK, ConfigError, Rules, load_choices, save_choices
from film_library.core.tvlists import SOURCES, TvList, list_path, load_lists
from film_library.gui.dialogs import (
    AmbiguousDialog,
    CategoriesDialog,
    GroupEditDialog,
    GroupsDialog,
    SmallSeriesDialog,
)
from film_library.gui.i18n import tr
from film_library.gui.panels import Panel
from film_library.gui.progress import CountTracker
from film_library.gui.session import DATA_FOLDER, Profile
from film_library.gui.theme import C
from film_library.gui.widgets import (
    ChoiceGroup,
    NeonButton,
    NeonCheck,
    PathField,
    TextField,
    csv_types,
    frame,
    label,
)
from film_library.web.channels import CACHE_NAME as SITES_CACHE
from film_library.web.channels import SiteChecker, candidates

LABEL_WIDTH = 24
LIST_TITLES = {"hallmark": "Hallmark list", "disney": "Disney Channel list"}


class OrganizePanel(Panel):
    key, number, title, subtitle = "organize", "5", "Organize", "By studio, genre or TV movie"
    heading = "5 · Organize the films"
    help = (
        "Puts your films into folders. Choose a mode, then do a PREVIEW (nothing is moved) before you APPLY. Leave "
        "the source folder empty to classify all films; choose a folder to create its genre or studio subfolders "
        "inside it, using separate saved rules."
    )

    # -- layout ----------------------------------------------------------------

    def build(self) -> None:
        self.profile = Profile(self.settings)
        self.loading = False
        self.bindings = []  # (variable, path of the setting in the configuration)
        self.mode = self._bound(tk.StringVar(), "mode")
        self.by_studio = self._bound(tk.BooleanVar(), "by_studio")
        self.by_genre = self._bound(tk.BooleanVar(), "by_genre")
        self.tv_separate = self._bound(tk.BooleanVar(), "tv_movies", "separate")
        self.tv_folder = self._bound(tk.StringVar(), "tv_movies", "folder")
        self.tv_other = self._bound(tk.StringVar(), "tv_movies", "other_folder")

        source_help = tr("Empty = all films. A separate classification.json is used for this folder.")
        source = PathField(
            self,
            tr("Classify only this folder"),
            self.settings.classification_source,
            "folder",
            DATA_FOLDER,
            source_help,
        )
        source.pack(fill="x", pady=(0, 8))
        modes = [
            ("standard", tr("Standard: by studio and/or by genre")),
            ("tv_movies", tr("TV movies: Hallmark, Reel One...")),
        ]
        ChoiceGroup(self, modes, self.mode).pack(anchor="w", pady=(0, 8))
        areas = frame(self)
        areas.pack(anchor="w", fill="x")
        areas.columnconfigure(0, weight=1)
        self.standard_area, self.tv_area = frame(areas), frame(areas)
        self.standard_area.grid(row=0, column=0, sticky="w")
        self.tv_area.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self._build_standard_area(self.standard_area)
        self._build_tv_area(self.tv_area)
        self._separator((10, 6))
        self._build_lists()
        self._separator((6, 8))
        self.destination = PathField(
            self,
            tr("Destination folder"),
            self.settings.destination,
            "folder",
            DATA_FOLDER,
            tr("Empty = the films folder."),
        )
        if not self.profile.source:
            self.destination.pack(fill="x", pady=(0, 4))
        self.check("Remove the folders left empty after the move", self.settings.remove_empty)
        self.buttons(("PREVIEW", lambda: self.organize(False), "mauve"), ("APPLY", lambda: self.organize(True), "pink"))

    def _build_standard_area(self, area) -> None:
        self.studios_summary = self._option_row(
            area, "By studio", self.by_studio, ("CHOOSE STUDIOS…", self.choose_studios, "green")
        )
        self.genres_summary = self._option_row(
            area,
            "By genre",
            self.by_genre,
            ("CHOOSE CATEGORIES…", self.choose_categories, "green"),
            ("AMBIGUOUS FILMS…", self.settle_ambiguous, "amber"),
        )
        frame(area).pack()
        NeonCheck(area, tr("Keep TV movies apart (Hallmark, Reel One...)"), self.tv_separate).pack(
            anchor="w", pady=(0, 4)
        )

    def _build_tv_area(self, area) -> None:
        TextField(area, tr("TV movies folder"), self.tv_folder, width=18, label_width=LABEL_WIDTH).pack(
            anchor="w", pady=2
        )
        row = self._row(area, "Productions")
        NeonButton(row, tr("CHOOSE PRODUCTIONS…"), self.choose_productions, "green").pack(side="left")
        self.productions_summary = self._summary(row, padx=10)
        row = self._row(area, "Channel websites")
        self.action(row, "CHECK THE WEBSITES", self.check_sites).pack(side="left")
        NeonButton(row, tr("MAJOR STUDIOS…"), self.choose_major_studios, "green").pack(side="left", padx=10)
        self.sites_summary = self._summary(row)
        row = self._row(area, "Series")
        NeonButton(row, tr("SMALL SERIES…"), self.choose_small_series, "green").pack(side="left")
        self.series_summary = self._summary(row, padx=10)
        self.other_folder = TextField(
            area,
            tr("Other films go to folder"),
            self.tv_other,
            width=18,
            help_text=tr("(empty = they stay where they are)"),
            label_width=LABEL_WIDTH,
        )
        self.other_folder.pack(anchor="w", pady=2)

    def _build_lists(self) -> None:
        heading = tr("Wikipedia lists (tell which films are Hallmark or Disney Channel movies)")
        label(self, heading, font="bold").pack(anchor="w")
        self.list_labels = {}
        for source, title in LIST_TITLES.items():
            row = self._row(self, title)
            download = self.action(row, "DOWNLOAD FROM WIKIPEDIA", lambda source=source: self.download_list(source))
            download.pack(side="left")
            choose = NeonButton(row, tr("CHOOSE A FILE…"), lambda source=source: self.choose_list(source), "pink")
            choose.pack(side="left", padx=10)
            self.list_labels[source] = self._summary(row)

    def _separator(self, pady: tuple) -> None:
        tk.Frame(self, bg=C["line"], height=1).pack(fill="x", pady=pady)

    def _row(self, parent, title: str) -> tk.Frame:
        """A line starting with a label."""
        row = frame(parent)
        row.pack(anchor="w", pady=1)
        label(row, tr(title), "muted", width=LABEL_WIDTH, anchor="w").pack(side="left")
        return row

    def _summary(self, row, **pack_options) -> tk.Label:
        summary = label(row, color="muted")
        summary.pack(side="left", **pack_options)
        return summary

    def _option_row(self, parent, text: str, variable: tk.BooleanVar, *buttons: tuple) -> tk.Label:
        """A check box, its "choose..." buttons and a summary. Returns the summary label."""
        row = frame(parent)
        row.pack(anchor="w", pady=(0, 4), fill="x")
        NeonCheck(row, tr(text), variable).pack(side="left")
        for index, (title, command, color) in enumerate(buttons):
            NeonButton(row, tr(title), command, color).pack(side="left", padx=10 if index == 0 else 0)
        return self._summary(row, padx=10)

    # -- classification settings -----------------------------------------------

    def _bound(self, variable: tk.Variable, *path: str) -> tk.Variable:
        """Link a variable to a setting of the configuration: every change is written there, then saved."""

        def update(*_) -> None:
            if self.loading:
                return
            target = self.profile.config
            for key in path[:-1]:
                target = target[key]
            value = variable.get()
            target[path[-1]] = value.strip() if isinstance(value, str) else value
            self._save()
            self._update_visibility()

        variable.trace_add("write", update)
        self.bindings.append((variable, path))
        return variable

    def reload(self) -> None:
        """Read classification.json and refresh every linked widget."""
        if error := self.profile.load():
            advice = tr(
                "Fix the file (or delete it to start again). Until then, the classification settings are not saved."
            )
            messagebox.showwarning(tr("classification.json needs fixing"), f"{error}\n\n{advice}")
        self.loading = True
        for variable, path in self.bindings:
            value = self.profile.config
            for key in path:
                value = value[key]
            variable.set(value if value is not None else "")
        self.loading = False
        self._update_visibility()
        self._update_summaries()

    def scope_changed(self) -> None:
        source = self.profile.source
        if not self.app.runner.busy and (not source or Path(source).is_dir()):
            self.reload()
        if source:
            self.destination.pack_forget()
        else:
            self.destination.pack(fill="x", pady=(0, 4))

    def _save(self) -> None:
        if error := self.profile.save():
            warning = tr("Warning: classification settings not saved ({error})", error=error)
            self.app.console.write(warning + "\n", "warn")

    def _apply_changes(self, changes: dict) -> None:
        """Called by the choice windows once validated."""
        self.profile.config.update(changes)
        self._save()
        self._update_summaries()

    def _apply_tv_changes(self, **changes) -> None:
        self._apply_changes({"tv_movies": {**self.profile.config["tv_movies"], **changes}})

    def _update_visibility(self) -> None:
        """Only show the settings useful for the chosen mode."""
        tv_mode = self.mode.get() == "tv_movies"
        self.standard_area.grid_remove() if tv_mode else self.standard_area.grid()
        self.tv_area.grid() if tv_mode or self.tv_separate.get() else self.tv_area.grid_remove()
        self.other_folder.pack(anchor="w", pady=2) if tv_mode else self.other_folder.pack_forget()

    def _update_summaries(self) -> None:
        config = self.profile.config
        groups = len(config["studio_groups"])
        self.studios_summary.config(text=tr("{count} group(s)", count=groups) if groups else tr("no group"))
        csv = self.app.csv_path(must_exist=False, quiet=True)
        films = 0
        if csv and csv.is_file():
            try:
                films = planner.statistics(self._in_scope(read_csv(csv)[1]))["films"]
            except (OSError, ValueError):
                pass
        categories = tr("{count} category(ies) · {films} film(s)", count=len(config["categories"]), films=films)
        self.genres_summary.config(text=categories)
        productions = ", ".join(p["name"] for p in config["tv_movies"]["productions"]) or tr("none")
        self.productions_summary.config(text=productions)
        exceptions = len(config["tv_movies"]["series_by_programming"])
        text = tr("{count} exception(s)", count=exceptions) if exceptions else tr("no exception")
        self.series_summary.config(text=text, fg=C["green" if exceptions else "muted"])

    # -- inventory ---------------------------------------------------------------

    def _source(self) -> Path | None:
        return Path(self.profile.source) if self.profile.source else None

    def _in_scope(self, rows: list[dict]) -> list[dict]:
        """The films of the selected source folder, or all rows without one."""
        return films_in(rows, self._source())

    def _rows(self, required=("genres", "studio")) -> list[dict] | None:
        if not (csv := self.app.csv_path()):
            return None
        try:
            columns, rows = read_csv(csv)
        except Exception as error:
            self.app.warn(tr("Cannot read the inventory:\n{error}", error=error))
            return None
        if any(column not in columns for column in required):
            self.app.warn(
                tr("The inventory does not have the genres and studio columns yet: run step 2 (IMDb ID) first.")
            )
            return None
        return rows

    def _scoped_rows(self) -> list[dict] | None:
        rows = self._rows()
        return None if rows is None else self._in_scope(rows)

    # -- choice windows ------------------------------------------------------------

    def choose_studios(self) -> None:
        if (rows := self._scoped_rows()) is None:
            return
        config = self.profile.config

        def other_studios(parent, row: int):
            """Extra options under the groups. Returns a function giving their values."""
            box = frame(parent)
            box.grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
            label(box, tr("Films of the other studios (or with no known studio)"), font="bold").pack(anchor="w")
            choice = tk.StringVar(value=config["other_studios"])
            folder = tk.StringVar(value=config["other_studios_folder"])
            options = [
                ("leave", tr("stay where they are")),
                ("no_studio_folder", tr("no studio folder (by genre only)")),
                ("folder", tr("in the folder:")),
            ]
            ChoiceGroup(box, options, choice).pack(anchor="w")
            TextField(box, "", folder, width=24).pack(anchor="w")
            return lambda: {"other_studios": choice.get(), "other_studios_folder": folder.get().strip()}

        GroupsDialog(
            self.app.root,
            tr("Studio groups"),
            tr(
                'Gather studios under one folder name (e.g. Walt Disney Pictures + Pixar → "Disney"). Studios you do '
                "not list are not given a folder of their own: choose below what happens to their films."
            ),
            config["studio_groups"],
            planner.statistics(rows)["studios"],
            lambda groups, more: self._apply_changes({"studio_groups": groups, **more}),
            extra=other_studios,
        )

    def choose_productions(self) -> None:
        if (rows := self._scoped_rows()) is None:
            return
        GroupsDialog(
            self.app.root,
            tr("TV movie productions"),
            tr(
                "Companies whose films are TV movies (Hallmark, Reel One Entertainment, Johnson Production Group...). "
                "Each production gets its own folder. Films are recognised through the studio column (Wikidata); "
                "Hallmark films are also recognised through the Hallmark list."
            ),
            self.profile.config["tv_movies"]["productions"],
            planner.statistics(rows)["studios"],
            lambda groups, _more: self._apply_tv_changes(productions=groups),
        )

    def choose_major_studios(self) -> None:
        if (rows := self._rows()) is None:
            return
        GroupEditDialog(
            self.app.root,
            tr("Major studios"),
            {"name": "-", "studios": self.profile.config["tv_movies"]["major_studios"]},
            planner.statistics(self._in_scope(rows))["studios"],
            lambda group: self._apply_tv_changes(major_studios=group["studios"]),
            name_editable=False,
            help_text=tr(
                "Films of these studios are never looked up on the channel websites (they are not TV movies "
                "of the productions above). Select the studios to treat as major ones."
            ),
        )

    def choose_categories(self) -> None:
        if (rows := self._scoped_rows()) is None:
            return
        csv = self.app.csv_path()

        def done(changes: dict) -> None:
            self._apply_changes(changes)
            columns, all_rows = read_csv(csv)  # the "Classic" genre is kept up to date in the inventory
            rules = self.profile.rules()
            if rules and planner.sync_classics(self._in_scope(all_rows), rules.classic_votes, rules.classic_rating):
                write_csv(csv, columns, all_rows)
                self.app.console.write(tr('Genre "Classic" updated in the inventory.') + "\n", "ok")
                self.app.refresh_stats()

        CategoriesDialog(self.app.root, self.profile.config, planner.statistics(rows), rows, done)

    def choose_small_series(self) -> None:
        csv = self.app.csv_path()
        hallmark = load_lists(self.profile.config, csv).get(HALLMARK) if csv else None
        if hallmark is None:
            self.app.warn(tr('Download the Hallmark list first (button "Download from Wikipedia").'))
            return
        if (rows := self._rows(("imdb_id",))) is None:
            return
        owned = {}  # series -> names of the films of the inventory
        for film in filter(is_film_row, self._in_scope(rows)):
            entry = hallmark.lookup(film)
            usable = not film.get("origin_path") and status_usable(film["imdb_status"])
            if entry and entry.get("series") and usable:
                owned.setdefault(entry["series"], set()).add(film["name"])
        catalog = hallmark.series_catalog()
        series = {name: {**catalog[name], "owned": len(films)} for name, films in owned.items() if name in catalog}
        if not series:
            self.app.warn(
                tr(
                    "No Hallmark series film found in your inventory.\n\nCheck that step 2 is done, that the "
                    'films are "automatic" or "verified", and that the Hallmark list is downloaded.'
                )
            )
            return

        def done(chosen: list[str], limit: int) -> None:
            self.settings.small_series_limit = limit
            self._apply_tv_changes(series_by_programming=chosen)
            self.settings.save()

        chosen = self.profile.config["tv_movies"]["series_by_programming"]
        SmallSeriesDialog(self.app.root, series, chosen, self.settings.small_series_limit, done)

    # -- Wikipedia lists and channel websites --------------------------------------

    def _list_path(self, source: str) -> Path | None:
        csv = self.app.csv_path(must_exist=False, quiet=True)
        return list_path(self.profile.config, source, csv) if csv else None

    def refresh(self) -> None:
        for source, summary in self.list_labels.items():
            path = self._list_path(source)
            if not path or not path.is_file():
                summary.config(text=tr("not downloaded"), fg=C["amber"])
                continue
            try:
                count = len(TvList.load(path))
                days = f"{(time.time() - path.stat().st_mtime) / 86400:.0f}"
                text = tr("{count} movies · {name} · updated {days} day(s) ago", count=count, name=path.name, days=days)
                summary.config(text=text, fg=C["green"])
            except (ValueError, OSError) as error:
                summary.config(text=str(error), fg=C["red"])
        self.refresh_sites()

    def refresh_sites(self) -> None:
        csv = self.app.csv_path(must_exist=False, quiet=True)
        if not csv or not csv.is_file():
            return
        try:
            count = sum(1 for row in read_csv(csv)[1] if row.get("tv_production"))
        except Exception:
            return
        self.sites_summary.config(text=tr("{count} film(s) identified", count=count) if count else "")

    def download_list(self, source: str, then=None) -> None:
        if not (path := self._list_path(source)):
            return

        def done() -> None:
            self.app.lists_declined = False
            self.refresh()
            if then:
                then()

        arguments = ["tv-lists", "fetch", source, "-o", path]
        self.app.run(self.key, arguments, CountTracker(tr("Wikipedia pages")), after_success=done, on_rail=False)

    def choose_list(self, source: str) -> None:
        if choice := filedialog.askopenfilename(title=tr("Choose a file"), filetypes=csv_types()):
            self.profile.config["tv_movies"][f"{source}_list"] = choice
            self._save()
            self.refresh()

    def _ensure_lists(self) -> bool:
        """Offer to download the lists the settings need. False: a download was started (try again after)."""
        rules, csv = self.profile.rules(), self.app.csv_path(must_exist=False, quiet=True)
        if not rules or not csv or self.app.lists_declined:
            return True
        needed = ["hallmark"] if rules.tv_active else []
        if (rules.by_studio or rules.tv_active) and any(group == DISNEY_CHANNEL for group, _ in rules.studio_groups):
            needed.append("disney")
        missing = [source for source in needed if not list_path(self.profile.config, source, csv).is_file()]
        if not missing:
            return True
        names = ", ".join(tr(SOURCES[source]["production"]) for source in missing)
        if not messagebox.askyesno(
            tr("Wikipedia lists missing"),
            tr(
                "These lists are not downloaded yet: {names}.\n\nWithout them, Hallmark films cannot be sorted by "
                "seasonal programming and series, and Disney Channel Original Movies cannot be told apart from other "
                "Disney films.\n\nYes: download them from Wikipedia now.\nNo: go on without.",
                names=names,
            ),
        ):
            self.app.lists_declined = True
            return True
        then = (lambda: self.download_list(missing[1])) if len(missing) > 1 else None
        self.download_list(missing[0], then)
        return False

    def check_sites(self) -> None:
        csv, rules, rows = self.app.csv_path(), self.profile.rules(), self._rows(("imdb_status",))
        if not csv or not rules or rows is None:
            return
        films = candidates(rows, rules, load_lists(self.profile.config, csv))
        todo = SiteChecker(rules, csv.with_name(SITES_CACHE)).pending(films)
        if not todo:
            messagebox.showinfo(
                tr("Channel websites"), tr("Nothing to look up: every candidate film has already been checked.")
            )
            return
        hosts = (url.split("//", 1)[-1].split("/", 1)[0].removeprefix("www.") for _, url in rules.site_checks)
        if not messagebox.askyesno(
            tr("Check the channel websites"),
            tr(
                "{count} film(s) may be Hallmark or Reel One TV movies. They will be looked up on {sites}, one request "
                "every 2 seconds (about {minutes} minute(s) in total; at most 300 requests per run, so run it again if "
                "needed). Each answer is remembered: a film is never asked twice.\n\nContinue?",
                count=len(todo),
                sites=", ".join(hosts),
                minutes=max(1, round(len(todo) * 2 * 2.3 / 60)),
            ),
        ):
            return
        self.app.run(
            self.key,
            ["tv-sites", "check", csv],
            CountTracker(tr("Films looked up")),
            after_success=self.refresh_sites,
            on_rail=False,
        )

    # -- organizing ----------------------------------------------------------------

    def _plan(self) -> planner.Plan | None:
        """Compute the plan here (moves nothing). Returns None after explaining why it could not."""
        csv, library = self.app.csv_path(), self.app.library_path()
        if not csv or not library:
            return None
        try:
            rules = Rules(self.profile.config)
            if (rows := self._rows()) is None:
                return None
            source = self._source()
            planner.sync_classics(self._in_scope(rows), rules.classic_votes, rules.classic_rating)
            root = source or Path(self.settings.destination.get().strip() or library)
            lists = load_lists(self.profile.config, csv)
            return planner.make_plan(rows, rules, root, lists, load_choices(self.profile.choices_file), source)
        except (ConfigError, ValueError) as error:
            self.app.warn(str(error))
            return None

    def organize(self, apply: bool) -> None:
        csv, library = self.app.csv_path(), self.app.library_path()
        if not csv or not library:
            return
        if not self.profile.editable:
            self.app.warn(
                tr(
                    "classification.json is unreadable: fix it (or delete it), then switch to another CSV or "
                    "restart the interface."
                )
            )
            return
        if not self._ensure_lists():
            return
        source = self._source()
        if source and not (
            source.is_dir() and (source.resolve() == library.resolve() or is_inside(source, library.resolve()))
        ):
            self.app.warn(tr("Choose an existing folder inside the films folder."))
            return
        root = source or Path(self.settings.destination.get().strip() or library)
        arguments = [
            "organize",
            "run",
            csv,
            "--root",
            root,
            "--library",
            library,
            "--config",
            self.profile.file,
            "--choices",
            self.profile.choices_file,
        ]
        if source:
            arguments += ["--source", source]
        if self.settings.remove_empty.get():
            arguments.append("--remove-empty-folders")
        if apply:
            if (plan := self._plan()) is None:
                return
            if plan.ambiguous and not messagebox.askyesno(
                tr("Ambiguous films"),
                tr(
                    "{count} film(s) match several categories of equal priority and will NOT be moved until you choose "
                    '(button "Ambiguous films…").\n\nApply anyway for all the others?',
                    count=len(plan.ambiguous),
                ),
            ):
                return
            if not self.app.confirm_apply(self.key, tr("move")):
                return
            arguments.append("--apply")
        after = None if apply else self._offer_to_settle
        self.app.run(self.key, arguments, preview=not apply, after_success=after)

    def _offer_to_settle(self) -> None:
        """After a preview: if ambiguous films remain, offer to settle them right now."""
        plan = self._plan()
        if (
            plan
            and plan.ambiguous
            and messagebox.askyesno(
                tr("Ambiguous films"),
                tr(
                    "{count} film(s) match several categories of equal priority.\n\nSettle them now?",
                    count=len(plan.ambiguous),
                ),
            )
        ):
            self.settle_ambiguous()

    def settle_ambiguous(self) -> None:
        if (plan := self._plan()) is None:
            return
        if not plan.ambiguous:
            messagebox.showinfo(tr("Ambiguous films"), tr("No ambiguous film with your current settings."))
            return
        file = self.profile.choices_file

        def done(choices: dict) -> None:
            save_choices(file, choices)
            saved = tr("Choices saved in {name}. Run the preview again to see the result.", name=file.name)
            self.app.console.write(saved + "\n", "ok")

        AmbiguousDialog(self.app.root, plan.ambiguous, load_choices(file), done)
