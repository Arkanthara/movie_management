"""Éléments d'interface réutilisables : palette, widgets « néon » et petites fonctions de confort.

Ce fichier n'est pas à lancer : il est utilisé par lancer_gui.py et gui_dialogues.py.
Thème pastel sombre (Catppuccin Macchiato : fonds profonds, accents mauve et rose).
"""

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

DOSSIER_SCRIPTS = Path(__file__).resolve().parent

# --------------------------------------------------------------------------
# Palette néon
# --------------------------------------------------------------------------
C = {  # Catppuccin Macchiato : fonds profonds, accents mauve et rose
    "fond": "#1e2030", "panneau": "#24273a", "panneau2": "#363a4f", "ligne": "#494d64",
    "texte": "#cad3f5", "discret": "#939ab7", "console": "#181926",
    "mauve": "#c6a0f6", "rose": "#f5bde6", "vert": "#a6da95", "ambre": "#eed49f", "rouge": "#ed8796", "lavande": "#b7bdf8",
}


def _rgb(couleur: str) -> tuple[int, int, int]:
    return int(couleur[1:3], 16), int(couleur[3:5], 16), int(couleur[5:7], 16)


def melange(c1: str, c2: str, t: float) -> str:
    """Couleur intermédiaire entre c1 (t=0) et c2 (t=1)."""
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def python_exe() -> str:
    """Interpréteur à utiliser pour les scripts (python.exe, jamais pythonw.exe qui n'a pas de sortie)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        return str(exe.with_name("python.exe"))
    return str(exe)


def ouvrir_dans_systeme(chemin: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(chemin))  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(chemin)])
        else:
            subprocess.Popen(["xdg-open", str(chemin)])
    except Exception as erreur:  # noqa: BLE001
        messagebox.showerror("Ouverture impossible", f"{chemin}\n\n{erreur}")


# --------------------------------------------------------------------------
# Widgets maison
# --------------------------------------------------------------------------

class BoutonNeon(tk.Label):
    def __init__(self, parent, texte, commande, couleur, fond=None, police=None):
        self.fond = fond or C["panneau"]
        super().__init__(
            parent, text=texte, bg=self.fond, fg=couleur, font=police, padx=14, pady=6, cursor="hand2",
            highlightthickness=1, highlightbackground=couleur, highlightcolor=couleur, bd=0,
        )
        self.couleur, self.commande, self.actif = couleur, commande, True
        self.bind("<Enter>", lambda _e: self._survol(True))
        self.bind("<Leave>", lambda _e: self._survol(False))
        self.bind("<ButtonRelease-1>", self._clic)

    def _survol(self, oui: bool) -> None:
        if self.actif:
            self.config(bg=melange(self.fond, self.couleur, 0.28 if oui else 0.0))

    def _clic(self, evenement) -> None:
        if self.actif and 0 <= evenement.x < self.winfo_width() and 0 <= evenement.y < self.winfo_height():
            self.commande()

    def activer(self, etat: bool) -> None:
        self.actif = etat
        gris = melange(self.fond, self.couleur, 0.3)
        self.config(
            fg=self.couleur if etat else gris, highlightbackground=self.couleur if etat else gris,
            bg=self.fond, cursor="hand2" if etat else "arrow",
        )


class CaseNeon(tk.Frame):
    """Case à cocher dessinée (même rendu sous Windows, macOS et Linux)."""

    def __init__(self, parent, texte, variable: tk.BooleanVar, police, aide="", fond=None):
        fond = fond or C["panneau"]
        super().__init__(parent, bg=fond)
        self.var = variable
        self.boite = tk.Canvas(self, width=18, height=18, bg=fond, highlightthickness=0, cursor="hand2")
        self.boite.grid(row=0, column=0, sticky="n", padx=(0, 8), pady=2)
        zone = tk.Frame(self, bg=fond)
        zone.grid(row=0, column=1, sticky="w")
        self.titre = tk.Label(zone, text=texte, bg=fond, fg=C["texte"], font=police, cursor="hand2", anchor="w")
        self.titre.pack(anchor="w")
        if aide:
            tk.Label(zone, text=aide, bg=fond, fg=C["discret"], font=police, justify="left", anchor="w",
                     wraplength=620).pack(anchor="w")
        for widget in (self.boite, self.titre):
            widget.bind("<Button-1>", lambda _e: self.var.set(not self.var.get()))
        self.var.trace_add("write", lambda *_: self._dessiner())
        self._dessiner()

    def _dessiner(self) -> None:
        self.boite.delete("all")
        on = self.var.get()
        self.boite.create_rectangle(2, 2, 16, 16, outline=C["mauve"] if on else C["discret"], width=1)
        if on:
            self.boite.create_rectangle(5, 5, 13, 13, fill=C["mauve"], outline="")


class ChampChemin(tk.Frame):
    """Libellé + champ de saisie + bouton « … » pour parcourir."""

    def __init__(self, parent, libelle, variable: tk.StringVar, mode, police, titre_dialogue="", aide=""):
        super().__init__(parent, bg=C["panneau"])
        self.var, self.mode, self.titre_dialogue = variable, mode, titre_dialogue or libelle
        tk.Label(self, text=libelle, bg=C["panneau"], fg=C["discret"], font=police, width=24, anchor="w").grid(row=0, column=0)
        entree = tk.Entry(
            self, textvariable=variable, bg=C["panneau2"], fg=C["texte"], insertbackground=C["mauve"], relief="flat",
            font=police, highlightthickness=1, highlightbackground=C["ligne"], highlightcolor=C["mauve"],
        )
        entree.grid(row=0, column=1, sticky="ew", ipady=3)
        parcourir = BoutonNeon(self, "…", self._parcourir, C["mauve"], police=police)
        parcourir.config(padx=8, pady=1)
        parcourir.grid(row=0, column=2, padx=(6, 0))
        if aide:
            tk.Label(self, text=aide, bg=C["panneau"], fg=C["discret"], font=police, anchor="w").grid(row=1, column=1, sticky="w")
        self.columnconfigure(1, weight=1)

    def _parcourir(self) -> None:
        actuel = self.var.get().strip()
        depart = Path(actuel) if actuel else DOSSIER_SCRIPTS
        dossier_depart = str(depart if depart.is_dir() else depart.parent if depart.parent.is_dir() else DOSSIER_SCRIPTS)
        csv_types = [("Fichiers CSV", "*.csv"), ("Tous les fichiers", "*.*")]
        if self.mode == "dossier":
            choix = filedialog.askdirectory(title=self.titre_dialogue, initialdir=dossier_depart)
        elif self.mode == "csv_sortie":
            choix = filedialog.asksaveasfilename(
                title=self.titre_dialogue, initialdir=dossier_depart, defaultextension=".csv",
                filetypes=csv_types, confirmoverwrite=False,
            )
        else:
            choix = filedialog.askopenfilename(title=self.titre_dialogue, initialdir=dossier_depart, filetypes=csv_types)
        if choix:
            self.var.set(str(Path(choix)))


class BarreProgression(tk.Canvas):
    """Barre segmentée dégradé cyan -> magenta. Modes : repos, déterminé, indéterminé, par phases, fini."""

    def __init__(self, parent, hauteur=24):
        super().__init__(parent, height=hauteur, bg=C["console"], highlightthickness=1, highlightbackground=C["ligne"], bd=0)
        self.mode, self.frac, self.largeur_phase, self.t = "repos", 0.0, 0.2, 0.0
        self.bind("<Configure>", lambda _e: self.dessiner())
        self._animer()

    def repos(self) -> None:
        self.mode, self.frac = "repos", 0.0
        self.dessiner()

    def determine(self, fraction: float) -> None:
        self.mode, self.frac = "det", max(0.0, min(1.0, fraction))
        self.dessiner()

    def indetermine(self) -> None:
        self.mode = "indet"

    def phase(self, fraction: float, largeur: float) -> None:
        self.mode, self.frac, self.largeur_phase = "phase", max(0.0, min(1.0, fraction)), largeur

    def fini(self, ok: bool) -> None:
        self.mode, self.frac = ("fini" if ok else "erreur"), 1.0
        self.dessiner()

    def _animer(self) -> None:
        self.t = (self.t + 0.02) % 1.0
        if self.mode in ("indet", "phase"):
            self.dessiner()
        self.after(40, self._animer)

    def _segments(self, x0, x1, largeur, couleur) -> None:
        haut, bas = 4, self.winfo_height() - 4
        x = x0
        while x < x1:
            self.create_rectangle(x, haut, min(x + 5, x1), bas, fill=couleur(x / largeur), outline="")
            x += 7

    def dessiner(self) -> None:
        self.delete("all")
        largeur = self.winfo_width()
        if largeur < 20:
            return
        degrade = lambda t: melange(C["mauve"], C["rose"], t)  # noqa: E731
        bord = None
        if self.mode in ("det", "fini"):
            bord = largeur * self.frac
            self._segments(0, bord, largeur, degrade)
        elif self.mode == "erreur":
            self._segments(0, largeur, largeur, lambda _t: C["rouge"])
        elif self.mode == "indet":
            bloc = largeur * 0.22
            debut = self.t * (largeur + bloc) - bloc
            self._segments(max(0, debut), min(largeur, debut + bloc), largeur, degrade)
        elif self.mode == "phase":
            bord = largeur * self.frac
            self._segments(0, bord, largeur, degrade)
            zone = largeur * self.largeur_phase
            bloc = zone * 0.35
            debut = bord + self.t * (zone - bloc + bloc) - 0
            self._segments(max(bord, debut), min(bord + zone, debut + bloc), largeur, degrade)
        if bord and 0 < bord < largeur:  # point lumineux en bout de barre
            self.create_line(bord, 2, bord, self.winfo_height() - 2, fill=melange(C["mauve"], "#ffffff", 0.7), width=2)


class ChoixNeon(tk.Frame):
    """Boutons radio dessinés : une seule option active. options = [(valeur, texte), ...] ; la valeur va dans `variable`."""

    def __init__(self, parent, options, variable: tk.StringVar, police, fond=None, aide="", commande=None):
        fond = fond or C["panneau"]
        super().__init__(parent, bg=fond)
        self.var, self.fond, self.commande = variable, fond, commande
        self.pastilles: dict[str, tk.Canvas] = {}
        for colonne, (valeur, texte) in enumerate(options):
            pastille = tk.Canvas(self, width=18, height=18, bg=fond, highlightthickness=0, cursor="hand2")
            pastille.grid(row=0, column=2 * colonne, padx=(0 if colonne == 0 else 16, 6), pady=2)
            etiquette = tk.Label(self, text=texte, bg=fond, fg=C["texte"], font=police, cursor="hand2")
            etiquette.grid(row=0, column=2 * colonne + 1, sticky="w")
            for widget in (pastille, etiquette):
                widget.bind("<Button-1>", lambda _e, v=valeur: self._choisir(v))
            self.pastilles[valeur] = pastille
        if aide:
            tk.Label(self, text=aide, bg=fond, fg=C["discret"], font=police, anchor="w", justify="left", wraplength=620
                     ).grid(row=1, column=0, columnspan=2 * len(options), sticky="w")
        variable.trace_add("write", lambda *_: self._dessiner())
        self._dessiner()

    def _choisir(self, valeur: str) -> None:
        self.var.set(valeur)
        if self.commande:
            self.commande()

    def _dessiner(self) -> None:
        for valeur, pastille in self.pastilles.items():
            pastille.delete("all")
            actif = self.var.get() == valeur
            pastille.create_oval(2, 2, 16, 16, outline=C["mauve"] if actif else C["discret"])
            if actif:
                pastille.create_oval(6, 6, 12, 12, fill=C["mauve"], outline="")


class ChampSaisie(tk.Frame):
    """Libellé + petit champ de saisie (nombre, nom de dossier...) + texte d'aide facultatif à droite."""

    def __init__(self, parent, libelle, variable: tk.StringVar, police, largeur=12, aide="", fond=None, largeur_libelle=0):
        fond = fond or C["panneau"]
        super().__init__(parent, bg=fond)
        tk.Label(self, text=libelle, bg=fond, fg=C["discret"], font=police, width=largeur_libelle, anchor="w").pack(side="left")
        tk.Entry(
            self, textvariable=variable, width=largeur, bg=C["panneau2"], fg=C["texte"], insertbackground=C["mauve"], relief="flat",
            font=police, highlightthickness=1, highlightbackground=C["ligne"], highlightcolor=C["mauve"],
        ).pack(side="left", padx=(6, 8), ipady=2)
        if aide:
            tk.Label(self, text=aide, bg=fond, fg=C["discret"], font=police, anchor="w").pack(side="left")


