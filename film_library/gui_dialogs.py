"""Windows of the graphical interface: choose studios, categories, productions, settle ambiguous films...

Not meant to be run: used by gui.py. Every window is a small class that inherits from Dialog (title, help
text, footer with CANCEL / SAVE) and hands its result to a `callback(...)` function: a window never writes
the configuration files itself. Everything is chosen from lists (no free typing of rules), which avoids
typos and makes the translation of the interface straightforward.
"""

import tkinter as tk
from collections import Counter, defaultdict
from tkinter import messagebox, ttk

from classification import Rules, count_classics, default_priority, genre_suggestions, merge_defaults
from common import GENRE_CLASSIC, IMDB_GENRES, clean_name
from gui_widgets import C, ChoiceGroup, DropdownMenu, NeonButton, NeonCheck, TextField, scrolling_list
from i18n import tr


class Dialog(tk.Toplevel):
    """Base window: title, help text, central area `body`, and CANCEL / SAVE buttons."""

    def __init__(self, app, title: str, help_text: str, size: str = "1100x760", minimum: tuple[int, int] = (900, 600), parent=None, save_label: str = "SAVE"):
        super().__init__(parent or app.root)
        self.app, self.parent_dialog = app, parent
        self.title(title)
        self.configure(bg=C["bg"])
        self.geometry(size)
        self.minsize(*minimum)
        self.transient(parent or app.root)
        tk.Label(self, text=title, bg=C["bg"], fg=C["mauve"], font=app.f_title).pack(anchor="w", padx=16, pady=(14, 2))
        if help_text:
            tk.Label(self, text=help_text, bg=C["bg"], fg=C["muted"], font=app.f_ui, justify="left", anchor="w",
                     wraplength=int(size.split("x")[0]) - 60).pack(anchor="w", padx=16)
        self.footer = tk.Frame(self, bg=C["bg"])
        self.footer.pack(side="bottom", fill="x", padx=16, pady=12)
        self.body = tk.Frame(self, bg=C["bg"])
        self.body.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        NeonButton(self.footer, tr(save_label), self.save, C["green"], bg=C["bg"], font=app.f_bold).pack(side="right")
        NeonButton(self.footer, tr("CANCEL"), self.destroy, C["pink"], bg=C["bg"], font=app.f_bold).pack(side="right", padx=8)
        try:
            self.grab_set()
        except tk.TclError:  # window not displayed yet on some systems: harmless
            pass

    def destroy(self) -> None:
        parent = self.parent_dialog
        super().destroy()
        if parent is not None and parent.winfo_exists():
            parent.grab_set()  # the window below gets the focus back

    def save(self) -> None:
        raise NotImplementedError

    def heading(self, parent, text: str) -> tk.Label:
        return tk.Label(parent, text=text, bg=C["bg"], fg=C["text"], font=self.app.f_bold, anchor="w")

    def listbox(self, parent, width: int = 40, height: int = 12, multiple: bool = True):
        """List with a scroll bar. Returns (frame to place, Listbox)."""
        frame = tk.Frame(parent, bg=C["panel"], highlightthickness=1, highlightbackground=C["line"])
        box = tk.Listbox(frame, selectmode="extended" if multiple else "browse", width=width, height=height, bg=C["console"], fg=C["text"],
                         font=self.app.f_mono, selectbackground=C["mauve"], selectforeground=C["bg"], relief="flat",
                         highlightthickness=0, activestyle="none", exportselection=False)
        bar = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        return frame, box

    def error(self, message: str) -> None:
        messagebox.showerror(tr("To fix"), message, parent=self)


def _min_films(value: str, default: int) -> int:
    try:
        return max(0, int(value))
    except ValueError:
        return default


def genre_label(genre: str) -> str:
    return tr(genre)


# --------------------------------------------------------------------------
# Groups of studios / productions
# --------------------------------------------------------------------------

