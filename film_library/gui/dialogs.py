# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The choice windows: studios, categories, productions, ambiguous films, small series.

A window never writes a file: it hands its result to a callback. Rules are chosen from lists, not typed.
"""

import tkinter as tk
from collections import Counter, defaultdict
from tkinter import messagebox, ttk

from film_library.core.naming import clean_name, split_list
from film_library.core.planner import GENRE_CLASSIC, GENRES, count_classics, genre_suggestions
from film_library.core.rules import Rules, default_priority, merge_defaults
from film_library.gui.i18n import tr
from film_library.gui.theme import C
from film_library.gui.widgets import (
    ChoiceGroup,
    DropdownMenu,
    NeonButton,
    NeonCheck,
    TextField,
    add_scrollbar,
    bordered,
    frame,
    label,
    listbox,
    scrolling_area,
)


def _int(text: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(text))
    except ValueError:
        return default


class Dialog(tk.Toplevel):
    """Base window: title, help text, central area `body`, and CANCEL / SAVE buttons."""

    def __init__(
        self,
        parent,
        title: str,
        help_text: str,
        size: str = "1100x760",
        minimum: tuple[int, int] = (900, 600),
        save_label: str = "SAVE",
    ):
        super().__init__(parent, bg=C["bg"])
        self.title(title)
        self.geometry(size)
        self.minsize(*minimum)
        self.transient(parent)
        label(self, title, "mauve", "title").pack(anchor="w", padx=16, pady=(14, 2))
        width = int(size.split("x")[0]) - 60
        label(self, help_text, "muted", justify="left", anchor="w", wraplength=width).pack(anchor="w", padx=16)
        self.footer = frame(self)
        self.footer.pack(side="bottom", fill="x", padx=16, pady=12)
        self.body = frame(self)
        self.body.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        NeonButton(self.footer, tr(save_label), self.save, "green").pack(side="right")
        NeonButton(self.footer, tr("CANCEL"), self.destroy, "pink").pack(side="right", padx=8)
        try:
            self.grab_set()
        except tk.TclError:  # window not displayed yet on some systems: harmless
            pass

    def destroy(self) -> None:
        parent = self.master
        super().destroy()
        if isinstance(parent, Dialog) and parent.winfo_exists():
            parent.grab_set()  # the window below gets the focus back

    def save(self) -> None:
        raise NotImplementedError

    def error(self, message: str) -> None:
        messagebox.showerror(tr("To fix"), message, parent=self)


def _heading(parent, text: str) -> tk.Label:
    return label(parent, text, font="bold", anchor="w")


def _scrolled_list(parent, width: int, height: int, multiple: bool = True) -> tuple[tk.Frame, tk.Listbox]:
    """A list with a scroll bar. Returns (frame to place, list)."""
    box = bordered(parent)
    items = listbox(
        box,
        selectmode="extended" if multiple else "browse",
        width=width,
        height=height,
        selectforeground=C["bg"],
        highlightthickness=0,
    )
    add_scrollbar(items, fill="both", expand=True)
    return box, items


class FilteredSelection(tk.Frame):
    """Multiple selection among counted names, hiding the rare ones. Hidden names stay selected."""

    def __init__(
        self, parent, text: str, counts: Counter, selected, line, width: int, height: int, always=(), on_change=None
    ):
        super().__init__(parent, bg=parent["bg"])
        self.counts, self.selected, self.line, self.always = counts, set(selected), line, set(always)
        self.shown: list[str] = []
        self.on_change = on_change
        self.minimum = tk.StringVar(value="1")
        TextField(self, text, self.minimum, width=4, help_text=tr("films")).pack(anchor="w", pady=6)
        box, self.list = _scrolled_list(self, width, height)
        box.pack(fill="both", expand=True)
        self.list.bind("<<ListboxSelect>>", lambda _e: self._remember())
        self.minimum.trace_add("write", lambda *_: self.refresh())
        self.refresh()

    def _remember(self) -> None:
        chosen = {self.shown[i] for i in self.list.curselection()}
        self.selected = (self.selected - set(self.shown)) | chosen
        if self.on_change:
            self.on_change()

    def refresh(self) -> None:
        minimum = _int(self.minimum.get(), 1)
        names = {name for name, count in self.counts.items() if count >= minimum} | self.selected | self.always
        self.shown = sorted(names, key=lambda name: (-self.counts.get(name, 0), name.lower()))
        self.list.delete(0, "end")
        for index, name in enumerate(self.shown):
            self.list.insert("end", self.line(name, self.counts.get(name)))
            if name in self.selected:
                self.list.selection_set(index)


class ListEditor:
    """ADD / EDIT / REMOVE / UP / DOWN buttons acting on a list of items.

    view(): (re)display the items. selected() -> index or None. select(index). edit(item or None, done).
    """

    def __init__(self, parent, items: list, view, selected, select, edit):
        self.items, self.view, self.selected, self.select, self.edit_item = items, view, selected, select, edit
        self.buttons = frame(parent)
        for text, command in (
            ("ADD…", self.add),
            ("EDIT…", self.edit),
            ("REMOVE", self.remove),
            ("UP", lambda: self.move(-1)),
            ("DOWN", lambda: self.move(1)),
        ):
            NeonButton(self.buttons, tr(text), command).pack(fill="x", pady=3)

    def refresh(self, index: int | None = None) -> None:
        self.view()
        if index is not None and self.items:
            self.select(max(0, min(index, len(self.items) - 1)))

    def add(self) -> None:
        def added(item) -> None:
            self.items.append(item)
            self.refresh(len(self.items) - 1)

        self.edit_item(None, added)

    def edit(self) -> None:
        if (index := self.selected()) is None:
            return

        def edited(item) -> None:
            self.items[index] = item
            self.refresh(index)

        self.edit_item(self.items[index], edited)

    def remove(self) -> None:
        if (index := self.selected()) is not None:
            del self.items[index]
            self.refresh(index)

    def move(self, step: int) -> None:
        index = self.selected()
        if index is not None and 0 <= index + step < len(self.items):
            self.items[index], self.items[index + step] = self.items[index + step], self.items[index]
            self.refresh(index + step)


# -- groups of studios / productions ----------------------------------------


class GroupEditDialog(Dialog):
    """One group: a name and the studios it gathers (chosen among those of the inventory)."""

    def __init__(
        self,
        parent,
        title: str,
        group: dict | None,
        studio_counts: Counter,
        callback,
        name_editable: bool = True,
        help_text: str = "",
    ):
        help_text = help_text or tr(
            "Name the group, then select the studios it gathers (Ctrl or Shift to select several). A film belongs "
            "to the group when one of its studios contains one of these names as whole words. The name of the group "
            "counts as a keyword too, so a group can even be left without any studio."
        )
        super().__init__(parent, title, help_text, size="640x640", minimum=(560, 520), save_label="OK")
        group = group or {}
        self.callback = callback
        self.name = tk.StringVar(value=group.get("name", ""))
        if name_editable:
            TextField(self.body, tr("Group name"), self.name, width=30).pack(anchor="w")
        self.studios = FilteredSelection(
            self.body,
            tr("Only studios with at least"),
            studio_counts,
            group.get("studios", []),
            lambda name, count: f"{count or 0:4d}  {name}",
            width=50,
            height=16,
        )
        self.studios.pack(fill="both", expand=True)

    def save(self) -> None:
        if not (name := clean_name(self.name.get())):
            self.error(tr("Give the group a name."))
            return
        self.callback({"name": name, "studios": sorted(self.studios.selected, key=str.lower)})
        self.destroy()


class GroupsDialog(Dialog):
    """List of groups (order = priority). Used for the studio groups and the TV productions."""

    def __init__(
        self, parent, title: str, help_text: str, groups: list[dict], studio_counts: Counter, callback, extra=None
    ):
        super().__init__(parent, title, help_text, size="900x640", minimum=(760, 520))
        self.groups = [dict(group, studios=list(group["studios"])) for group in groups]
        self.counts, self.callback = studio_counts, callback
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(1, weight=1)
        _heading(self.body, tr("Groups (the order is the priority)")).grid(row=0, column=0, sticky="w")
        box, self.list = _scrolled_list(self.body, width=70, height=12, multiple=False)
        box.grid(row=1, column=0, sticky="nsew", pady=(2, 8))
        editor = ListEditor(
            self.body,
            self.groups,
            self._show,
            selected=lambda: next(iter(self.list.curselection()), None),
            select=self.list.selection_set,
            edit=lambda group, done: GroupEditDialog(self, tr("Group"), group, self.counts, done),
        )
        editor.buttons.grid(row=1, column=1, sticky="n", padx=(12, 0), pady=(2, 0))
        self.list.bind("<Double-Button-1>", lambda _e: editor.edit())
        self.get_extra = extra(self.body, row=2) if extra else dict
        editor.refresh()

    def _show(self) -> None:
        self.list.delete(0, "end")
        for group in self.groups:
            studios = ", ".join(group["studios"][:4]) + ("…" if len(group["studios"]) > 4 else "")
            self.list.insert("end", f"{group['name']}   —   {studios}")

    def save(self) -> None:
        self.callback(self.groups, self.get_extra())
        self.destroy()


# -- categories of genres ----------------------------------------------------


class CategoryEditDialog(Dialog):
    """One category: name, genres, match mode and priority."""

    def __init__(self, parent, category: dict | None, genre_counts: Counter, callback):
        help_text = tr(
            "Select the genres of the category. Priority: 1 is the strongest. When a film matches several "
            "categories, the one with the lowest number wins; if several share it, you decide (ambiguous film)."
        )
        super().__init__(parent, tr("Category"), help_text, size="660x720", minimum=(580, 600), save_label="OK")
        category = category or {}
        self.callback = callback
        self.name_touched, self.priority_touched = bool(category.get("name")), "priority" in category
        self.name = tk.StringVar(value=category.get("name", ""))
        self.match = tk.StringVar(value=category.get("match", "any"))
        self.priority = tk.StringVar(value=str(category.get("priority", 2)))
        name_field = TextField(self.body, tr("Folder name"), self.name, width=30)
        name_field.pack(anchor="w")
        name_field.entry.bind("<Key>", lambda _e: setattr(self, "name_touched", True))
        self.genres = FilteredSelection(
            self.body,
            tr("Only genres with at least"),
            genre_counts,
            category.get("genres", []),
            lambda genre, count: f"{'-' if count is None else count:>4}  {tr(genre)}",
            width=40,
            height=12,
            always=[GENRE_CLASSIC],
            on_change=self._suggest,
        )
        self.genres.pack(fill="both", expand=True)
        matches = [("any", tr("Any of these genres")), ("all", tr("All of these genres (combination)"))]
        ChoiceGroup(self.body, matches, self.match).pack(anchor="w", pady=(10, 4))
        priority_field = TextField(self.body, tr("Priority"), self.priority, width=4, help_text=tr("1 = strongest"))
        priority_field.pack(anchor="w")
        priority_field.entry.bind("<Key>", lambda _e: setattr(self, "priority_touched", True))
        self.match.trace_add("write", lambda *_: self._suggest())

    def _chosen(self) -> list[str]:
        return [genre for genre in GENRES if genre in self.genres.selected]

    def _suggest(self) -> None:
        """Default name and priority, as long as the user has not typed their own."""
        genres = self._chosen()
        if not self.name_touched:
            self.name.set("-".join(genres))
        if not self.priority_touched:
            self.priority.set(str(default_priority(genres, self.match.get())))

    def save(self) -> None:
        priority = _int(self.priority.get(), 0)
        if priority < 1:
            self.error(tr("The priority must be a whole number, 1 or more."))
            return
        name = clean_name(self.name.get())
        if not name or not self.genres.selected:
            self.error(tr("Give the category a name and select at least one genre."))
            return
        self.callback({"name": name, "genres": self._chosen(), "match": self.match.get(), "priority": priority})
        self.destroy()


class CategoriesDialog(Dialog):
    """The categories, suggestions from the inventory, and the related options."""

    def __init__(self, parent, config: dict, stats: dict, rows: list[dict], callback):
        help_text = tr(
            "A film goes to the matching category of strongest priority (1 = strongest). If several categories "
            "share it, the film is ambiguous and you choose. The list order only matters when you ask to take the "
            "first category in case of ambiguity. On the right: the genres of YOUR inventory (double-click to make "
            "a category)."
        )
        super().__init__(parent, tr("Genre categories"), help_text, size="1180x820", minimum=(980, 700))
        self.stats, self.rows, self.callback, self.config = stats, rows, callback, config
        self.categories = [dict(category, genres=list(category["genres"])) for category in config["categories"]]
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        left = frame(self.body)
        left.grid(row=0, column=0, sticky="nsew")
        self._build_table(left)
        self._build_options(left)
        right = frame(self.body)
        right.grid(row=0, column=1, sticky="ns", padx=(16, 0))
        self._build_suggestions(right)
        self.editor.refresh()
        self._show_suggestions()
        self._count_classics()

    def _build_table(self, parent) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        _heading(parent, tr("My categories")).grid(row=0, column=0, sticky="w")
        columns = {
            "name": ("Folder", 150),
            "genres": ("Genres", 230),
            "match": ("Match", 110),
            "films": ("Films", 70),
            "priority": ("Priority", 70),
        }
        self.table = ttk.Treeview(parent, columns=list(columns), show="headings", selectmode="browse", height=11)
        for column, (title, width) in columns.items():
            self.table.heading(column, text=tr(title))
            self.table.column(column, width=width, anchor="center" if column in ("films", "priority") else "w")
        self.table.grid(row=1, column=0, sticky="nsew", pady=(2, 6))
        self.editor = ListEditor(
            parent,
            self.categories,
            self._show_table,
            selected=lambda: next((int(item) for item in self.table.selection()), None),
            select=lambda index: self.table.selection_set(str(index)),
            edit=lambda category, done: CategoryEditDialog(self, category, self.stats["genres"], done),
        )
        self.editor.buttons.grid(row=1, column=1, sticky="n", padx=(10, 0), pady=(2, 0))
        self.table.bind("<Double-Button-1>", lambda _e: self.editor.edit())

    def _build_options(self, parent) -> None:
        options = frame(parent)
        options.grid(row=2, column=0, columnspan=2, sticky="ew")
        _heading(options, tr("If a film matches several categories of equal priority")).grid(
            row=0, column=0, sticky="w"
        )
        self.ambiguity = tk.StringVar(value=self.config["ambiguity"])
        answers = [("ask", tr("ask me")), ("first", tr("take the first one of my list"))]
        ChoiceGroup(options, answers, self.ambiguity).grid(row=1, column=0, sticky="w")

        heading = _heading(options, tr("Great classics (many votes AND a high rating)"))
        heading.grid(row=2, column=0, sticky="w", pady=(10, 0))
        self.votes = tk.StringVar(value=str(self.config["classics"]["min_votes"]))
        self.rating = tk.StringVar(value=str(self.config["classics"]["min_rating"]))
        line = frame(options)
        line.grid(row=3, column=0, sticky="w", pady=2)
        TextField(line, tr("at least"), self.votes, width=9, help_text=tr("votes   and rating ≥")).pack(side="left")
        TextField(line, "", self.rating, width=5).pack(side="left", padx=(0, 10))
        self.classics = label(line, color="green")
        self.classics.pack(side="left")
        explanation = tr(
            '0 votes = off. When you save, the genre "Classic" is added to the genres of these films in your '
            "inventory (and removed from the others): use it like any genre in your categories."
        )
        note = label(options, explanation, "muted", justify="left", anchor="w", wraplength=680)
        note.grid(row=4, column=0, sticky="w")
        for variable in (self.votes, self.rating):
            variable.trace_add("write", lambda *_: self._count_classics())

        _heading(options, tr("Folder names")).grid(row=5, column=0, sticky="w", pady=(10, 0))
        names = frame(options)
        names.grid(row=6, column=0, sticky="w", pady=2)
        self.folders = {}
        for key, title, gap in (
            ("movies_folder", "Films", 14),
            ("series_folder", "TV shows", 14),
            ("default_category", "No category", 0),
        ):
            self.folders[key] = tk.StringVar(value=self.config[key])
            TextField(names, tr(title), self.folders[key], width=10).pack(side="left", padx=(0, gap))

    def _build_suggestions(self, parent) -> None:
        _heading(parent, tr("Genres of your inventory")).pack(anchor="w")
        self.minimum = tk.StringVar(value="10")
        field = TextField(parent, tr("Only those with at least"), self.minimum, width=4, help_text=tr("films"))
        field.pack(anchor="w", pady=4)
        box, self.suggestion_list = _scrolled_list(parent, width=34, height=18)
        box.pack(fill="both", expand=True)
        self.suggestion_list.bind("<Double-Button-1>", lambda _e: self.add_suggestions())
        button = NeonButton(parent, tr("ADD SELECTION"), self.add_suggestions, "green")
        button.pack(anchor="w", pady=(8, 0))
        self.minimum.trace_add("write", lambda *_: self._show_suggestions())

    def _show_table(self) -> None:
        self.table.delete(*self.table.get_children())
        rules = Rules({**self.config, "categories": self.categories})
        counts = Counter()
        for film in self.rows:
            if film.get("imdb_id", "").strip():
                counts.update(rules.possible_categories(rules.film_genres(film)))
        for index, category in enumerate(self.categories):
            values = (
                category["name"],
                ", ".join(tr(genre) for genre in category["genres"]),
                tr("all of") if category["match"] == "all" else tr("any of"),
                counts[category["name"]],
                category["priority"],
            )
            self.table.insert("", "end", iid=str(index), values=values)

    def _show_suggestions(self) -> None:
        self.suggestions = genre_suggestions(self.stats, _int(self.minimum.get(), 10))
        self.suggestion_list.delete(0, "end")
        for genres, count in self.suggestions:
            self.suggestion_list.insert("end", f"{count:4d}  {' + '.join(tr(genre) for genre in genres)}")

    def add_suggestions(self) -> None:
        for index in self.suggestion_list.curselection():
            genres = list(self.suggestions[index][0])
            match = "all" if len(genres) > 1 else "any"
            if not any(set(c["genres"]) == set(genres) and c["match"] == match for c in self.categories):
                priority = default_priority(genres, match)
                name = clean_name("-".join(genres))
                self.categories.append({"name": name, "genres": genres, "match": match, "priority": priority})
        self.editor.refresh(len(self.categories) - 1)

    def _count_classics(self) -> None:
        try:
            votes, rating = int(self.votes.get() or 0), float(self.rating.get().replace(",", ".") or 0)
        except ValueError:
            self.classics.config(text="")
            return
        count = count_classics(self.rows, votes, rating)
        self.classics.config(text=tr("→ {count} film(s) in your inventory", count=count))

    def save(self) -> None:
        changes = {
            "categories": self.categories,
            "ambiguity": self.ambiguity.get(),
            **{key: variable.get().strip() for key, variable in self.folders.items()},
            "classics": {
                "min_votes": self.votes.get().strip() or 0,
                "min_rating": self.rating.get().strip().replace(",", ".") or 0,
            },
        }
        try:
            Rules(merge_defaults(changes))
        except ValueError as error:
            self.error(str(error))
            return
        self.callback(changes)
        self.destroy()


# -- ambiguous films ----------------------------------------------------------

UNDECIDED = "(to choose)"
LIKE_GROUP = "(like the group)"


class AmbiguousDialog(Dialog):
    """Settle the ambiguous films: one choice per genre combination, or film by film."""

    def __init__(self, parent, ambiguous: list, choices: dict, callback):
        help_text = tr(
            "These films match several categories of equal priority. They are grouped by genre combination: one "
            "choice settles the whole group (and is remembered for future films with the same combination). Click "
            '"show films" to make an exception film by film.'
        )
        super().__init__(parent, tr("Ambiguous films"), help_text)
        self.choices, self.callback = choices, callback
        groups = defaultdict(list)
        for item in ambiguous:
            groups[item.signature].append(item)
        # One (answers to update, key, variable, "no choice" text) per drop-down menu.
        self.answers: list[tuple[dict, str, tk.StringVar, str]] = []
        summary = tr(
            "{films} ambiguous film(s) · {groups} genre combination(s)", films=len(ambiguous), groups=len(groups)
        )
        _heading(self.body, summary).pack(anchor="w")
        outer, _, inner = scrolling_area(self.body)
        outer.pack(fill="both", expand=True, pady=(4, 0))
        for signature, films in sorted(groups.items(), key=lambda group: -len(group[1])):
            self._add_group(inner, signature, films)

    def _menu(self, parent, answers: dict, key: str, candidates: list, default: str) -> DropdownMenu:
        remembered = answers.get(key)
        variable = tk.StringVar(value=remembered if remembered in candidates else tr(default))
        self.answers.append((answers, key, variable, default))
        return DropdownMenu(parent, variable, [tr(default), *candidates])

    def _add_group(self, parent, signature: str, films: list) -> None:
        candidates = films[0].candidates
        box = frame(parent)
        box.pack(fill="x", padx=8, pady=5)
        header = frame(box)
        header.pack(fill="x")
        genres = ", ".join(tr(genre) for genre in split_list(films[0].genres))
        label(header, genres, "pink", "bold", anchor="w", width=36).pack(side="left")
        count = tr("{count} film(s)   → for all:", count=len(films))
        label(header, count, "muted", anchor="w", width=24).pack(side="left")
        self._menu(header, self.choices["groups"], signature, candidates, UNDECIDED).pack(side="left", padx=8)
        detail = frame(box)
        toggle = label(header, tr("show films ▸"), "mauve", cursor="hand2")
        toggle.pack(side="right", padx=8)

        def switch(_event=None) -> None:
            opening = not detail.winfo_manager()
            toggle.config(text=tr("hide ▾") if opening else tr("show films ▸"))
            detail.pack(fill="x", padx=14, pady=(4, 2)) if opening else detail.pack_forget()

        toggle.bind("<Button-1>", switch)
        for item in films:
            line = frame(detail)
            line.pack(fill="x", pady=1)
            label(line, item.film["name"], anchor="w").pack(side="left")
            menu = self._menu(line, self.choices["films"], item.film["imdb_id"], candidates, LIKE_GROUP)
            menu.pack(side="right")

    def save(self) -> None:
        for answers, key, variable, default in self.answers:
            if variable.get() == tr(default):
                answers.pop(key, None)
            else:
                answers[key] = variable.get()
        self.callback(self.choices)
        self.destroy()


# -- small series --------------------------------------------------------------


class SmallSeriesDialog(Dialog):
    """Choose the small series to sort by seasonal programming instead of Series/<name>/."""

    def __init__(self, parent, series: dict, chosen: list[str], size_limit: int, callback):
        help_text = tr(
            "Series present in YOUR inventory. Tick those whose films must go into the folder of their seasonal "
            "programming (like stand-alone films). Unticked series stay in Series/<series name>/."
        )
        title = tr("Small series: Series/ or programming?")
        super().__init__(parent, title, help_text, size="780x660", minimum=(700, 520))
        self.series, self.callback, self.shown = series, callback, []
        self.checks = {name: tk.BooleanVar(value=name in chosen) for name in series}
        top = frame(self.body)
        top.pack(fill="x", pady=(0, 8))
        self.size = tk.StringVar(value=str(size_limit))
        TextField(top, tr("Series of"), self.size, width=4, help_text=tr("films or fewer (in total)")).pack(side="left")
        self.count = label(top, color="muted")
        self.count.pack(side="right")
        outer, _, self.inner = scrolling_area(self.body)
        outer.pack(fill="both", expand=True)
        NeonButton(self.footer, tr("TICK ALL"), lambda: self._tick(True)).pack(side="left")
        NeonButton(self.footer, tr("UNTICK ALL"), lambda: self._tick(False), "muted").pack(side="left", padx=8)
        self.size.trace_add("write", lambda *_: self._show())
        self._show()

    def _show(self) -> None:
        if not (limit := _int(self.size.get(), 0, minimum=1)):
            return
        for child in self.inner.winfo_children():
            child.destroy()
        small = (name for name, info in self.series.items() if info["films"] <= limit)
        self.shown = sorted(small, key=lambda name: (self.series[name]["films"], name.lower()))
        for name in self.shown:
            info = self.series[name]
            programmings = info["programmations"]
            target = (
                max(programmings, key=programmings.get) if programmings else tr("no programming: would stay in Series/")
            )
            title = tr(
                "{name}   ({owned} in your library · {total} in total)",
                name=name,
                owned=info["owned"],
                total=info["films"],
            )
            NeonCheck(self.inner, title, self.checks[name], f"→ {target}").pack(anchor="w", padx=12, pady=4)
        summary = tr(
            "{shown} shown out of {total} series of your inventory", shown=len(self.shown), total=len(self.series)
        )
        self.count.config(text=summary)

    def _tick(self, state: bool) -> None:
        for name in self.shown:
            self.checks[name].set(state)

    def save(self) -> None:
        chosen = sorted(name for name in self.shown if self.checks[name].get())
        self.callback(chosen, _int(self.size.get(), 5, minimum=1))
        self.destroy()
