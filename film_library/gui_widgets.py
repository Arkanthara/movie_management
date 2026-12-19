"""Reusable interface elements: palette, "neon" widgets and small helpers.

Not meant to be run: used by gui.py and gui_dialogs.py.
Dark pastel theme (Catppuccin Macchiato: deep backgrounds, mauve and pink accents).
"""

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from i18n import tr

SCRIPTS_FOLDER = Path(__file__).resolve().parent

C = {
    "bg": "#1e2030", "panel": "#24273a", "panel2": "#363a4f", "line": "#494d64",
    "text": "#cad3f5", "muted": "#939ab7", "console": "#181926",
    "mauve": "#c6a0f6", "pink": "#f5bde6", "green": "#a6da95", "amber": "#eed49f", "red": "#ed8796",
}


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def blend(c1: str, c2: str, t: float) -> str:
    """Colour between c1 (t=0) and c2 (t=1)."""
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def python_executable() -> str:
    """Interpreter for the scripts (python.exe, never pythonw.exe which has no output)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return str(exe)


def open_in_system(path: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as error:  # noqa: BLE001
        messagebox.showerror(tr("Cannot open"), f"{path}\n\n{error}")


def style_ttk(root: tk.Misc) -> ttk.Style:
    """Dark theme for the ttk widgets (scrollbars, tables)."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Vertical.TScrollbar", background=C["panel2"], troughcolor=C["console"], bordercolor=C["console"],
                    arrowcolor=C["mauve"], lightcolor=C["panel2"], darkcolor=C["panel2"])
    style.map("Vertical.TScrollbar", background=[("active", C["line"])])
    style.configure("Treeview", background=C["console"], fieldbackground=C["console"], foreground=C["text"], rowheight=26,
                    bordercolor=C["line"], borderwidth=0)
    style.map("Treeview", background=[("selected", C["mauve"])], foreground=[("selected", C["bg"])])
    style.configure("Treeview.Heading", background=C["panel2"], foreground=C["muted"], relief="flat", borderwidth=0)
    style.map("Treeview.Heading", background=[("active", C["line"])])
    return style


class NeonButton(tk.Label):
    def __init__(self, parent, text, command, color, bg=None, font=None):
        self.base = bg or C["panel"]
        super().__init__(parent, text=text, bg=self.base, fg=color, font=font, padx=14, pady=6, cursor="hand2",
                         highlightthickness=1, highlightbackground=color, highlightcolor=color, bd=0)
        self.color, self.command, self.enabled = color, command, True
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
        grey = blend(self.base, self.color, 0.3)
        self.config(fg=self.color if enabled else grey, highlightbackground=self.color if enabled else grey,
                    bg=self.base, cursor="hand2" if enabled else "arrow")


class NeonCheck(tk.Frame):
    """Drawn check box (same look on Windows, macOS and Linux), with an optional help text."""

    def __init__(self, parent, text, variable: tk.BooleanVar, font, help_text="", bg=None):
        bg = bg or C["panel"]
        super().__init__(parent, bg=bg)
        self.var = variable
        self.box = tk.Canvas(self, width=18, height=18, bg=bg, highlightthickness=0, cursor="hand2")
        self.box.grid(row=0, column=0, sticky="n", padx=(0, 8), pady=2)
        area = tk.Frame(self, bg=bg)
        area.grid(row=0, column=1, sticky="w")
        self.title = tk.Label(area, text=text, bg=bg, fg=C["text"], font=font, cursor="hand2", anchor="w")
        self.title.pack(anchor="w")
        if help_text:
            tk.Label(area, text=help_text, bg=bg, fg=C["muted"], font=font, justify="left", anchor="w", wraplength=620).pack(anchor="w")
        for widget in (self.box, self.title):
            widget.bind("<Button-1>", lambda _e: self.var.set(not self.var.get()))
        self._trace = variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Destroy>", self._forget)
        self._draw()

    def _forget(self, event) -> None:  # the variable outlives the widget (e.g. when the language changes)
        if event.widget is self:
            self.var.trace_remove("write", self._trace)

    def _draw(self) -> None:
        self.box.delete("all")
        on = self.var.get()
        self.box.create_rectangle(2, 2, 16, 16, outline=C["mauve"] if on else C["muted"], width=1)
        if on:
            self.box.create_rectangle(5, 5, 13, 13, fill=C["mauve"], outline="")