class GroupEditDialog(Dialog):
    """Create or edit one group: a name and the studios it gathers (chosen from the studios of the inventory)."""

    def __init__(self, app, parent, title: str, group: dict | None, studio_counts: Counter, callback, name_editable: bool = True, help_text: str = ""):
        super().__init__(app, title, help_text or tr("Name the group, then select the studios it gathers (Ctrl or Shift to select several). A film belongs to the group "
                                                     "when one of its studios contains one of these names as whole words. The name of the group counts as a keyword too, "
                                                     "so a group can even be left without any studio."),
                         size="640x640", minimum=(560, 520), parent=parent, save_label="OK")
        self.counts, self.callback, self.name_editable = studio_counts, callback, name_editable
        self.selected: set[str] = set((group or {}).get("studios", []))
        self.shown: list[str] = []
        self.v_name = tk.StringVar(value=(group or {}).get("name", ""))
        self.v_min = tk.StringVar(value="1")
        if name_editable:
            TextField(self.body, tr("Group name"), self.v_name, app.f_ui, width=30, bg=C["bg"]).pack(anchor="w")
        TextField(self.body, tr("Only studios with at least"), self.v_min, app.f_ui, width=4, help_text=tr("films"), bg=C["bg"]).pack(anchor="w", pady=6)
        frame, self.box = self.listbox(self.body, width=50, height=16)
        frame.pack(fill="both", expand=True)
        self.box.bind("<<ListboxSelect>>", lambda _e: self._remember())
        self.v_min.trace_add("write", lambda *_: self._refresh())
        self._refresh()

    def _remember(self) -> None:
        shown_selected = {self.shown[i] for i in self.box.curselection()}
        self.selected = (self.selected - set(self.shown)) | shown_selected

    def _refresh(self) -> None:
        minimum = _min_films(self.v_min.get(), 1)
        names = {n for n, count in self.counts.items() if count >= minimum} | self.selected
        self.shown = sorted(names, key=lambda n: (-self.counts.get(n, 0), n.lower()))
        self.box.delete(0, "end")
        for index, name in enumerate(self.shown):
            self.box.insert("end", f"{self.counts.get(name, 0):4d}  {name}")
            if name in self.selected:
                self.box.selection_set(index)

    def save(self) -> None:
        name = clean_name(self.v_name.get())
        if not name:
            self.error(tr("Give the group a name."))
            return
        self.callback({"name": name, "studios": sorted(self.selected, key=str.lower)})
        self.destroy()


class GroupsDialog(Dialog):
    """List of groups (order = priority) with Add / Edit / Remove / Up / Down. Used for studio groups and TV productions."""

    def __init__(self, app, title: str, help_text: str, groups: list[dict], studio_counts: Counter, callback, extra=None):
        super().__init__(app, title, help_text, size="900x640", minimum=(760, 520))
        self.groups = [dict(g, studios=list(g["studios"])) for g in groups]
        self.counts, self.callback = studio_counts, callback
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(1, weight=1)
        self.heading(self.body, tr("Groups (the order is the priority)")).grid(row=0, column=0, sticky="w")
        frame, self.box = self.listbox(self.body, width=70, height=12, multiple=False)
        frame.grid(row=1, column=0, sticky="nsew", pady=(2, 8))
        self.box.bind("<Double-Button-1>", lambda _e: self.edit())
        buttons = tk.Frame(self.body, bg=C["bg"])
        buttons.grid(row=1, column=1, sticky="n", padx=(12, 0), pady=(2, 0))
        for label, command in ((tr("ADD…"), self.add), (tr("EDIT…"), self.edit), (tr("REMOVE"), self.remove), (tr("UP"), lambda: self.move(-1)), (tr("DOWN"), lambda: self.move(1))):
            NeonButton(buttons, label, command, C["mauve"], bg=C["bg"], font=app.f_bold).pack(fill="x", pady=3)
        self.get_extra = extra(self.body, row=2) if extra else None
        self._refresh()

    def _refresh(self, select: int | None = None) -> None:
        self.box.delete(0, "end")
        for group in self.groups:
            studios = ", ".join(group["studios"][:4]) + ("…" if len(group["studios"]) > 4 else "")
            self.box.insert("end", f"{group['name']}   —   {studios}")
        if select is not None and self.groups:
            self.box.selection_set(max(0, min(select, len(self.groups) - 1)))

    def _selected(self) -> int | None:
        selection = self.box.curselection()
        return selection[0] if selection else None

    def _open_editor(self, group: dict | None, callback) -> None:
        GroupEditDialog(self.app, self, tr("Group"), group, self.counts, callback)

    def add(self) -> None:
        def added(group):
            self.groups.append(group)
            self._refresh(len(self.groups) - 1)
        self._open_editor(None, added)

    def edit(self) -> None:
        index = self._selected()
        if index is None:
            return

        def edited(group):
            self.groups[index] = group
            self._refresh(index)
        self._open_editor(self.groups[index], edited)

    def remove(self) -> None:
        if (index := self._selected()) is not None:
            del self.groups[index]
            self._refresh(index)

    def move(self, step: int) -> None:
        index = self._selected()
        if index is not None and 0 <= index + step < len(self.groups):
            self.groups[index], self.groups[index + step] = self.groups[index + step], self.groups[index]
            self._refresh(index + step)

    def save(self) -> None:
        self.callback(self.groups, self.get_extra() if self.get_extra else {})
        self.destroy()


