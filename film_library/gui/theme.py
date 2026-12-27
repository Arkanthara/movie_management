# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Colours, fonts and ttk style. Palette: Catppuccin Macchiato (MIT, see THIRD_PARTY_NOTICES.md)."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

C = {
    "bg": "#1e2030", "panel": "#24273a", "panel2": "#363a4f", "line": "#494d64", "text": "#cad3f5",
    "muted": "#939ab7", "console": "#181926", "mauve": "#c6a0f6", "pink": "#f5bde6", "green": "#a6da95",
    "amber": "#eed49f", "red": "#ed8796", "arrow": "#b7bdf8", "output": "#cfc9ff",
}  # fmt: skip
FONTS: dict[str, tkfont.Font] = {}  # filled by load_fonts


def blend(c1: str, c2: str, t: float) -> str:
    """Colour between c1 (t=0) and c2 (t=1)."""
    a, b = (bytes.fromhex(color[1:]) for color in (c1, c2))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def load_fonts(root: tk.Misc) -> None:
    """Pick the first font installed for the interface and for the console."""
    families = set(tkfont.families(root))

    def first(candidates: tuple, default: str) -> str:
        return next((family for family in candidates if family in families), default)

    ui = first(("Bahnschrift", "Segoe UI", "Ubuntu", "Helvetica Neue", "DejaVu Sans"), "TkDefaultFont")
    mono = first(("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono"), "TkFixedFont")
    for name, family, size, weight in (
        ("ui", ui, 10, "normal"),
        ("bold", ui, 10, "bold"),
        ("title", ui, 16, "bold"),
        ("big", ui, 24, "bold"),
        ("logo", ui, 22, "bold"),
        ("mono", mono, 10, "normal"),
    ):
        FONTS[name] = tkfont.Font(root, family=family, size=size, weight=weight)


def style_ttk(root: tk.Misc) -> None:
    """Dark theme for the ttk widgets (scrollbars, tables)."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "Vertical.TScrollbar",
        background=C["panel2"],
        troughcolor=C["console"],
        bordercolor=C["console"],
        arrowcolor=C["mauve"],
        lightcolor=C["panel2"],
        darkcolor=C["panel2"],
    )
    style.map("Vertical.TScrollbar", background=[("active", C["line"])])
    style.configure(
        "Treeview",
        background=C["console"],
        fieldbackground=C["console"],
        foreground=C["text"],
        rowheight=26,
        bordercolor=C["line"],
        borderwidth=0,
    )
    style.map("Treeview", background=[("selected", C["mauve"])], foreground=[("selected", C["bg"])])
    style.configure("Treeview.Heading", background=C["panel2"], foreground=C["muted"], relief="flat", borderwidth=0)
    style.map("Treeview.Heading", background=[("active", C["line"])])