class MenuNeon(tk.OptionMenu):
    """Menu déroulant aux couleurs du thème (le choix va dans `variable`)."""

    def __init__(self, parent, variable: tk.StringVar, valeurs, police, fond=None, largeur=22):
        fond = fond or C["panneau"]
        super().__init__(parent, variable, *valeurs)
        self.config(
            bg=C["panneau2"], fg=C["texte"], activebackground=C["ligne"], activeforeground=C["rose"], font=police, width=largeur,
            relief="flat", highlightthickness=1, highlightbackground=C["ligne"], bd=0, anchor="w", cursor="hand2",
        )
        self["menu"].config(bg=C["panneau2"], fg=C["texte"], activebackground=C["mauve"], activeforeground=C["fond"], font=police, bd=0)


def liste_defilante(parent, fond=None) -> tuple[tk.Frame, tk.Frame]:
    """Zone qui défile à la molette. Retourne (cadre à placer, cadre intérieur où ajouter les widgets)."""
    from tkinter import ttk
    fond = fond or C["panneau"]
    cadre = tk.Frame(parent, bg=fond, highlightthickness=1, highlightbackground=C["ligne"])
    toile = tk.Canvas(cadre, bg=fond, highlightthickness=0)
    barre = ttk.Scrollbar(cadre, orient="vertical", command=toile.yview)
    toile.configure(yscrollcommand=barre.set)
    barre.pack(side="right", fill="y")
    toile.pack(side="left", fill="both", expand=True)
    interieur = tk.Frame(toile, bg=fond)
    fenetre = toile.create_window((0, 0), window=interieur, anchor="nw")
    interieur.bind("<Configure>", lambda _e: toile.configure(scrollregion=toile.bbox("all")))
    toile.bind("<Configure>", lambda e: toile.itemconfigure(fenetre, width=e.width))

    def molette(evenement):
        toile.yview_scroll(-1 if (evenement.num == 4 or evenement.delta > 0) else 1, "units")

    def brancher(_e=None):  # la molette ne défile cette zone que lorsque la souris est dessus
        for evenement in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            toile.bind_all(evenement, molette)

    def debrancher(_e=None):
        for evenement in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            toile.unbind_all(evenement)
    cadre.bind("<Enter>", brancher)
    cadre.bind("<Leave>", debrancher)
    return cadre, interieur