# --------------------------------------------------------------------------
# Categories of genres
# --------------------------------------------------------------------------

def _tidy_name(genres: list[str]) -> str:
    return "-".join(genres)


class CategoryEditDialog(Dialog):
    """Create or edit one category: name, genres (selected from a list), match mode and priority."""

    def __init__(self, app, parent, category: dict | None, genre_counts: Counter, callback):
        super().__init__(app, tr("Category"), tr("Select the genres of the category. Priority: 1 is the strongest. When a film matches several categories, the one "
                                                 "with the lowest number wins; if several share it, you decide (ambiguous film)."),
                         size="660x720", minimum=(580, 600), parent=parent, save_label="OK")
        self.counts, self.callback = genre_counts, callback
        category = category or {}
        self.selected: set[str] = set(category.get("genres", []))
        self.shown: list[str] = []
        self.name_touched = bool(category.get("name"))
        self.priority_touched = "priority" in category
        self.v_name = tk.StringVar(value=category.get("name", ""))
        self.v_match = tk.StringVar(value=category.get("match", "any"))
        self.v_priority = tk.StringVar(value=str(category.get("priority", 2)))
        self.v_min = tk.StringVar(value="1")
        name_field = TextField(self.body, tr("Folder name"), self.v_name, app.f_ui, width=30, bg=C["bg"])
        name_field.pack(anchor="w")
        name_field.winfo_children()[1].bind("<Key>", lambda _e: setattr(self, "name_touched", True))
        TextField(self.body, tr("Only genres with at least"), self.v_min, app.f_ui, width=4, help_text=tr("films"), bg=C["bg"]).pack(anchor="w", pady=6)
        frame, self.box = self.listbox(self.body, width=40, height=12)
        frame.pack(fill="both", expand=True)
        self.box.bind("<<ListboxSelect>>", lambda _e: self._selection_changed())
        ChoiceGroup(self.body, [("any", tr("Any of these genres")), ("all", tr("All of these genres (combination)"))], self.v_match, app.f_ui, bg=C["bg"]).pack(anchor="w", pady=(10, 4))
        priority_field = TextField(self.body, tr("Priority"), self.v_priority, app.f_ui, width=4, help_text=tr("1 = strongest"), bg=C["bg"])
        priority_field.pack(anchor="w")
        priority_field.winfo_children()[1].bind("<Key>", lambda _e: setattr(self, "priority_touched", True))
        self.v_min.trace_add("write", lambda *_: self._refresh())
        self.v_match.trace_add("write", lambda *_: self._suggest())
        self._refresh()

    def _remember(self) -> None:
        shown_selected = {self.shown[i] for i in self.box.curselection()}
        self.selected = (self.selected - set(self.shown)) | shown_selected

    def _selection_changed(self) -> None:
        self._remember()
        self._suggest()

    def _suggest(self) -> None:
        """Fill the name and the priority with default values, as long as the user has not typed their own."""
        genres = [g for g in IMDB_GENRES + [GENRE_CLASSIC] if g in self.selected]
        if not self.name_touched:
            self.v_name.set(_tidy_name(genres))
        if not self.priority_touched:
            self.v_priority.set(str(default_priority(genres, self.v_match.get())))

    def _refresh(self) -> None:
        minimum = _min_films(self.v_min.get(), 1)
        names = {g for g, count in self.counts.items() if count >= minimum} | self.selected | {GENRE_CLASSIC}
        self.shown = sorted(names, key=lambda g: (-self.counts.get(g, 0), g))
        self.box.delete(0, "end")
        for index, genre in enumerate(self.shown):
            count = self.counts.get(genre)
            self.box.insert("end", f"{count if count is not None else '-':>4}  {genre_label(genre)}")
            if genre in self.selected:
                self.box.selection_set(index)

    def save(self) -> None:
        name = clean_name(self.v_name.get())
        try:
            priority = int(self.v_priority.get())
            assert priority >= 1
        except (ValueError, AssertionError):
            self.error(tr("The priority must be a whole number, 1 or more."))
            return
        if not name or not self.selected:
            self.error(tr("Give the category a name and select at least one genre."))
            return
        genres = [g for g in IMDB_GENRES + [GENRE_CLASSIC] if g in self.selected]
        self.callback({"name": name, "genres": genres, "match": self.v_match.get(), "priority": priority})
        self.destroy()