class ChoiceGroup(tk.Frame):
    """Drawn radio buttons: one active option. options = [(value, text), ...]; the value goes into `variable`."""

    def __init__(self, parent, options, variable: tk.StringVar, font, bg=None, help_text=""):
        bg = bg or C["panel"]
        super().__init__(parent, bg=bg)
        self.var = variable
        self.dots: dict[str, tk.Canvas] = {}
        for column, (value, text) in enumerate(options):
            dot = tk.Canvas(self, width=18, height=18, bg=bg, highlightthickness=0, cursor="hand2")
            dot.grid(row=0, column=2 * column, padx=(0 if column == 0 else 16, 6), pady=2)
            label = tk.Label(self, text=text, bg=bg, fg=C["text"], font=font, cursor="hand2")
            label.grid(row=0, column=2 * column + 1, sticky="w")
            for widget in (dot, label):
                widget.bind("<Button-1>", lambda _e, v=value: self.var.set(v))
            self.dots[value] = dot
        if help_text:
            tk.Label(self, text=help_text, bg=bg, fg=C["muted"], font=font, anchor="w", justify="left", wraplength=620
                     ).grid(row=1, column=0, columnspan=2 * len(options), sticky="w")
        self._trace = variable.trace_add("write", lambda *_: self._draw())
        self.bind("<Destroy>", self._forget)
        self._draw()

    def _forget(self, event) -> None:
        if event.widget is self:
            self.var.trace_remove("write", self._trace)

    def _draw(self) -> None:
        for value, dot in self.dots.items():
            dot.delete("all")
            active = self.var.get() == value
            dot.create_oval(2, 2, 16, 16, outline=C["mauve"] if active else C["muted"])
            if active:
                dot.create_oval(6, 6, 12, 12, fill=C["mauve"], outline="")


class TextField(tk.Frame):
    """Label + small entry field (number, folder name...) + optional help text on the right."""

    def __init__(self, parent, label, variable: tk.StringVar, font, width=12, help_text="", bg=None, label_width=0):
        bg = bg or C["panel"]
        super().__init__(parent, bg=bg)
        tk.Label(self, text=label, bg=bg, fg=C["muted"], font=font, width=label_width, anchor="w").pack(side="left")
        tk.Entry(self, textvariable=variable, width=width, bg=C["panel2"], fg=C["text"], insertbackground=C["mauve"], relief="flat",
                 font=font, highlightthickness=1, highlightbackground=C["line"], highlightcolor=C["mauve"]).pack(side="left", padx=(6, 8), ipady=2)
        if help_text:
            tk.Label(self, text=help_text, bg=bg, fg=C["muted"], font=font, anchor="w").pack(side="left")


class PathField(tk.Frame):
    """Label + entry field + "..." button to browse. kind: "folder", "file" (CSV, open) or "csv_output" (CSV, save)."""

    def __init__(self, parent, label, variable: tk.StringVar, kind, font, help_text=""):
        super().__init__(parent, bg=C["panel"])
        self.var, self.kind, self.label = variable, kind, label
        tk.Label(self, text=label, bg=C["panel"], fg=C["muted"], font=font, width=24, anchor="w").grid(row=0, column=0)
        entry = tk.Entry(self, textvariable=variable, bg=C["panel2"], fg=C["text"], insertbackground=C["mauve"], relief="flat",
                         font=font, highlightthickness=1, highlightbackground=C["line"], highlightcolor=C["mauve"])
        entry.grid(row=0, column=1, sticky="ew", ipady=3)
        browse = NeonButton(self, "…", self._browse, C["mauve"], font=font)
        browse.config(padx=8, pady=1)
        browse.grid(row=0, column=2, padx=(6, 0))
        if help_text:
            tk.Label(self, text=help_text, bg=C["panel"], fg=C["muted"], font=font, anchor="w").grid(row=1, column=1, sticky="w")
        self.columnconfigure(1, weight=1)

    def _browse(self) -> None:
        current = self.var.get().strip()
        start = Path(current) if current else SCRIPTS_FOLDER
        start_folder = str(start if start.is_dir() else start.parent if start.parent.is_dir() else SCRIPTS_FOLDER)
        csv_types = [(tr("CSV files"), "*.csv"), (tr("All files"), "*.*")]
        if self.kind == "folder":
            choice = filedialog.askdirectory(title=self.label, initialdir=start_folder)
        elif self.kind == "csv_output":
            choice = filedialog.asksaveasfilename(title=self.label, initialdir=start_folder, defaultextension=".csv", filetypes=csv_types, confirmoverwrite=False)
        else:
            choice = filedialog.askopenfilename(title=self.label, initialdir=start_folder, filetypes=csv_types)
        if choice:
            self.var.set(str(Path(choice)))


