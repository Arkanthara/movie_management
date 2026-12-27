# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Reusable themed widgets. They all take the background colour of their parent."""

import os
import re
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from film_library.gui.i18n import tr
from film_library.gui.theme import FONTS, C, blend

CSV_EXTENSION = "*.csv"


def csv_types() -> list[tuple[str, str]]:
    return [(tr("CSV files"), CSV_EXTENSION), (tr("All files"), "*.*")]


def open_in_system(path: Path) -> None:
    """Open a file or folder with the default application."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
    except OSError as error:
        messagebox.showerror(tr("Cannot open"), f"{path}\n\n{error}")


# -- basic elements ----------------------------------------------------------


def label(parent, text: str = "", color: str = "text", font: str = "ui", **options) -> tk.Label:
    return tk.Label(parent, text=text, bg=parent["bg"], fg=C[color], font=FONTS[font], **options)


def frame(parent, **options) -> tk.Frame:
    return tk.Frame(parent, bg=parent["bg"], **options)


def bordered(parent, color: str = "panel", **options) -> tk.Frame:
    """A frame with a thin border."""
    return tk.Frame(parent, bg=C[color], highlightthickness=1, highlightbackground=C["line"], **options)


def entry(parent, variable: tk.StringVar, **options) -> tk.Entry:
    return tk.Entry(
        parent,
        textvariable=variable,
        bg=C["panel2"],
        fg=C["text"],
        insertbackground=C["mauve"],
        relief="flat",
        font=FONTS["ui"],
        highlightthickness=1,
        highlightbackground=C["line"],
        highlightcolor=C["mauve"],
        **options,
    )


def listbox(parent, bg: str = "console", font: str = "mono", **options) -> tk.Listbox:
    return tk.Listbox(
        parent,
        bg=C[bg],
        fg=C["text"],
        font=FONTS[font],
        selectbackground=C["mauve"],
        relief="flat",
        activestyle="none",
        exportselection=False,
        **options,
    )


def add_scrollbar(widget, **pack_options) -> None:
    """Put a vertical scroll bar at the right of a widget (both packed in the widget's parent)."""
    bar = ttk.Scrollbar(widget.master, orient="vertical", command=widget.yview)
    widget.config(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    widget.pack(side="left", **pack_options)


def scrolling_area(parent, on_resize=None) -> tuple[tk.Frame, tk.Canvas, tk.Frame]:
    """Area that scrolls with the mouse wheel. Returns (frame to place, canvas, inner frame to fill)."""
    outer = bordered(parent)
    canvas = tk.Canvas(outer, bg=outer["bg"], highlightthickness=0, borderwidth=0)
    add_scrollbar(canvas, fill="both", expand=True)
    inner = frame(canvas)
    window = canvas.create_window((0, 0), window=inner, anchor="nw")
    inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))

    def resize(event) -> None:
        canvas.itemconfigure(window, width=event.width)
        if on_resize:
            on_resize(event.width)

    canvas.bind("<Configure>", resize)
    events = ("<MouseWheel>", "<Button-4>", "<Button-5>")  # Windows and macOS, then Linux

    def wheel(event) -> None:
        canvas.yview_scroll(-1 if (event.num == 4 or event.delta > 0) else 1, "units")

    # The wheel only scrolls this area while the mouse is over it.
    outer.bind("<Enter>", lambda _e: [canvas.bind_all(event, wheel) for event in events])
    outer.bind("<Leave>", lambda _e: [canvas.unbind_all(event) for event in events])
    return outer, canvas, inner


def follow(widget: tk.Widget, variable: tk.Variable, draw) -> None:
    """Redraw the widget when the variable changes, until the widget is destroyed."""
    trace = variable.trace_add("write", lambda *_: draw())

    def forget(event) -> None:  # the variable may outlive the widget (e.g. when the language changes)
        if event.widget is widget:
            variable.trace_remove("write", trace)

    widget.bind("<Destroy>", forget)
    draw()