class CategoriesDialog(Dialog):
    """The categories (list with Add / Edit / Remove / Up / Down), suggestions from the inventory, and the related options."""

    def __init__(self, app, config: dict, stats: dict, rows: list[dict], callback):
        super().__init__(app, tr("Genre categories"), tr("A film goes to the matching category of strongest priority (1 = strongest). If several categories share "
                                                         "it, the film is ambiguous and you choose. The list order only matters when you ask to take the first category "
                                                         "in case of ambiguity. On the right: the genres of YOUR inventory (double-click to make a category)."),
                         size="1180x820", minimum=(980, 700))
        self.stats, self.rows, self.callback, self.config = stats, rows, callback, config
        self.categories = [dict(c, genres=list(c["genres"])) for c in config["categories"]]
        self.suggestions: list = []
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)

        left = tk.Frame(self.body, bg=C["bg"])
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        self.heading(left, tr("My categories")).grid(row=0, column=0, sticky="w")
        columns = ("name", "genres", "match", "films", "priority")
        self.table = ttk.Treeview(left, columns=columns, show="headings", selectmode="browse", height=11)
        for column, label, width in (("name", tr("Folder"), 150), ("genres", tr("Genres"), 230), ("match", tr("Match"), 110),
                                     ("films", tr("Films"), 70), ("priority", tr("Priority"), 70)):
            self.table.heading(column, text=label)
            self.table.column(column, width=width, anchor="center" if column in {"films", "priority"} else "w")
        self.table.grid(row=1, column=0, sticky="nsew", pady=(2, 6))
        self.table.bind("<Double-Button-1>", lambda _e: self.edit())
        buttons = tk.Frame(left, bg=C["bg"])
        buttons.grid(row=1, column=1, sticky="n", padx=(10, 0), pady=(2, 0))
        for label, command in ((tr("ADD…"), self.add), (tr("EDIT…"), self.edit), (tr("REMOVE"), self.remove), (tr("UP"), lambda: self.move(-1)), (tr("DOWN"), lambda: self.move(1))):
            NeonButton(buttons, label, command, C["mauve"], bg=C["bg"], font=app.f_bold).pack(fill="x", pady=3)

        options = tk.Frame(left, bg=C["bg"])
        options.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.heading(options, tr("If a film matches several categories of equal priority")).grid(row=0, column=0, sticky="w")
        self.v_ambiguity = tk.StringVar(value=config["ambiguity"])
        ChoiceGroup(options, [("ask", tr("ask me")), ("first", tr("take the first one of my list"))], self.v_ambiguity, app.f_ui, bg=C["bg"]).grid(row=1, column=0, sticky="w")

        self.heading(options, tr("Great classics (many votes AND a high rating)")).grid(row=2, column=0, sticky="w", pady=(10, 0))
        classics = config["classics"]
        self.v_votes, self.v_rating = tk.StringVar(value=str(classics["min_votes"])), tk.StringVar(value=str(classics["min_rating"]))
        line = tk.Frame(options, bg=C["bg"])
        line.grid(row=3, column=0, sticky="w", pady=2)
        TextField(line, tr("at least"), self.v_votes, app.f_ui, width=9, help_text=tr("votes   and rating ≥"), bg=C["bg"]).pack(side="left")
        TextField(line, "", self.v_rating, app.f_ui, width=5, bg=C["bg"]).pack(side="left", padx=(0, 10))
        self.l_classics = tk.Label(line, text="", bg=C["bg"], fg=C["green"], font=app.f_ui)
        self.l_classics.pack(side="left")
        tk.Label(options, bg=C["bg"], fg=C["muted"], font=app.f_ui, justify="left", anchor="w", wraplength=680,
                 text=tr('0 votes = off. When you save, the genre "Classic" is added to the genres of these films in your inventory (and removed from the others): '
                         "use it like any genre in your categories.")).grid(row=4, column=0, sticky="w")

        self.heading(options, tr("Folder names")).grid(row=5, column=0, sticky="w", pady=(10, 0))
        self.v_movies, self.v_series, self.v_default = (tk.StringVar(value=config["movies_folder"]), tk.StringVar(value=config["series_folder"]),
                                                        tk.StringVar(value=config["default_category"]))
        names = tk.Frame(options, bg=C["bg"])
        names.grid(row=6, column=0, sticky="w", pady=2)
        TextField(names, tr("Films"), self.v_movies, app.f_ui, width=10, bg=C["bg"]).pack(side="left", padx=(0, 14))
        TextField(names, tr("TV shows"), self.v_series, app.f_ui, width=10, bg=C["bg"]).pack(side="left", padx=(0, 14))
        TextField(names, tr("No category"), self.v_default, app.f_ui, width=10, bg=C["bg"]).pack(side="left")
        for variable in (self.v_votes, self.v_rating):
            variable.trace_add("write", lambda *_: self._count_classics())

        right = tk.Frame(self.body, bg=C["bg"])
        right.grid(row=0, column=1, sticky="ns", padx=(16, 0))
        self.heading(right, tr("Genres of your inventory")).pack(anchor="w")
        self.v_min = tk.StringVar(value="10")
        TextField(right, tr("Only those with at least"), self.v_min, app.f_ui, width=4, help_text=tr("films"), bg=C["bg"]).pack(anchor="w", pady=4)
        frame, self.suggestion_box = self.listbox(right, width=34, height=18)
        frame.pack(fill="both", expand=True)
        self.suggestion_box.bind("<Double-Button-1>", lambda _e: self.add_suggestions())
        NeonButton(right, tr("ADD SELECTION"), self.add_suggestions, C["green"], bg=C["bg"], font=app.f_bold).pack(anchor="w", pady=(8, 0))
        self.v_min.trace_add("write", lambda *_: self._refresh_suggestions())
        self._refresh_table()
        self._refresh_suggestions()
        self._count_classics()

    # -- table
    def _refresh_table(self, select: int | None = None) -> None:
        self.table.delete(*self.table.get_children())
        for index, category in enumerate(self.categories):
            self.table.insert("", "end", iid=str(index), values=(category["name"], ", ".join(genre_label(g) for g in category["genres"]),
                                                                  tr("all of") if category["match"] == "all" else tr("any of"),
                                                                  self._category_count(category), category["priority"]))
        if select is not None and self.categories:
            self.table.selection_set(str(max(0, min(select, len(self.categories) - 1))))

    def _selected(self) -> int | None:
        selection = self.table.selection()
        return int(selection[0]) if selection else None

    def _category_count(self, category: dict) -> int:
        rules = Rules({**self.config, "categories": self.categories})
        count = 0
        for film in self.rows:
            if not film.get("imdb_id", "").strip():
                continue
            if category["name"] in rules.possible_categories(rules.film_genres(film)):
                count += 1
        return count

    def _open_editor(self, category: dict | None, callback) -> None:
        CategoryEditDialog(self.app, self, category, self.stats["genres"], callback)

    def add(self) -> None:
        def added(category):
            self.categories.append(category)
            self._refresh_table(len(self.categories) - 1)
        self._open_editor(None, added)

    def edit(self) -> None:
        index = self._selected()
        if index is None:
            return

        def edited(category):
            self.categories[index] = category
            self._refresh_table(index)
        self._open_editor(self.categories[index], edited)

    def remove(self) -> None:
        if (index := self._selected()) is not None:
            del self.categories[index]
            self._refresh_table(index)

    def move(self, step: int) -> None:
        index = self._selected()
        if index is not None and 0 <= index + step < len(self.categories):
            self.categories[index], self.categories[index + step] = self.categories[index + step], self.categories[index]
            self._refresh_table(index + step)

    # -- suggestions
    def _refresh_suggestions(self) -> None:
        self.suggestions = genre_suggestions(self.stats, _min_films(self.v_min.get(), 10))
        self.suggestion_box.delete(0, "end")
        for genres, count in self.suggestions:
            self.suggestion_box.insert("end", f"{count:4d}  {' + '.join(genre_label(g) for g in genres)}")

    def add_suggestions(self) -> None:
        for index in self.suggestion_box.curselection():
            genres = list(self.suggestions[index][0])
            match = "all" if len(genres) > 1 else "any"
            if not any(set(c["genres"]) == set(genres) and c["match"] == match for c in self.categories):
                self.categories.append({"name": clean_name(_tidy_name(genres)), "genres": genres, "match": match, "priority": default_priority(genres, match)})
        self._refresh_table(len(self.categories) - 1)

    def _count_classics(self) -> None:
        try:
            count = count_classics(self.rows, int(self.v_votes.get() or 0), float(self.v_rating.get().replace(",", ".") or 0))
            self.l_classics.config(text=tr("→ {count} film(s) in your inventory", count=count))
        except ValueError:
            self.l_classics.config(text="")

    def save(self) -> None:
        changes = {
            "categories": self.categories, "ambiguity": self.v_ambiguity.get(), "movies_folder": self.v_movies.get().strip(),
            "series_folder": self.v_series.get().strip(), "default_category": self.v_default.get().strip(),
            "classics": {"min_votes": self.v_votes.get().strip() or 0, "min_rating": self.v_rating.get().strip().replace(",", ".") or 0},
        }
        try:
            Rules(merge_defaults(changes))
        except ValueError as error:
            self.error(str(error))
            return
        self.callback(changes)
        self.destroy()