class ProgressBar(tk.Canvas):
    """Segmented gradient bar. Modes: idle, determinate, indeterminate, by phases, done, error."""

    def __init__(self, parent, height=24):
        super().__init__(parent, height=height, bg=C["console"], highlightthickness=1, highlightbackground=C["line"], bd=0)
        self.mode, self.fraction, self.phase_width, self.t = "idle", 0.0, 0.2, 0.0
        self.bind("<Configure>", lambda _e: self.draw())
        self._animate()

    def idle(self) -> None:
        self.mode, self.fraction = "idle", 0.0
        self.draw()

    def determinate(self, fraction: float) -> None:
        self.mode, self.fraction = "det", max(0.0, min(1.0, fraction))
        self.draw()

    def indeterminate(self) -> None:
        self.mode = "indet"

    def finished(self, ok: bool) -> None:
        self.mode, self.fraction = ("done" if ok else "error"), 1.0
        self.draw()

    def _animate(self) -> None:
        self.t = (self.t + 0.02) % 1.0
        if self.mode == "indet":
            self.draw()
        self.after(40, self._animate)

    def _segments(self, x0, x1, width, color) -> None:
        top, bottom = 4, self.winfo_height() - 4
        x = x0
        while x < x1:
            self.create_rectangle(x, top, min(x + 5, x1), bottom, fill=color(x / width), outline="")
            x += 7

    def draw(self) -> None:
        self.delete("all")
        width = self.winfo_width()
        if width < 20:
            return
        gradient = lambda t: blend(C["mauve"], C["pink"], t)  # noqa: E731
        edge = None
        if self.mode in ("det", "done"):
            edge = width * self.fraction
            self._segments(0, edge, width, gradient)
        elif self.mode == "error":
            self._segments(0, width, width, lambda _t: C["red"])
        elif self.mode == "indet":
            block = width * 0.22
            start = self.t * (width + block) - block
            self._segments(max(0, start), min(width, start + block), width, gradient)
        if edge and 0 < edge < width:  # bright dot at the end of the bar
            self.create_line(edge, 2, edge, self.winfo_height() - 2, fill=blend(C["mauve"], "#ffffff", 0.7), width=2)


class DropdownMenu(tk.OptionMenu):
    """Drop-down menu in the theme colours (the choice goes into `variable`)."""

    def __init__(self, parent, variable: tk.StringVar, values, font, width=22):
        super().__init__(parent, variable, *values)
        self.config(bg=C["panel2"], fg=C["text"], activebackground=C["line"], activeforeground=C["pink"], font=font, width=width,
                    relief="flat", highlightthickness=1, highlightbackground=C["line"], bd=0, anchor="w", cursor="hand2")
        self["menu"].config(bg=C["panel2"], fg=C["text"], activebackground=C["mauve"], activeforeground=C["bg"], font=font, bd=0)


def scrolling_list(parent, bg=None) -> tuple[tk.Frame, tk.Frame]:
    """Area that scrolls with the mouse wheel. Returns (frame to place, inner frame to fill with widgets)."""
    bg = bg or C["panel"]
    frame = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=C["line"])
    canvas = tk.Canvas(frame, bg=bg, highlightthickness=0)
    bar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(canvas, bg=bg)
    window = canvas.create_window((0, 0), window=inner, anchor="nw")
    inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
    events = ("<MouseWheel>", "<Button-4>", "<Button-5>")

    def wheel(event):
        canvas.yview_scroll(-1 if (event.num == 4 or event.delta > 0) else 1, "units")

    frame.bind("<Enter>", lambda _e: [canvas.bind_all(e, wheel) for e in events])  # the wheel only scrolls this area while the mouse is over it
    frame.bind("<Leave>", lambda _e: [canvas.unbind_all(e) for e in events])
    return frame, inner