# -- composed widgets --------------------------------------------------------


class NeonButton(tk.Label):
    def __init__(self, parent, text: str, command, color: str = "mauve", font: str = "bold", **options):
        self.base, self.color = parent["bg"], C[color]
        super().__init__(
            parent,
            text=text,
            bg=self.base,
            fg=self.color,
            font=FONTS[font],
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=self.color,
            highlightcolor=self.color,
            bd=0,
            **{"padx": 14, "pady": 6, **options},
        )
        self.command, self.enabled = command, True
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)

    def _hover(self, on: bool) -> None:
        if self.enabled:
            self.config(bg=blend(self.base, self.color, 0.28 if on else 0.0))

    def _click(self, event) -> None:
        if self.enabled and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.command()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        color = self.color if enabled else blend(self.base, self.color, 0.3)
        self.config(fg=color, highlightbackground=color, bg=self.base, cursor="hand2" if enabled else "arrow")


def _mark(parent) -> tk.Canvas:
    """The small canvas on which a check box or a radio button is drawn."""
    return tk.Canvas(parent, width=18, height=18, bg=parent["bg"], highlightthickness=0, cursor="hand2")


class NeonCheck(tk.Frame):
    """Drawn check box (same look on every system), with an optional help text."""

    def __init__(self, parent, text: str, variable: tk.BooleanVar, help_text: str = ""):
        super().__init__(parent, bg=parent["bg"])
        self.var = variable
        self.box = _mark(self)
        self.box.grid(row=0, column=0, sticky="n", padx=(0, 8), pady=2)
        texts = frame(self)
        texts.grid(row=0, column=1, sticky="w")
        title = label(texts, text, cursor="hand2", anchor="w")
        title.pack(anchor="w")
        if help_text:
            label(texts, help_text, "muted", justify="left", anchor="w", wraplength=620).pack(anchor="w")
        for widget in (self.box, title):
            widget.bind("<Button-1>", lambda _e: variable.set(not variable.get()))
        follow(self, variable, self._draw)

    def _draw(self) -> None:
        self.box.delete("all")
        on = self.var.get()
        self.box.create_rectangle(2, 2, 16, 16, outline=C["mauve" if on else "muted"], width=1)
        if on:
            self.box.create_rectangle(5, 5, 13, 13, fill=C["mauve"], outline="")


class ChoiceGroup(tk.Frame):
    """Drawn radio buttons. options = [(value, text)]; the chosen value goes into `variable`."""

    def __init__(self, parent, options: list, variable: tk.StringVar):
        super().__init__(parent, bg=parent["bg"])
        self.var, self.dots = variable, {}
        for column, (value, text) in enumerate(options):
            dot = self.dots[value] = _mark(self)
            dot.grid(row=0, column=2 * column, padx=(0 if column == 0 else 16, 6), pady=2)
            caption = label(self, text, cursor="hand2")
            caption.grid(row=0, column=2 * column + 1, sticky="w")
            for widget in (dot, caption):
                widget.bind("<Button-1>", lambda _e, value=value: variable.set(value))
        follow(self, variable, self._draw)

    def _draw(self) -> None:
        for value, dot in self.dots.items():
            dot.delete("all")
            active = self.var.get() == value
            dot.create_oval(2, 2, 16, 16, outline=C["mauve" if active else "muted"])
            if active:
                dot.create_oval(6, 6, 12, 12, fill=C["mauve"], outline="")


class TextField(tk.Frame):
    """Label + small entry field (number, folder name...) + optional help text on the right."""

    def __init__(
        self, parent, text: str, variable: tk.StringVar, width: int = 12, help_text: str = "", label_width: int = 0
    ):
        super().__init__(parent, bg=parent["bg"])
        label(self, text, "muted", width=label_width, anchor="w").pack(side="left")
        self.entry = entry(self, variable, width=width)
        self.entry.pack(side="left", padx=(6, 8), ipady=2)
        if help_text:
            label(self, help_text, "muted", anchor="w").pack(side="left")