# --------------------------------------------------------------------------
# Ambiguous films
# --------------------------------------------------------------------------

UNDECIDED = "(to choose)"
LIKE_GROUP = "(like the group)"


class AmbiguousDialog(Dialog):
    """Settle the films that match several categories of equal priority: one choice per genre combination, or film by film."""

    def __init__(self, app, ambiguous: list, choices: dict, callback):
        super().__init__(app, tr("Ambiguous films"), tr("These films match several categories of equal priority. They are grouped by genre combination: one choice settles the whole "
                                                        'group (and is remembered for future films with the same combination). Click "show films" to make an exception film by film.'))
        self.choices, self.callback = choices, callback
        groups: dict[str, list] = defaultdict(list)
        for item in ambiguous:
            groups[item.signature].append(item)
        self.group_vars: dict[str, tk.StringVar] = {}
        self.film_vars: dict[str, tk.StringVar] = {}
        self.heading(self.body, tr("{films} ambiguous film(s) · {groups} genre combination(s)", films=len(ambiguous), groups=len(groups))).pack(anchor="w")
        frame, inner = scrolling_list(self.body)
        frame.pack(fill="both", expand=True, pady=(4, 0))
        for signature, films in sorted(groups.items(), key=lambda t: -len(t[1])):
            self._add_group(inner, signature, films)

    def _add_group(self, parent, signature: str, films: list) -> None:
        app, candidates = self.app, films[0].candidates
        box = tk.Frame(parent, bg=C["panel"])
        box.pack(fill="x", padx=8, pady=5)
        header = tk.Frame(box, bg=C["panel"])
        header.pack(fill="x")
        genres = ", ".join(genre_label(g) for g in [x.strip() for x in films[0].genres.split(",")])
        tk.Label(header, text=genres, bg=C["panel"], fg=C["pink"], font=app.f_bold, anchor="w", width=36).pack(side="left")
        tk.Label(header, text=tr("{count} film(s)   → for all:", count=len(films)), bg=C["panel"], fg=C["muted"], font=app.f_ui, anchor="w", width=24).pack(side="left")
        remembered = self.choices["groups"].get(signature)
        var = tk.StringVar(value=remembered if remembered in candidates else tr(UNDECIDED))
        self.group_vars[signature] = var
        DropdownMenu(header, var, [tr(UNDECIDED)] + candidates, app.f_ui, width=24).pack(side="left", padx=8)
        detail = tk.Frame(box, bg=C["panel"])
        state = {"open": False}
        toggle = tk.Label(header, text=tr("show films ▸"), bg=C["panel"], fg=C["mauve"], font=app.f_ui, cursor="hand2")
        toggle.pack(side="right", padx=8)

        def switch(_event=None):
            state["open"] = not state["open"]
            toggle.config(text=tr("hide ▾") if state["open"] else tr("show films ▸"))
            detail.pack(fill="x", padx=14, pady=(4, 2)) if state["open"] else detail.pack_forget()
        toggle.bind("<Button-1>", switch)

        for item in films:
            imdb_id = item.film["imdb_id"]
            remembered_film = self.choices["films"].get(imdb_id)
            film_var = tk.StringVar(value=remembered_film if remembered_film in candidates else tr(LIKE_GROUP))
            self.film_vars[imdb_id] = film_var
            line = tk.Frame(detail, bg=C["panel"])
            line.pack(fill="x", pady=1)
            tk.Label(line, text=item.film["name"], bg=C["panel"], fg=C["text"], font=app.f_ui, anchor="w").pack(side="left")
            DropdownMenu(line, film_var, [tr(LIKE_GROUP)] + candidates, app.f_ui, width=24).pack(side="right")

    def save(self) -> None:
        for signature, var in self.group_vars.items():
            if var.get() == tr(UNDECIDED):
                self.choices["groups"].pop(signature, None)
            else:
                self.choices["groups"][signature] = var.get()
        for imdb_id, var in self.film_vars.items():
            if var.get() == tr(LIKE_GROUP):
                self.choices["films"].pop(imdb_id, None)
            else:
                self.choices["films"][imdb_id] = var.get()
        self.callback(self.choices)
        self.destroy()