class PathField(tk.Frame):
    """Label + entry + "..." button. kind: "folder" or "csv_output" (CSV file to open or create)."""

    def __init__(self, parent, text: str, variable: tk.StringVar, kind: str, start_folder: Path, help_text: str = ""):
        super().__init__(parent, bg=parent["bg"])
        self.var, self.kind, self.title, self.start_folder = variable, kind, text, start_folder
        label(self, text, "muted", width=24, anchor="w").grid(row=0, column=0)
        entry(self, variable).grid(row=0, column=1, sticky="ew", ipady=3)
        NeonButton(self, "…", self._browse, font="ui", padx=8, pady=1).grid(row=0, column=2, padx=(6, 0))
        if help_text:
            label(self, help_text, "muted", anchor="w").grid(row=1, column=1, sticky="w")
        self.columnconfigure(1, weight=1)

    def _browse(self) -> None:
        current = self.var.get().strip()
        start = Path(current) if current else self.start_folder
        folder = next((p for p in (start, start.parent) if p.is_dir()), self.start_folder)
        options = {"title": self.title, "initialdir": str(folder)}
        if self.kind == "folder":
            choice = filedialog.askdirectory(**options)
        else:
            choice = filedialog.asksaveasfilename(
                **options, defaultextension=".csv", filetypes=csv_types(), confirmoverwrite=False
            )
        if choice:
            self.var.set(str(Path(choice)))


class DropdownMenu(tk.OptionMenu):
    """Drop-down menu in the theme colours (the choice goes into `variable`)."""

    def __init__(self, parent, variable: tk.StringVar, values: list):
        super().__init__(parent, variable, *values)
        self.config(
            bg=C["panel2"],
            fg=C["text"],
            activebackground=C["line"],
            activeforeground=C["pink"],
            font=FONTS["ui"],
            width=24,
            relief="flat",
            highlightthickness=1,
            highlightbackground=C["line"],
            bd=0,
            anchor="w",
            cursor="hand2",
        )
        self["menu"].config(
            bg=C["panel2"], fg=C["text"], activebackground=C["mauve"], activeforeground=C["bg"], font=FONTS["ui"], bd=0
        )


class Console(tk.Frame):
    """Read-only output of the tools, coloured by kind of line."""

    MAX_LINES = 6000
    TAGS = {"err": "red", "warn": "amber", "ok": "green", "arrow": "arrow", "title": "pink", "muted": "muted"}

    def __init__(self, parent):
        super().__init__(parent, bg=C["console"], highlightthickness=1, highlightbackground=C["line"])
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.text = tk.Text(
            self,
            bg=C["console"],
            fg=C["output"],
            font=FONTS["mono"],
            relief="flat",
            wrap="word",
            height=8,
            insertbackground=C["mauve"],
            selectbackground=C["panel2"],
            padx=10,
            pady=8,
            state="disabled",
            highlightthickness=0,
        )
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.text.config(yscrollcommand=scroll.set)
        for tag, color in self.TAGS.items():
            self.text.tag_config(tag, foreground=C[color])
        clear = NeonButton(self, tr("clear"), self.clear, "muted", font="ui", padx=8, pady=0)
        clear.place(relx=1.0, x=-26, y=4, anchor="ne")

    def write(self, text: str, tag: str = "") -> None:
        self.text.config(state="normal")
        self.text.insert("end", text, tag)
        if int(self.text.index("end-1c").split(".")[0]) > self.MAX_LINES:
            self.text.delete("1.0", "1000.0")
        self.text.see("end")
        self.text.config(state="disabled")

    def clear(self) -> None:
        self.text.config(state="normal")
        self.text.delete("1.0", "end")
        self.text.config(state="disabled")

    @staticmethod
    def tag_of(line: str) -> str:
        """The colour of an output line of a tool."""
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