# --------------------------------------------------------------------------
# Small Hallmark series
# --------------------------------------------------------------------------

class SmallSeriesDialog(Dialog):
    """Choose the small series to sort by seasonal programming instead of Series/<name>/."""

    def __init__(self, app, series: dict, chosen: list[str], size_limit: int, callback):
        super().__init__(app, tr("Small series: Series/ or programming?"),
                         tr("Series present in YOUR inventory. Tick those whose films must go into the folder of their seasonal programming (like stand-alone films). "
                            "Unticked series stay in Series/<series name>/."), size="780x660", minimum=(700, 520))
        self.series, self.callback, self.shown = series, callback, []
        self.checks = {name: tk.BooleanVar(value=name in chosen) for name in series}
        top = tk.Frame(self.body, bg=C["bg"])
        top.pack(fill="x", pady=(0, 8))
        self.v_size = tk.StringVar(value=str(size_limit))
        TextField(top, tr("Series of"), self.v_size, app.f_ui, width=4, help_text=tr("films or fewer (in total)"), bg=C["bg"]).pack(side="left")
        self.l_count = tk.Label(top, text="", bg=C["bg"], fg=C["muted"], font=app.f_ui)
        self.l_count.pack(side="right")
        frame, self.inner = scrolling_list(self.body)
        frame.pack(fill="both", expand=True)
        NeonButton(self.footer, tr("TICK ALL"), lambda: self._all(True), C["mauve"], bg=C["bg"], font=app.f_bold).pack(side="left")
        NeonButton(self.footer, tr("UNTICK ALL"), lambda: self._all(False), C["muted"], bg=C["bg"], font=app.f_bold).pack(side="left", padx=8)
        self.v_size.trace_add("write", lambda *_: self._refresh())
        self._refresh()

    def _refresh(self) -> None:
        try:
            limit = max(1, int(self.v_size.get()))
        except ValueError:
            return
        for child in self.inner.winfo_children():
            child.destroy()
        self.shown = sorted((n for n, i in self.series.items() if i["films"] <= limit), key=lambda n: (self.series[n]["films"], n.lower()))
        for name in self.shown:
            info = self.series[name]
            target = max(info["programmations"], key=info["programmations"].get) if info["programmations"] else tr("no programming: would stay in Series/")
            NeonCheck(self.inner, tr("{name}   ({owned} in your library · {total} in total)", name=name, owned=info["owned"], total=info["films"]), self.checks[name], self.app.f_ui, f"→ {target}").pack(anchor="w", padx=12, pady=4)
        self.l_count.config(text=tr("{shown} shown out of {total} series of your inventory", shown=len(self.shown), total=len(self.series)))

    def _all(self, state: bool) -> None:
        for name in self.shown:
            self.checks[name].set(state)

    def save(self) -> None:
        try:
            limit = max(1, int(self.v_size.get()))
        except ValueError:
            limit = 5
        self.callback(sorted(n for n, v in self.checks.items() if v.get() and n in set(self.shown)), limit)
        self.destroy()
