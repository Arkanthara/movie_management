#!/usr/bin/env python3
"""Interface graphique (thème pastel sombre : Catppuccin Macchiato, tons rose et violet) pour la chaîne de scripts de gestion de films.

Lancement :
    python lancer_gui.py          (Windows : double-clic sur Lancer_GUI.bat)

Ce fichier doit rester dans le même dossier que les autres scripts. Rien à installer :
tkinter est fourni avec Python. Chaque étape lance le script correspondant en tâche de
fond ; la sortie s'affiche dans la console de la fenêtre, avec une barre de progression.

Les réglages (dossiers, fichiers, options) sont mémorisés dans gui_reglages.json.
"""

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import font as tkfont

DOSSIER_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(DOSSIER_SCRIPTS))
try:
    from commun import dans_corbeille, est_video, extraire_imdb_id, lire_csv, normaliser, statut_utilisable, trouver_doublons
except ImportError:
    print("Erreur : commun.py est introuvable. Placez lancer_gui.py dans le dossier des scripts.")
    raise SystemExit(1)

FICHIER_REGLAGES = DOSSIER_SCRIPTS / "gui_reglages.json"
DOSSIER_DOUBLONS = "_Doublons"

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


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------

ETAPES = [
    ("inventaire", "1", "Inventaire", "Lister les fichiers et leurs langues"),
    ("imdb", "2", "IMDb ID", "Identifier chaque film"),
    ("renommer", "3", "Renommer", "Appliquer le nom standard"),
    ("doublons", "4", "Doublons", "Trier les copies en trop"),
    ("prepa", "5a", "Hallmark : préparation", "Ajouter l'imdb_id (une fois)"),
    ("hallmark", "5b", "Hallmark : classement", "Ranger par programmation / série"),
    ("studios", "6", "Classer par studio", "Studio / Movies / Catégorie"),
    ("annuler", "↩", "Revenir en arrière", "Annuler une opération"),
]
MOTIFS_HISTORIQUE = [
    ("historique_renommage_*.csv", "Renommage"), ("historique_classement_studios_*.csv", "Classement par studio"),
    ("historique_classement_*.csv", "Classement Hallmark"),
    ("historique_doublons_*.csv", "Remise des doublons"), ("historique_annulation_*.csv", "Annulation"),
    ("doublons_a_trier.csv", "Rassemblement doublons"),
]
COULEUR_STATUT = {"idle": "discret", "encours": "mauve", "ok": "vert", "apercu": "ambre", "erreur": "rouge"}


class Application:
    def __init__(self, racine: tk.Tk) -> None:
        self.racine = racine
        racine.title("Ciné-Console : bibliothèque de films")
        racine.configure(bg=C["fond"])
        racine.geometry("1240x920")
        racine.minsize(1020, 700)
        try:  # netteté sur les écrans Windows haute densité
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass

        familles = set(tkfont.families())
        ui = next((f for f in ("Bahnschrift", "Segoe UI", "Ubuntu", "Helvetica Neue", "DejaVu Sans") if f in familles), "TkDefaultFont")
        mono = next((f for f in ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono") if f in familles), "TkFixedFont")
        self.f_ui = tkfont.Font(family=ui, size=10)
        self.f_gras = tkfont.Font(family=ui, size=10, weight="bold")
        self.f_titre = tkfont.Font(family=ui, size=16, weight="bold")
        self.f_grand = tkfont.Font(family=ui, size=24, weight="bold")
        self.f_logo = tkfont.Font(family=ui, size=22, weight="bold")
        self.f_mono = tkfont.Font(family=mono, size=10)

        reglages = self._charger_reglages()
        self.v_biblio = tk.StringVar(value=reglages.get("biblio", ""))
        self.v_csv = tk.StringVar(value=reglages.get("csv", str(DOSSIER_SCRIPTS / "films.csv")))
        self.v_imdb = tk.StringVar(value=reglages.get("imdb", str(DOSSIER_SCRIPTS / "imdb")))
        self.v_hallmark = tk.StringVar(value=reglages.get("hallmark", ""))
        self.v_hallmark_brut = tk.StringVar(value=reglages.get("hallmark_brut", ""))
        self.v_secours = tk.BooleanVar(value=reglages.get("secours", False))
        self.v_reessayer = tk.BooleanVar(value=reglages.get("reessayer", False))
        self.v_studio = tk.BooleanVar(value=reglages.get("studio", True))
        self.v_sans_renommage = tk.BooleanVar(value=reglages.get("sans_renommage", False))
        self.v_dest_hallmark = tk.StringVar(value=reglages.get("dest_hallmark", ""))
        self.v_non_hallmark = tk.StringVar(value=reglages.get("non_hallmark", ""))
        self.v_dossiers_vides = tk.BooleanVar(value=reglages.get("dossiers_vides", False))
        self.v_dest_studios = tk.StringVar(value=reglages.get("dest_studios", ""))
        self.historiques: list[Path] = []
        self.series_programmation: list[str] = list(reglages.get("series_programmation", []))
        self.taille_petite_serie = int(reglages.get("taille_petite_serie", 5))
        self.statuts = {cle: reglages.get("statuts", {}).get(cle, "idle") for cle, *_ in ETAPES}

        self.file: queue.Queue = queue.Queue()
        self.processus: subprocess.Popen | None = None
        self.interrompu = False
        self.etape_en_cours = ""
        self.debut = 0.0
        self.apercus: set[str] = set()
        self.suivi = None  # fonction qui lit les lignes pour faire avancer la barre
        self.suivi_etat: dict = {}
        self.boutons_actions: list[BoutonNeon] = []
        self.etape_choisie = "inventaire"
        self.apres_succes = None

        self._style_ttk()
        self._construire_entete()
        self._construire_reglages()
        self._construire_corps()
        self.choisir_etape("inventaire")
        self.rafraichir_stats()
        self._pomper()
        self._pulser(True)
        racine.protocol("WM_DELETE_WINDOW", self._quitter)

    # ---------------------------------------------------------------- réglages
    def _charger_reglages(self) -> dict:
        try:
            return json.loads(FICHIER_REGLAGES.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _sauver_reglages(self) -> None:
        donnees = {
            "biblio": self.v_biblio.get(), "csv": self.v_csv.get(), "imdb": self.v_imdb.get(),
            "hallmark": self.v_hallmark.get(), "hallmark_brut": self.v_hallmark_brut.get(),
            "secours": self.v_secours.get(), "reessayer": self.v_reessayer.get(), "studio": self.v_studio.get(),
            "sans_renommage": self.v_sans_renommage.get(), "dest_hallmark": self.v_dest_hallmark.get(),
            "non_hallmark": self.v_non_hallmark.get(), "dossiers_vides": self.v_dossiers_vides.get(),
            "dest_studios": self.v_dest_studios.get(),
            "series_programmation": self.series_programmation, "taille_petite_serie": self.taille_petite_serie,
            "statuts": {cle: ("idle" if s in ("encours", "erreur") else s) for cle, s in self.statuts.items()},
        }
        try:
            FICHIER_REGLAGES.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _quitter(self) -> None:
        if self.processus and not messagebox.askyesno("Quitter", "Une étape est en cours. L'interrompre et quitter ?"):
            return
        if self.processus:
            self.processus.terminate()
        self._sauver_reglages()
        self.racine.destroy()

    # ---------------------------------------------------------------- construction
    def _style_ttk(self) -> None:
        from tkinter import ttk
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Vertical.TScrollbar", background=C["ligne"], troughcolor=C["console"], bordercolor=C["console"],
            arrowcolor=C["mauve"], lightcolor=C["ligne"], darkcolor=C["ligne"], relief="flat",
        )
        style.map("Vertical.TScrollbar", background=[("active", C["rose"])])
        self.ttk = ttk

    def _construire_entete(self) -> None:
        zone = tk.Canvas(self.racine, height=62, bg=C["fond"], highlightthickness=0)
        zone.pack(fill="x", padx=18, pady=(10, 0))
        zone.create_text(21, 26, text="CINÉ-CONSOLE", anchor="w", font=self.f_logo, fill=melange(C["mauve"], C["fond"], 0.7))
        zone.create_text(18, 23, text="CINÉ-CONSOLE", anchor="w", font=self.f_logo, fill=C["rose"])
        zone.create_text(
            290, 30, anchor="w", font=self.f_ui, fill=C["discret"],
            text="inventaire  >  IMDb  >  renommage  >  doublons  >  Hallmark",
        )
        self.ligne_neon = zone

        def tracer(_e=None):
            zone.delete("trait")
            largeur = zone.winfo_width()
            for x in range(0, largeur, 6):
                zone.create_rectangle(x, 56, x + 4, 58, fill=melange(C["mauve"], C["rose"], x / max(1, largeur)), outline="", tags="trait")
        zone.bind("<Configure>", tracer)

    def _construire_reglages(self) -> None:
        cadre = tk.Frame(self.racine, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
        cadre.pack(fill="x", padx=18, pady=(8, 0))
        interieur = tk.Frame(cadre, bg=C["panneau"])
        interieur.pack(fill="x", padx=12, pady=8)
        interieur.columnconfigure(0, weight=1)
        interieur.columnconfigure(1, weight=1)
        champs = [
            ("Dossier des films", self.v_biblio, "dossier"),
            ("CSV d'inventaire", self.v_csv, "csv_sortie"),
            ("Dossier des datasets IMDb", self.v_imdb, "dossier"),
            ("CSV Hallmark (imdb_id)", self.v_hallmark, "fichier"),
        ]
        for i, (libelle, variable, mode) in enumerate(champs):
            champ = ChampChemin(interieur, libelle, variable, mode, self.f_ui)
            champ.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 14) if i % 2 == 0 else 0, pady=3)
            if variable is self.v_csv:
                variable.trace_add("write", lambda *_: self.racine.after(400, self.rafraichir_stats))

    def _construire_corps(self) -> None:
        corps = tk.Frame(self.racine, bg=C["fond"])
        corps.pack(fill="both", expand=True, padx=18, pady=10)
        corps.columnconfigure(1, weight=1)
        corps.rowconfigure(0, weight=1)

        # Colonne de gauche : les étapes.
        rail = tk.Frame(corps, bg=C["panneau"], width=262, highlightthickness=1, highlightbackground=C["ligne"])
        rail.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        rail.grid_propagate(False)
        tk.Label(rail, text="ÉTAPES", bg=C["panneau"], fg=C["discret"], font=self.f_gras).pack(anchor="w", padx=14, pady=(12, 6))
        self.items_rail: dict[str, dict] = {}
        for cle, numero, titre, sous_titre in ETAPES:
            self._creer_item_rail(rail, cle, numero, titre, sous_titre)
        legende = tk.Frame(rail, bg=C["panneau"])
        legende.pack(side="bottom", fill="x", padx=14, pady=12)
        for texte, couleur in (("à faire", "discret"), ("en cours", "mauve"), ("terminé", "vert"), ("aperçu fait", "ambre"), ("erreur", "rouge")):
            ligne = tk.Frame(legende, bg=C["panneau"])
            ligne.pack(anchor="w")
            tk.Label(ligne, text="●", fg=C[couleur], bg=C["panneau"], font=self.f_ui).pack(side="left")
            tk.Label(ligne, text=" " + texte, fg=C["discret"], bg=C["panneau"], font=self.f_ui).pack(side="left")

        # Colonne de droite.
        droite = tk.Frame(corps, bg=C["fond"])
        droite.grid(row=0, column=1, sticky="nsew")
        droite.columnconfigure(0, weight=1)
        droite.rowconfigure(3, weight=1)

        self.cadre_tuiles = tk.Frame(droite, bg=C["fond"])
        self.cadre_tuiles.grid(row=0, column=0, sticky="ew")
        self.tuiles: dict[str, tk.Label] = {}
        self.legendes: dict[str, tk.Label] = {}
        definitions = [
            ("videos", "vidéos", "mauve"), ("sures", "IDs sûrs", "vert"), ("averifier", "à vérifier", "ambre"),
            ("nontraites", "non cherchés", "discret"), ("doublons", "films en double", "rose"), ("ranges", "films classés", "mauve"),
        ]
        for i, (cle, legende, couleur) in enumerate(definitions):
            self.cadre_tuiles.columnconfigure(i, weight=1, uniform="tuile")
            tuile = tk.Frame(self.cadre_tuiles, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
            tuile.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            nombre = tk.Label(tuile, text="-", bg=C["panneau"], fg=C[couleur], font=self.f_grand)
            nombre.pack(anchor="w", padx=12, pady=(6, 0))
            etiquette = tk.Label(tuile, text=legende, bg=C["panneau"], fg=C["discret"], font=self.f_ui)
            etiquette.pack(anchor="w", padx=12, pady=(0, 8))
            self.tuiles[cle], self.legendes[cle] = nombre, etiquette

        self.zone_panneau = tk.Frame(droite, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
        self.zone_panneau.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        self.zone_panneau.columnconfigure(0, weight=1)
        self.panneaux: dict[str, tk.Frame] = {}
        self.descriptions: list[tk.Label] = []
        constructeurs = {
            "inventaire": self._panneau_inventaire, "imdb": self._panneau_imdb, "renommer": self._panneau_renommer,
            "doublons": self._panneau_doublons, "prepa": self._panneau_prepa, "hallmark": self._panneau_hallmark,
            "studios": self._panneau_studios, "annuler": self._panneau_annuler,
        }
        for cle, *_ in ETAPES:
            cadre = tk.Frame(self.zone_panneau, bg=C["panneau"])
            cadre.grid(row=0, column=0, sticky="nsew", padx=16, pady=12)
            constructeurs[cle](cadre)
            self.panneaux[cle] = cadre
        self.zone_panneau.bind("<Configure>", lambda e: [d.config(wraplength=max(300, e.width - 60)) for d in self.descriptions])

        # Progression.
        cadre_prog = tk.Frame(droite, bg=C["fond"])
        cadre_prog.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        cadre_prog.columnconfigure(0, weight=1)
        self.l_statut = tk.Label(cadre_prog, text="Prêt.", bg=C["fond"], fg=C["texte"], font=self.f_gras, anchor="w")
        self.l_statut.grid(row=0, column=0, sticky="w")
        self.l_temps = tk.Label(cadre_prog, text="", bg=C["fond"], fg=C["discret"], font=self.f_ui)
        self.l_temps.grid(row=0, column=1, sticky="e", padx=(8, 0))
        self.barre = BarreProgression(cadre_prog)
        self.barre.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.b_stop = BoutonNeon(cadre_prog, "STOP", self.arreter, C["rouge"], fond=C["fond"], police=self.f_gras)
        self.b_stop.config(pady=2)
        self.b_stop.grid(row=1, column=1, padx=(8, 0), pady=(4, 0))
        self.b_stop.activer(False)

        # Console.
        cadre_console = tk.Frame(droite, bg=C["console"], highlightthickness=1, highlightbackground=C["ligne"])
        cadre_console.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        cadre_console.columnconfigure(0, weight=1)
        cadre_console.rowconfigure(0, weight=1)
        self.console = tk.Text(
            cadre_console, bg=C["console"], fg="#cfc9ff", font=self.f_mono, relief="flat", wrap="word", height=8,
            insertbackground=C["mauve"], selectbackground=C["panneau2"], padx=10, pady=8, state="disabled", highlightthickness=0,
        )
        self.console.grid(row=0, column=0, sticky="nsew")
        barre_defilement = self.ttk.Scrollbar(cadre_console, orient="vertical", command=self.console.yview)
        barre_defilement.grid(row=0, column=1, sticky="ns")
        self.console.config(yscrollcommand=barre_defilement.set)
        for nom, couleur in (("err", C["rouge"]), ("warn", C["ambre"]), ("ok", C["vert"]), ("fleche", C["lavande"]), ("titre", C["rose"]), ("discret", C["discret"])):
            self.console.tag_config(nom, foreground=couleur)
        effacer = BoutonNeon(cadre_console, "vider", self._vider_console, C["discret"], fond=C["console"], police=self.f_ui)
        effacer.config(padx=8, pady=0)
        effacer.place(relx=1.0, x=-26, y=4, anchor="ne")
        self._ecrire("Bienvenue. Renseignez les 4 champs du haut, puis suivez les étapes de gauche à droite.\n", "discret")

    def _creer_item_rail(self, rail, cle, numero, titre, sous_titre) -> None:
        cadre = tk.Frame(rail, bg=C["panneau"], cursor="hand2")
        cadre.pack(fill="x", pady=1)
        barre = tk.Frame(cadre, bg=C["panneau"], width=3)
        barre.pack(side="left", fill="y")
        point = tk.Label(cadre, text="●", bg=C["panneau"], fg=C["discret"], font=self.f_ui)
        point.pack(side="left", padx=(10, 6))
        textes = tk.Frame(cadre, bg=C["panneau"])
        textes.pack(side="left", fill="x", pady=7)
        l_titre = tk.Label(textes, text=f"{numero}  {titre}", bg=C["panneau"], fg=C["texte"], font=self.f_gras, anchor="w")
        l_titre.pack(anchor="w")
        l_sous = tk.Label(textes, text=sous_titre, bg=C["panneau"], fg=C["discret"], font=self.f_ui, anchor="w")
        l_sous.pack(anchor="w")
        widgets = [cadre, barre, point, textes, l_titre, l_sous]
        for widget in widgets:
            widget.bind("<Button-1>", lambda _e, c=cle: self.choisir_etape(c))
        self.items_rail[cle] = {"widgets": widgets, "barre": barre, "point": point}

    # ---------------------------------------------------------------- panneaux d'étapes
    def _entete_panneau(self, cadre, titre, texte) -> None:
        tk.Label(cadre, text=titre, bg=C["panneau"], fg=C["mauve"], font=self.f_titre, anchor="w").pack(anchor="w")
        description = tk.Label(cadre, text=texte, bg=C["panneau"], fg=C["discret"], font=self.f_ui, justify="left", anchor="w", wraplength=700)
        description.pack(anchor="w", pady=(2, 8))
        self.descriptions.append(description)

    def _rangee_boutons(self, cadre, boutons, titre="") -> None:
        if titre:
            tk.Label(cadre, text=titre, bg=C["panneau"], fg=C["texte"], font=self.f_gras).pack(anchor="w", pady=(8, 3))
        rangee = tk.Frame(cadre, bg=C["panneau"])
        rangee.pack(anchor="w", pady=(4, 0))
        for texte, couleur, commande in boutons:
            bouton = BoutonNeon(rangee, texte, commande, couleur, police=self.f_gras)
            bouton.pack(side="left", padx=(0, 10))
            self.boutons_actions.append(bouton)

    def _panneau_inventaire(self, cadre) -> None:
        self._entete_panneau(
            cadre, "1 · Inventaire",
            "Parcourt le dossier des films (sous-dossiers compris) et note, pour chaque vidéo, les langues audio et les "
            "sous-titres intégrés (via ffprobe). Crée le CSV d'inventaire utilisé par toutes les autres étapes. "
            "La barre de progression avance fichier par fichier.",
        )
        self._rangee_boutons(cadre, [("LANCER L'INVENTAIRE", C["mauve"], self.act_inventaire)])

    def _panneau_imdb(self, cadre) -> None:
        self._entete_panneau(
            cadre, "2 · Trouver les IMDb ID",
            "Associe chaque film à son IMDb ID, ses titres français et anglais et son année. Les cas douteux sont marqués "
            "« à vérifier » : ouvrez le CSV, corrigez imdb_id (ou écrivez « ok » dans statut_imdb), enregistrez, fermez Excel "
            "puis relancez cette étape. La lecture de title.akas prend plusieurs minutes : c'est normal.",
        )
        CaseNeon(
            cadre, "Recherche de secours : chercher le titre à l'intérieur du nom de fichier", self.v_secours, self.f_ui,
            "Décochée = plus rapide. Cochée, les films introuvables en recherche stricte sont testés avec toutes les suites de mots "
            "de leur nom (ex. « Inception_blabla_h34.mp4 »). Les propositions restent toujours « à vérifier ».",
        ).pack(anchor="w", pady=(0, 4))
        CaseNeon(
            cadre, "Retenter les films « à vérifier » que je n'ai pas touchés", self.v_reessayer, self.f_ui,
            "Option --reessayer : à utiliser après avoir corrigé un nom de fichier ou changé la recherche de secours.",
        ).pack(anchor="w", pady=(0, 4))
        CaseNeon(
            cadre, "Chercher le studio de production (Wikidata, nécessite Internet)", self.v_studio, self.f_ui,
            "Les genres sont toujours ajoutés (en local). Le studio (Disney, DreamWorks...) est demandé à Wikidata une seule fois "
            "par film puis gardé dans cache_studios.json. Pour en saisir un à la main : fichier studios_locaux.csv (imdb_id;studio).",
        ).pack(anchor="w", pady=(0, 4))
        self._rangee_boutons(cadre, [
            ("LANCER LA RECHERCHE", C["mauve"], self.act_imdb),
            ("OUVRIR LE CSV (contrôle manuel)", C["rose"], self.act_ouvrir_csv),
        ])

    def _panneau_renommer(self, cadre) -> None:
        self._entete_panneau(
            cadre, "3 · Renommer les films",
            "Renomme chaque film au format « titre fr - titre en (année) [audio] [ST sous-titres] ». Seuls les films dont l'ID est "
            "« automatique » ou « vérifié » sont concernés. L'aperçu n'écrit rien ; « appliquer » renomme et garde un historique.",
        )
        self._rangee_boutons(cadre, [
            ("APERÇU", C["mauve"], lambda: self.act_simple("renommer", "renommer_films.py", False)),
            ("APPLIQUER", C["rose"], lambda: self.act_simple("renommer", "renommer_films.py", True)),
        ])

    def _panneau_doublons(self, cadre) -> None:
        self._entete_panneau(
            cadre, "4 · Trier les doublons",
            "Deux fichiers sont des doublons s'ils ont le même IMDb ID (langues et sous-titres ne comptent pas). Trois temps : "
            "rassembler les copies dans _Doublons, supprimer à la main celles dont vous ne voulez plus, puis remettre les "
            "versions gardées à leur place.",
        )
        self._rangee_boutons(cadre, [
            ("APERÇU", C["mauve"], lambda: self.act_doublons("rassembler", False)),
            ("RASSEMBLER", C["rose"], lambda: self.act_doublons("rassembler", True)),
        ], "1 · Rassembler les doublons")
        self._rangee_boutons(cadre, [("OUVRIR LE DOSSIER _Doublons", C["vert"], self.act_ouvrir_doublons)], "2 · Vous supprimez les versions en trop")
        self._rangee_boutons(cadre, [
            ("APERÇU", C["mauve"], lambda: self.act_doublons("remettre", False)),
            ("REMETTRE", C["rose"], lambda: self.act_doublons("remettre", True)),
        ], "3 · Remettre les versions conservées")
        CaseNeon(cadre, "Remettre sous le nom d'origine (sans renommer au format standard)", self.v_sans_renommage, self.f_ui).pack(anchor="w", pady=(6, 0))
        CaseNeon(cadre, "Au rassemblement : supprimer les dossiers d'origine devenus vides", self.v_dossiers_vides, self.f_ui).pack(anchor="w", pady=(4, 0))

    def _panneau_prepa(self, cadre) -> None:
        self._entete_panneau(
            cadre, "5a · Préparer le CSV Hallmark (une seule fois)",
            "Le CSV Hallmark d'origine n'a pas d'imdb_id. Cette étape l'ajoute à partir des datasets IMDb. S'il reste des cas "
            "ambigus, un fichier « _a_corriger » est créé : corrigez-y la colonne imdb_id, puis fusionnez. Le résultat est "
            "automatiquement proposé à l'étape 5b.",
        )
        ChampChemin(cadre, "CSV Hallmark d'origine", self.v_hallmark_brut, "fichier", self.f_ui).pack(fill="x", pady=(0, 4))
        self._rangee_boutons(cadre, [
            ("1 · ENRICHIR", C["mauve"], self.act_enrichir),
            ("OUVRIR LE CSV À CORRIGER", C["rose"], self.act_ouvrir_a_corriger),
            ("2 · FUSIONNER", C["vert"], self.act_fusionner),
        ])

    def _panneau_hallmark(self, cadre) -> None:
        self._entete_panneau(
            cadre, "5b · Ranger les films Hallmark",
            "Croise l'IMDb ID de vos films avec le CSV Hallmark (champ du haut) et range chaque film dans <dossier des films>/"
            "<seasonal programming>/, ou dans Série/<nom de la série>/ s'il appartient à une série. À faire de préférence après "
            "le tri des doublons. Pour les petites séries (2 à 5 films), vous pouvez choisir de les ranger selon leur "
            "seasonal programming plutôt que dans Série/.",
        )
        ligne = tk.Frame(cadre, bg=C["panneau"])
        ligne.pack(anchor="w", pady=(0, 8))
        BoutonNeon(ligne, "CHOISIR LES PETITES SÉRIES…", self.dialogue_series, C["vert"], police=self.f_gras).pack(side="left")
        self.l_series = tk.Label(ligne, text="", bg=C["panneau"], fg=C["discret"], font=self.f_ui)
        self.l_series.pack(side="left", padx=12)
        self._maj_resume_series()
        ChampChemin(cadre, "Destination Hallmark", self.v_dest_hallmark, "dossier", self.f_ui,
                    aide="Vide = dans le dossier des films (comportement actuel). Créé s'il n'existe pas.").pack(fill="x", pady=(0, 4))
        ChampChemin(cadre, "Films non Hallmark", self.v_non_hallmark, "dossier", self.f_ui,
                    aide="Vide = laissés en place. Sinon déplacés dans ce dossier.").pack(fill="x", pady=(0, 6))
        CaseNeon(cadre, "Supprimer les dossiers devenus vides après le déplacement", self.v_dossiers_vides, self.f_ui,
                 "Jamais le dossier des films ni les destinations. Les corbeilles ($RECYCLE.BIN, .Trash...) ne sont jamais touchées.").pack(anchor="w", pady=(0, 6))
        self._rangee_boutons(cadre, [
            ("APERÇU", C["mauve"], lambda: self.act_simple("hallmark", "classer_hallmark.py", False)),
            ("APPLIQUER", C["rose"], lambda: self.act_simple("hallmark", "classer_hallmark.py", True)),
        ])

    def _panneau_studios(self, cadre) -> None:
        self._entete_panneau(
            cadre, "6 · Classer par studio et par catégorie",
            "Pour les films qui ne sont pas Hallmark : les range dans <Studio>/<Movies>/<Catégorie>/, par exemple "
            "Disney/Movies/Animation/. Vous choisissez les groupes de studios (ex. tout ce qui est Disney, Pixar, Marvel sous « Disney ») "
            "et les catégories de genres. Un film dont le studio n'est dans aucun groupe reste en place. Nécessite l'étape 2 "
            "(colonnes genres et studio). Les films Hallmark ne sont jamais touchés (le CSV Hallmark du champ du haut sert à les reconnaître).",
        )
        ligne = tk.Frame(cadre, bg=C["panneau"])
        ligne.pack(anchor="w", pady=(0, 8))
        BoutonNeon(ligne, "STUDIOS ET CATÉGORIES…", self.dialogue_studios, C["vert"], police=self.f_gras).pack(side="left")
        BoutonNeon(ligne, "OUVRIR LE FICHIER (AVANCÉ)", self.act_ouvrir_config_studios, C["discret"], police=self.f_gras).pack(side="left", padx=10)
        ChampChemin(cadre, "Destination studios", self.v_dest_studios, "dossier", self.f_ui,
                    aide="Vide = « Films non Hallmark » (5b) s'il est renseigné, sinon le dossier des films.").pack(fill="x", pady=(0, 6))
        CaseNeon(cadre, "Supprimer les dossiers devenus vides après le déplacement", self.v_dossiers_vides, self.f_ui,
                 "Jamais le dossier des films ni la destination.").pack(anchor="w", pady=(0, 6))
        self._rangee_boutons(cadre, [
            ("VOIR MES STUDIOS ET GENRES", C["vert"], self.act_lister_studios),
            ("APERÇU", C["mauve"], lambda: self.act_studios(False)),
            ("APPLIQUER", C["rose"], lambda: self.act_studios(True)),
        ])

    def _panneau_annuler(self, cadre) -> None:
        self._entete_panneau(
            cadre, "↩ Revenir en arrière",
            "Annule un renommage, un classement (Hallmark ou par studio) ou un tri de doublons à partir de son CSV d'historique : chaque fichier "
            "retourne à son ancien emplacement et l'inventaire est mis à jour. Les historiques sont ceux du dossier du CSV d'inventaire. "
            "Une annulation écrit elle-même un historique : on peut donc aussi l'annuler.",
        )
        zone = tk.Frame(cadre, bg=C["panneau"])
        zone.pack(fill="x")
        self.liste_hist = tk.Listbox(
            zone, height=5, bg=C["panneau2"], fg=C["texte"], font=self.f_mono, selectbackground=C["mauve"],
            selectforeground=C["fond"], activestyle="none", highlightthickness=1, highlightbackground=C["ligne"],
            highlightcolor=C["mauve"], bd=0, exportselection=False,
        )
        defilement = self.ttk.Scrollbar(zone, orient="vertical", command=self.liste_hist.yview)
        self.liste_hist.config(yscrollcommand=defilement.set)
        defilement.pack(side="right", fill="y")
        self.liste_hist.pack(side="left", fill="x", expand=True)
        CaseNeon(cadre, "Supprimer les dossiers devenus vides après l'annulation", self.v_dossiers_vides, self.f_ui).pack(anchor="w", pady=(8, 0))
        self._rangee_boutons(cadre, [
            ("APERÇU DE L'ANNULATION", C["mauve"], lambda: self.act_annuler(False)),
            ("ANNULER CETTE OPÉRATION", C["rose"], lambda: self.act_annuler(True)),
            ("ACTUALISER", C["vert"], self.rafraichir_historiques),
            ("AUTRE FICHIER…", C["discret"], self.choisir_historique),
        ])

    # ---------------------------------------------------------------- navigation / états
    def choisir_etape(self, cle: str) -> None:
        self.etape_choisie = cle
        self.panneaux[cle].tkraise()
        if cle == "annuler":
            self.rafraichir_historiques()
        self._peindre_rail()

    def _peindre_rail(self, impulsion=True) -> None:
        for cle, item in self.items_rail.items():
            selection = cle == self.etape_choisie
            fond = C["panneau2"] if selection else C["panneau"]
            for widget in item["widgets"]:
                widget.config(bg=fond)
            item["barre"].config(bg=C["rose"] if selection else fond)
            statut = self.statuts.get(cle, "idle")
            couleur = C[COULEUR_STATUT[statut]]
            if statut == "encours" and not impulsion:
                couleur = melange(couleur, fond, 0.7)
            item["point"].config(fg=couleur)

    def _pulser(self, etat: bool) -> None:
        if "encours" in self.statuts.values():
            self._peindre_rail(etat)
        self.racine.after(450, lambda: self._pulser(not etat))

    def poser_statut(self, cle: str, statut: str) -> None:
        self.statuts[cle] = statut
        self._peindre_rail()

    # ---------------------------------------------------------------- console
    def _ecrire(self, texte: str, balise: str = "") -> None:
        self.console.config(state="normal")
        self.console.insert("end", texte, balise)
        if int(self.console.index("end-1c").split(".")[0]) > 6000:
            self.console.delete("1.0", "1000.0")
        self.console.see("end")
        self.console.config(state="disabled")

    def _vider_console(self) -> None:
        self.console.config(state="normal")
        self.console.delete("1.0", "end")
        self.console.config(state="disabled")

    @staticmethod
    def _balise(ligne: str) -> str:
        bas = ligne.lower().strip()
        if bas.startswith(("erreur", "échec", "echec", "traceback")) or "impossible" in bas[:40]:
            return "err"
        if bas.startswith("avertissement") or "attention" in bas[:20]:
            return "warn"
        if bas.startswith("->") or "  ->" in ligne[:6]:
            return "fleche"
        if re.search(r"terminé|mis à jour|déplacé|renommé|remis|rassemblé|fichier écrit|historique", bas):
            return "ok"
        return ""

    # ---------------------------------------------------------------- exécution d'un script
    def erreur(self, message: str) -> None:
        messagebox.showwarning("À corriger avant de lancer", message)

    def _chemin_csv(self, doit_exister=True) -> Path | None:
        texte = self.v_csv.get().strip()
        if not texte:
            self.erreur("Indiquez le CSV d'inventaire (champ du haut).")
            return None
        chemin = Path(texte)
        if doit_exister and not chemin.is_file():
            self.erreur(f"Le CSV d'inventaire n'existe pas encore :\n{chemin}\n\nLancez d'abord l'étape 1 (Inventaire).")
            return None
        return chemin

    def _dossier_biblio(self) -> Path | None:
        texte = self.v_biblio.get().strip()
        if not texte or not Path(texte).is_dir():
            self.erreur("Indiquez le dossier des films (champ du haut) : il doit exister.")
            return None
        return Path(texte)

    def lancer(self, cle: str, script: str, arguments: list, suivi=None, apercu=False, apres_succes=None, cwd=None) -> None:
        if self.processus:
            return
        commande = [python_exe(), "-u", str(DOSSIER_SCRIPTS / script), *map(str, arguments)]
        csv_parent = Path(self.v_csv.get()).parent if self.v_csv.get().strip() else DOSSIER_SCRIPTS
        cwd = cwd or (csv_parent if csv_parent.is_dir() else DOSSIER_SCRIPTS)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform.startswith("win") else {}
        self._ecrire("\n> " + " ".join(f'"{c}"' if " " in c else c for c in [Path(script).name, *map(str, arguments)]) + "\n", "titre")
        try:
            self.processus = subprocess.Popen(
                commande, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                encoding="utf-8", errors="replace", bufsize=1, cwd=str(cwd), env=env, **options,
            )
        except OSError as erreur:
            self._ecrire(f"Échec du lancement : {erreur}\n", "err")
            return
        self.interrompu, self.etape_en_cours, self.debut = False, cle, time.time()
        self.apres_succes, self.est_apercu = apres_succes, apercu
        self.suivi, self.suivi_etat = suivi, {"phase": 0, "total": 5}
        self.poser_statut(cle, "encours")
        self._verrouiller(True)
        self.l_statut.config(text="Démarrage…", fg=C["mauve"])
        self.barre.indetermine()
        threading.Thread(target=self._lire_sortie, args=(self.processus,), daemon=True).start()

    def _lire_sortie(self, processus: subprocess.Popen) -> None:
        for ligne in processus.stdout:
            self.file.put(("ligne", ligne.rstrip("\r\n")))
        self.file.put(("fin", processus.wait()))

    def _verrouiller(self, occupe: bool) -> None:
        for bouton in self.boutons_actions:
            bouton.activer(not occupe)
        self.b_stop.activer(occupe)

    def arreter(self) -> None:
        if self.processus and messagebox.askyesno(
            "Arrêter", "Arrêter l'étape en cours ?\n\nSi des fichiers étaient en cours de déplacement, relancez un aperçu pour voir où l'on en est."
        ):
            self.interrompu = True
            self.processus.terminate()

    def _pomper(self) -> None:
        try:
            for _ in range(400):
                genre, valeur = self.file.get_nowait()
                if genre == "ligne":
                    self._traiter_ligne(valeur)
                else:
                    self._terminer(valeur)
        except queue.Empty:
            pass
        if self.processus:
            ecoule = int(time.time() - self.debut)
            self.l_temps.config(text=f"{ecoule // 60:02d}:{ecoule % 60:02d}" + self.suivi_etat.get("reste", ""))
        self.racine.after(60, self._pomper)

    def _traiter_ligne(self, ligne: str) -> None:
        if ligne.startswith("PROGRES "):
            if self.suivi:
                self.suivi(ligne)
            return
        self._ecrire(ligne + "\n", self._balise(ligne))
        if self.suivi and ligne.strip():
            self.suivi(ligne)

    def _terminer(self, code: int) -> None:
        cle = self.etape_en_cours
        self.processus = None
        self.suivi_etat.pop("reste", None)
        ecoule = int(time.time() - self.debut)
        duree = f"{ecoule // 60} min {ecoule % 60:02d} s" if ecoule >= 60 else f"{ecoule} s"
        if self.interrompu:
            self.poser_statut(cle, "erreur")
            self.barre.fini(False)
            self.l_statut.config(text=f"Interrompu après {duree}.", fg=C["ambre"])
            self._ecrire(f"— interrompu après {duree} —\n", "warn")
        elif code == 0:
            self.poser_statut(cle, "apercu" if self.est_apercu else "ok")
            if self.est_apercu:
                self.apercus.add(cle)
            self.barre.fini(True)
            self.l_statut.config(
                text=f"Aperçu terminé en {duree} : rien n'a été modifié." if self.est_apercu else f"Terminé en {duree}.",
                fg=C["ambre"] if self.est_apercu else C["vert"],
            )
            self._ecrire(f"— terminé en {duree} —\n", "ok")
            if self.apres_succes:
                self.apres_succes()
        else:
            self.poser_statut(cle, "erreur")
            self.barre.fini(False)
            self.l_statut.config(text=f"Échec (code {code}) après {duree}. Lisez la console.", fg=C["rouge"])
            self._ecrire(f"— échec (code {code}) —\n", "err")
        self._verrouiller(False)
        self._sauver_reglages()
        self.rafraichir_stats()
        self.rafraichir_historiques()

    # ---------------------------------------------------------------- suivi de progression
    def suivi_inventaire(self, ligne: str) -> None:
        trouve = re.match(r"PROGRES (\d+)/(\d+)", ligne)
        if trouve:
            fait, total = int(trouve.group(1)), int(trouve.group(2))
            fraction = fait / max(1, total)
            self.barre.determine(fraction)
            self.l_statut.config(text=f"Analyse des fichiers : {fait} / {total}  ({fraction:.0%})", fg=C["mauve"])
            ecoule = time.time() - self.debut
            if fraction > 0.02:
                reste = int(ecoule / fraction * (1 - fraction))
                self.suivi_etat["reste"] = f"   reste ~ {reste // 60} min {reste % 60:02d} s" if reste >= 60 else f"   reste ~ {reste} s"
        elif "éléments trouvés" in ligne:
            self.l_statut.config(text=ligne, fg=C["mauve"])

    def suivi_imdb(self, ligne: str) -> None:
        etat = self.suivi_etat
        if re.match(r"Lecture des? ", ligne):
            etat["phase"] += 1
            if ligne.startswith("Lecture des titres (title.basics)") and etat["phase"] == 1:
                etat["total"] = 2  # aucune recherche à faire : seulement les titres
            total = etat["total"]
            self.barre.phase((etat["phase"] - 1) / total, 1 / total)
            self.l_statut.config(text=f"Phase {etat['phase']}/{total} · {ligne.rstrip('.')}", fg=C["mauve"])
        elif "films à identifier" in ligne or "films dans l'inventaire" in ligne:
            self.l_statut.config(text=ligne, fg=C["mauve"])

    def suivi_generique(self, ligne: str) -> None:
        if ligne.strip():
            self.l_statut.config(text=ligne.strip()[:110], fg=C["mauve"])

    # ---------------------------------------------------------------- actions : étapes
    def act_inventaire(self) -> None:
        biblio, csv = self._dossier_biblio(), self._chemin_csv(doit_exister=False)
        if not biblio or not csv:
            return
        if shutil.which("ffprobe") is None:
            self.erreur("ffprobe est introuvable. Installez FFmpeg :\n  Windows : winget install ffmpeg\n  macOS : brew install ffmpeg\n  Linux : sudo apt install ffmpeg\n\nPuis relancez cette interface.")
            return
        arguments = [biblio, "-o", csv]
        if csv.exists():
            if not messagebox.askyesno(
                "CSV déjà existant",
                f"{csv.name} existe déjà.\n\nLe remplacer ? Les colonnes IMDb déjà remplies (et vos corrections) seront PERDUES.",
                icon="warning",
            ):
                return
            arguments.append("--ecraser")
        self.lancer("inventaire", "inventaire_films.py", arguments, suivi=self.suivi_inventaire)

    def act_imdb(self) -> None:
        csv = self._chemin_csv()
        if not csv:
            return
        dossier = Path(self.v_imdb.get().strip() or ".")
        manquants = [n for n in ("title.basics", "title.akas", "title.ratings") if not (dossier / f"{n}.tsv.gz").is_file()]
        if manquants:
            self.erreur(
                f"Fichiers IMDb introuvables dans :\n{dossier}\n\nManquants : {', '.join(m + '.tsv.gz' for m in manquants)}\n\n"
                "Téléchargez-les (sans les décompresser) sur https://datasets.imdbws.com/"
            )
            return
        arguments = [csv, "--imdb-dir", dossier]
        if self.v_reessayer.get():
            arguments.append("--reessayer")
        if not self.v_secours.get():
            arguments.append("--sans-recherche-dans-nom")
        if not self.v_studio.get():
            arguments.append("--sans-studio")
        self.lancer("imdb", "trouver_imdb_id.py", arguments, suivi=self.suivi_imdb)

    def act_ouvrir_csv(self) -> None:
        csv = self._chemin_csv()
        if csv:
            ouvrir_dans_systeme(csv)

    def _confirmer_application(self, cle: str, action: str) -> bool:
        avertissement = "" if cle in self.apercus else "\n\nVous n'avez pas encore lancé d'APERÇU pour cette étape pendant cette session."
        return messagebox.askyesno(
            "Appliquer pour de bon ?",
            f"Cette étape va {action} réellement vos fichiers. Un historique CSV est écrit pour pouvoir revenir en arrière.{avertissement}\n\nContinuer ?",
            icon="warning",
        )

    def act_simple(self, cle: str, script: str, appliquer: bool) -> None:
        csv = self._chemin_csv()
        if not csv:
            return
        arguments: list = [csv]
        if cle == "hallmark":
            biblio = self._dossier_biblio()
            hallmark = self.v_hallmark.get().strip()
            if not biblio:
                return
            if not hallmark or not Path(hallmark).is_file():
                self.erreur("Indiquez le CSV Hallmark (champ du haut). Il doit contenir une colonne imdb_id : sinon passez par l'étape 5a.")
                return
            destination = self.v_dest_hallmark.get().strip() or str(biblio)
            arguments += ["--hallmark", hallmark, "--racine", destination, "--bibliotheque", biblio]
            non_hallmark = self.v_non_hallmark.get().strip()
            if non_hallmark:
                arguments += ["--dossier-non-hallmark", non_hallmark]
            for nom in self.series_programmation:
                arguments += ["--suivre-programmation", nom]
            if self.v_dossiers_vides.get():
                arguments.append("--supprimer-dossiers-vides")
        if appliquer:
            if not self._confirmer_application(cle, "renommer" if cle == "renommer" else "déplacer"):
                return
            arguments.append("--appliquer")
        self.lancer(cle, script, arguments, suivi=self.suivi_generique, apercu=not appliquer)

    def act_doublons(self, commande: str, appliquer: bool) -> None:
        csv = self._chemin_csv()
        if not csv:
            return
        arguments: list = [commande, csv]
        if commande == "rassembler":
            biblio = self._dossier_biblio()
            if not biblio:
                return
            arguments += ["--racine", biblio]
            if self.v_dossiers_vides.get():
                arguments.append("--supprimer-dossiers-vides")
        elif self.v_sans_renommage.get():
            arguments.append("--sans-renommage")
        if appliquer:
            if not self._confirmer_application("doublons", "déplacer" if commande == "rassembler" else "remettre en place"):
                return
            arguments.append("--appliquer")
        self.lancer("doublons", "gerer_doublons.py", arguments, suivi=self.suivi_generique, apercu=not appliquer)

    def rafraichir_historiques(self) -> None:
        texte = self.v_csv.get().strip()
        dossier = Path(texte).parent if texte else None
        manuels = [h for h in self.historiques if dossier is None or h.parent != dossier]
        trouves, vus = [], set()
        if dossier and dossier.is_dir():
            for motif, libelle in MOTIFS_HISTORIQUE:  # le premier motif qui reconnaît un fichier l'emporte
                for f in dossier.glob(motif):
                    if f not in vus:
                        vus.add(f)
                        trouves.append((f.stat().st_mtime, f, libelle))
        trouves += [(h.stat().st_mtime, h, "Fichier choisi") for h in manuels if h.is_file()]
        trouves.sort(key=lambda t: t[0], reverse=True)
        self.historiques = [f for _, f, _ in trouves]
        self.liste_hist.delete(0, "end")
        for date, fichier, libelle in trouves:
            try:
                nombre = f"{len(lire_csv(fichier)[1])} ligne(s)"
            except Exception:  # noqa: BLE001
                nombre = "illisible"
            self.liste_hist.insert("end", f"{time.strftime('%d/%m/%Y %H:%M', time.localtime(date))}   {libelle:<24} {nombre:<12} {fichier.name}")
        if self.historiques:
            self.liste_hist.selection_set(0)
        else:
            self.liste_hist.insert("end", "Aucun historique trouvé à côté du CSV d'inventaire.")

    def choisir_historique(self) -> None:
        choix = filedialog.askopenfilename(title="Fichier d'historique", filetypes=[("Fichiers CSV", "*.csv"), ("Tous les fichiers", "*.*")])
        if choix:
            self.historiques.insert(0, Path(choix))
            self.rafraichir_historiques()

    def act_annuler(self, appliquer: bool) -> None:
        csv = self._chemin_csv()
        if not csv:
            return
        selection = self.liste_hist.curselection()
        if not self.historiques or not selection:
            self.erreur("Choisissez d'abord un historique dans la liste.")
            return
        historique = self.historiques[selection[0]]
        biblio = self.v_biblio.get().strip()
        arguments: list = [historique, "--inventaire", csv]
        if biblio:
            arguments += ["--bibliotheque", biblio]
        if self.v_dossiers_vides.get():
            arguments.append("--supprimer-dossiers-vides")
        if appliquer:
            if not self._confirmer_application("annuler", "remettre à leur ancien emplacement"):
                return
            arguments.append("--appliquer")
        self.lancer("annuler", "annuler_historique.py", arguments, suivi=self.suivi_generique, apercu=not appliquer)

    def act_ouvrir_doublons(self) -> None:
        biblio = self._dossier_biblio()
        if not biblio:
            return
        dossier = biblio / DOSSIER_DOUBLONS
        if dossier.is_dir():
            ouvrir_dans_systeme(dossier)
        else:
            self.erreur(f"Le dossier {dossier} n'existe pas encore.\nLancez d'abord « Rassembler » (avec appliquer).")

    # -- Classement par studio
    def _config_studios(self, doit_exister: bool = True) -> Path | None:
        csv = self._chemin_csv()
        if not csv:
            return None
        fichier = csv.with_name("classement_studios.json")
        if doit_exister and not fichier.is_file():
            self.erreur("Aucune configuration pour l'instant.\n\nCliquez d'abord sur « STUDIOS ET CATÉGORIES… » pour choisir vos "
                        "groupes de studios et vos catégories, puis enregistrez.")
            return None
        return fichier

    def act_ouvrir_config_studios(self) -> None:
        fichier = self._config_studios(doit_exister=False)
        if not fichier:
            return
        if not fichier.is_file():
            self.erreur("Le fichier n'existe pas encore : cliquez d'abord sur « STUDIOS ET CATÉGORIES… » et enregistrez.")
            return
        ouvrir_dans_systeme(fichier)

    def act_lister_studios(self) -> None:
        csv = self._chemin_csv()
        if csv:
            self.lancer("studios", "classer_studios.py", ["lister", csv], suivi=self.suivi_generique, apercu=True)

    def act_studios(self, appliquer: bool) -> None:
        csv = self._chemin_csv()
        biblio = self._dossier_biblio() if csv else None
        if not csv or not biblio or not self._config_studios():
            return
        destination = self.v_dest_studios.get().strip() or self.v_non_hallmark.get().strip() or str(biblio)
        arguments: list = ["classer", csv, "--racine", destination, "--bibliotheque", biblio]
        hallmark = self.v_hallmark.get().strip()
        if hallmark and Path(hallmark).is_file():
            arguments += ["--hallmark", hallmark]
        if self.v_dossiers_vides.get():
            arguments.append("--supprimer-dossiers-vides")
        if appliquer:
            if not self._confirmer_application("studios", "déplacer"):
                return
            arguments.append("--appliquer")
        self.lancer("studios", "classer_studios.py", arguments, suivi=self.suivi_generique, apercu=not appliquer)

    def dialogue_studios(self) -> None:
        """Fenêtre pour définir les groupes de studios et les catégories (écrit classement_studios.json)."""
        fichier = self._config_studios(doit_exister=False)
        if not fichier:
            return
        try:
            from classer_studios import CONFIG_MODELE, valider_config, separer_studios
        except ImportError:
            self.erreur("classer_studios.py est introuvable : il doit être dans le même dossier que lancer_gui.py.")
            return
        modele = {k: v for k, v in CONFIG_MODELE.items() if not k.startswith("_")}
        config = dict(modele)
        if fichier.is_file():
            try:
                config.update({k: v for k, v in json.loads(fichier.read_text(encoding="utf-8-sig")).items() if not k.startswith("_")})
            except (OSError, ValueError) as erreur:
                self.erreur(f"{fichier.name} est illisible ({erreur}).\nCorrigez-le (bouton « Ouvrir le fichier ») ou supprimez-le pour repartir de l'exemple.")
                return

        # Studios et genres réellement présents dans l'inventaire (aide à la saisie).
        studios_presents, genres_presents = Counter(), Counter()
        try:
            _, lignes = lire_csv(self._chemin_csv())
            for l in lignes:
                if l.get("type") == "fichier" and est_video(Path(l.get("nom", ""))) and l.get("imdb_id", "").strip():
                    studios_presents.update(separer_studios(l.get("studio", ""))[0])
                    genres_presents.update(g.strip() for g in l.get("genres", "").split(",") if g.strip())
        except Exception:  # noqa: BLE001
            pass

        def en_texte(dico) -> str:
            return "\n".join(f"{nom}: {', '.join(liste if isinstance(liste, list) else [liste])}" for nom, liste in dico.items())

        fenetre = tk.Toplevel(self.racine)
        fenetre.title("Studios et catégories")
        fenetre.configure(bg=C["fond"])
        fenetre.geometry("1180x860")
        fenetre.minsize(980, 700)
        fenetre.transient(self.racine)
        tk.Label(fenetre, text="Studios et catégories", bg=C["fond"], fg=C["mauve"], font=self.f_titre).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(
            fenetre, bg=C["fond"], fg=C["discret"], font=self.f_ui, justify="left", anchor="w", wraplength=1120,
            text="Une ligne par dossier, au format  Nom du dossier: nom 1, nom 2, …   Les films sont rangés dans <Studio>/<Movies>/<Catégorie>/. "
                 "Studios : un film va dans le premier groupe (de haut en bas) dont un nom apparaît en mots entiers dans l'un de ses studios "
                 "(« Disney » reconnaît « Walt Disney Pictures »). Un studio absent de la liste = film laissé en place. "
                 "Catégories : genres IMDb en anglais ou en français ; une ligne peut regrouper plusieurs genres.",
        ).pack(anchor="w", padx=16)

        pied = tk.Frame(fenetre, bg=C["fond"])
        pied.pack(side="bottom", fill="x", padx=16, pady=12)
        corps = tk.Frame(fenetre, bg=C["fond"])
        corps.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        corps.columnconfigure(0, weight=1)
        corps.rowconfigure(0, weight=1)

        def zone_texte(parent, hauteur, contenu, lecture_seule=False):
            cadre_texte = tk.Frame(parent, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
            zone = tk.Text(cadre_texte, height=hauteur, wrap="none", bg=C["panneau2"] if not lecture_seule else C["console"], fg=C["texte"],
                           insertbackground=C["mauve"], relief="flat", font=self.f_mono, undo=True, highlightthickness=0, padx=8, pady=6)
            barre = self.ttk.Scrollbar(cadre_texte, orient="vertical", command=zone.yview)
            zone.config(yscrollcommand=barre.set)
            barre.pack(side="right", fill="y")
            zone.pack(side="left", fill="both", expand=True)
            zone.insert("1.0", contenu)
            if lecture_seule:
                zone.config(state="disabled")
            return cadre_texte, zone

        # Colonne de droite : ce que contient l'inventaire.
        droite = tk.Frame(corps, bg=C["fond"])
        droite.grid(row=0, column=1, sticky="ns", padx=(14, 0))
        tk.Label(droite, text="Dans votre inventaire", bg=C["fond"], fg=C["texte"], font=self.f_gras).pack(anchor="w")
        if studios_presents or genres_presents:
            reference = "STUDIOS (nombre de films)\n" + "\n".join(f"{n:4d}  {nom}" for nom, n in studios_presents.most_common()) \
                + "\n\nGENRES (nombre de films)\n" + "\n".join(f"{n:4d}  {nom}" for nom, n in genres_presents.most_common())
        else:
            reference = "Aucun studio ni genre trouvé.\nLancez l'étape 2 (IMDb ID)."
        cadre_ref, zone_ref = zone_texte(droite, 10, reference, lecture_seule=True)
        zone_ref.config(width=34)
        cadre_ref.pack(fill="both", expand=True, pady=(4, 0))

        gauche = tk.Frame(corps, bg=C["fond"])
        gauche.grid(row=0, column=0, sticky="nsew")
        gauche.columnconfigure(0, weight=1)
        gauche.rowconfigure(1, weight=1)
        gauche.rowconfigure(3, weight=2)
        tk.Label(gauche, text="Groupes de studios (ordre = priorité)", bg=C["fond"], fg=C["texte"], font=self.f_gras).grid(row=0, column=0, sticky="w")
        cadre_studios, t_studios = zone_texte(gauche, 7, en_texte(config["studios"]))
        cadre_studios.grid(row=1, column=0, sticky="nsew", pady=(2, 8))
        tk.Label(gauche, text="Catégories (genres regroupés)", bg=C["fond"], fg=C["texte"], font=self.f_gras).grid(row=2, column=0, sticky="w")
        cadre_cat, t_categories = zone_texte(gauche, 9, en_texte(config["categories"]))
        cadre_cat.grid(row=3, column=0, sticky="nsew", pady=(2, 8))

        options = tk.Frame(gauche, bg=C["fond"])
        options.grid(row=4, column=0, sticky="ew")
        options.columnconfigure(1, weight=1)
        v_films, v_series = tk.StringVar(value=config["dossier_films"]), tk.StringVar(value=config["dossier_series"])
        v_defaut, v_autres = tk.StringVar(value=config["categorie_par_defaut"]), tk.StringVar(value=config["dossier_autres_studios"])
        v_inconnu = tk.StringVar(value=config["dossier_studio_inconnu"])
        v_structure = tk.StringVar(value=", ".join(config["structure"]) if isinstance(config["structure"], list) else "")
        v_ordre = tk.BooleanVar(value=config["priorite_categories"] != "premier_genre_du_film")
        v_distrib = tk.BooleanVar(value=bool(config["inclure_distributeurs"]))
        lignes_options = [
            ("Niveau « films »", v_films, "Nom du dossier pour les films (vide = pas de niveau)"),
            ("Niveau « séries »", v_series, "Pour les épisodes de séries (S01E04)"),
            ("Catégorie par défaut", v_defaut, "Film dont aucun genre n'est dans vos catégories"),
            ("Autres studios", v_autres, "Vide = les films d'un studio non listé restent en place"),
            ("Studio inconnu", v_inconnu, "Vide = les films sans studio restent en place"),
            ("Ordre des niveaux", v_structure, "studio, type, categorie (« studio » obligatoire ; « type » = Movies/Series)"),
        ]
        for i, (libelle, variable, aide) in enumerate(lignes_options):
            tk.Label(options, text=libelle, bg=C["fond"], fg=C["discret"], font=self.f_ui, width=20, anchor="w").grid(row=i, column=0, sticky="w", pady=1)
            tk.Entry(options, textvariable=variable, width=30, bg=C["panneau2"], fg=C["texte"], insertbackground=C["mauve"], relief="flat", font=self.f_ui,
                     highlightthickness=1, highlightbackground=C["ligne"], highlightcolor=C["mauve"]).grid(row=i, column=1, sticky="ew", ipady=2, pady=1)
            tk.Label(options, text=aide, bg=C["fond"], fg=C["discret"], font=self.f_ui, anchor="w").grid(row=i, column=2, sticky="w", padx=(10, 0))
        CaseNeon(options, "La première catégorie de la liste qui convient l'emporte", v_ordre, self.f_ui,
                 "Décoché : le premier genre du film qui appartient à une catégorie décide.", fond=C["fond"]
                 ).grid(row=len(lignes_options), column=0, columnspan=3, sticky="w", pady=(8, 2))
        CaseNeon(options, "Accepter un studio qui n'est que distributeur", v_distrib, self.f_ui,
                 "Les studios marqués « (distrib.) » dans l'inventaire.", fond=C["fond"]
                 ).grid(row=len(lignes_options) + 1, column=0, columnspan=3, sticky="w", pady=(4, 0))

        def lire_blocs(texte: str, nom_bloc: str) -> dict:
            resultat = {}
            for numero, ligne in enumerate(texte.splitlines(), 1):
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#"):
                    continue
                nom, deux_points, liste = ligne.partition(":")
                if not deux_points or not nom.strip():
                    raise ValueError(f"{nom_bloc}, ligne {numero} : format attendu « Nom du dossier: nom 1, nom 2 » (« {ligne} »).")
                resultat[nom.strip()] = [x.strip() for x in liste.split(",") if x.strip()]
            return resultat

        def remplir(source: dict) -> None:
            for zone, cle in ((t_studios, "studios"), (t_categories, "categories")):
                zone.delete("1.0", "end")
                zone.insert("1.0", en_texte(source[cle]))
            for variable, cle in ((v_films, "dossier_films"), (v_series, "dossier_series"), (v_defaut, "categorie_par_defaut"),
                                  (v_autres, "dossier_autres_studios"), (v_inconnu, "dossier_studio_inconnu")):
                variable.set(source[cle])
            v_structure.set(", ".join(source["structure"]))
            v_ordre.set(source["priorite_categories"] != "premier_genre_du_film")
            v_distrib.set(bool(source["inclure_distributeurs"]))

        def enregistrer() -> None:
            try:
                nouveau = {
                    "_aide": CONFIG_MODELE["_aide"],
                    "dossier_films": v_films.get().strip(), "dossier_series": v_series.get().strip(),
                    "structure": [n.strip() for n in v_structure.get().split(",") if n.strip()],
                    "priorite_categories": "ordre_des_categories" if v_ordre.get() else "premier_genre_du_film",
                    "categorie_par_defaut": v_defaut.get().strip(), "inclure_distributeurs": v_distrib.get(),
                    "dossier_autres_studios": v_autres.get().strip(), "dossier_studio_inconnu": v_inconnu.get().strip(),
                    "studios": lire_blocs(t_studios.get("1.0", "end"), "Groupes de studios"),
                    "categories": lire_blocs(t_categories.get("1.0", "end"), "Catégories"),
                }
                valider_config(nouveau)
            except ValueError as erreur:
                messagebox.showerror("Configuration invalide", str(erreur), parent=fenetre)
                return
            except SystemExit as erreur:  # valider_config signale ses erreurs ainsi
                messagebox.showerror("Configuration invalide", str(erreur.code), parent=fenetre)
                return
            try:
                fichier.write_text(json.dumps(nouveau, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except OSError as erreur:
                messagebox.showerror("Enregistrement impossible", str(erreur), parent=fenetre)
                return
            self.l_statut.config(text=f"Configuration enregistrée : {fichier.name}", fg=C["vert"])
            fenetre.destroy()

        BoutonNeon(pied, "RESTAURER L'EXEMPLE", lambda: remplir(modele), C["discret"], fond=C["fond"], police=self.f_gras).pack(side="left")
        BoutonNeon(pied, "ENREGISTRER", enregistrer, C["vert"], fond=C["fond"], police=self.f_gras).pack(side="right")
        BoutonNeon(pied, "ANNULER", fenetre.destroy, C["rose"], fond=C["fond"], police=self.f_gras).pack(side="right", padx=8)
        fenetre.grab_set()

    # -- Hallmark : petites séries
    def _maj_resume_series(self) -> None:
        n = len(self.series_programmation)
        self.l_series.config(
            text=f"{n} série(s) rangée(s) par seasonal programming" if n else "Toutes les séries vont dans Série/<nom>/",
            fg=C["vert"] if n else C["discret"],
        )

    def dialogue_series(self) -> None:
        hallmark = self.v_hallmark.get().strip()
        if not hallmark or not Path(hallmark).is_file():
            self.erreur("Indiquez d'abord le CSV Hallmark (champ du haut).")
            return
        csv = self._chemin_csv()
        if not csv:
            return
        try:
            from classer_hallmark import charger_hallmark, charger_series
            catalogue = charger_series(Path(hallmark))
            films_hallmark, _ = charger_hallmark(Path(hallmark))
            _, lignes = lire_csv(csv)
        except (Exception, SystemExit) as erreur:  # noqa: BLE001
            self.erreur(f"Impossible de lire le CSV Hallmark ou l'inventaire :\n{erreur}")
            return
        # Séries dont au moins un film est dans l'inventaire (film identifié de façon sûre).
        possedes: dict[str, set[str]] = {}
        for ligne in lignes:
            if ligne.get("type") != "fichier" or not est_video(Path(ligne.get("nom", ""))):
                continue
            if ligne.get("emplacement_origine") or not statut_utilisable(ligne.get("statut_imdb", "")):
                continue
            imdb_id = extraire_imdb_id(ligne.get("imdb_id", ""))
            infos = films_hallmark.get(imdb_id)
            if infos and infos["serie"]:
                possedes.setdefault(infos["serie"], set()).add(imdb_id)
        series = {
            nom: {"films": catalogue.get(nom, {}).get("films", len(ids)), "possedes": len(ids),
                  "programmations": catalogue.get(nom, {}).get("programmations", {})}
            for nom, ids in possedes.items()
        }
        if not series:
            self.erreur(
                "Aucun film de série Hallmark trouvé dans votre inventaire.\n\n"
                "Vérifiez que l'étape 2 (IMDb ID) est faite, que les films sont « automatique » ou « vérifié », "
                "et que le CSV Hallmark contient bien leurs imdb_id."
            )
            return

        fenetre = tk.Toplevel(self.racine)
        fenetre.title("Petites séries")
        fenetre.configure(bg=C["fond"])
        fenetre.geometry("760x640")
        fenetre.transient(self.racine)
        tk.Label(fenetre, text="Petites séries : Série/ ou seasonal programming ?", bg=C["fond"], fg=C["mauve"], font=self.f_titre).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(
            fenetre, bg=C["fond"], fg=C["discret"], font=self.f_ui, justify="left", anchor="w", wraplength=720,
            text="Séries présentes dans VOTRE inventaire. Cochez celles dont les films doivent être rangés dans le dossier de leur seasonal programming "
                 "(comme des films isolés). Les séries décochées restent dans Série/<nom de la série>/.",
        ).pack(anchor="w", padx=16)

        entete = tk.Frame(fenetre, bg=C["fond"])
        entete.pack(fill="x", padx=16, pady=10)
        tk.Label(entete, text="Séries de", bg=C["fond"], fg=C["texte"], font=self.f_ui).pack(side="left")
        v_taille = tk.StringVar(value=str(self.taille_petite_serie))
        champ = tk.Entry(entete, textvariable=v_taille, width=4, bg=C["panneau2"], fg=C["texte"], insertbackground=C["mauve"], relief="flat",
                         font=self.f_ui, justify="center", highlightthickness=1, highlightbackground=C["ligne"], highlightcolor=C["mauve"])
        champ.pack(side="left", padx=6, ipady=2)
        tk.Label(entete, text="films ou moins (au total)", bg=C["fond"], fg=C["texte"], font=self.f_ui).pack(side="left")
        l_compte = tk.Label(entete, text="", bg=C["fond"], fg=C["discret"], font=self.f_ui)
        l_compte.pack(side="right")

        zone = tk.Frame(fenetre, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
        zone.pack(fill="both", expand=True, padx=16)
        toile = tk.Canvas(zone, bg=C["panneau"], highlightthickness=0)
        defilement = self.ttk.Scrollbar(zone, orient="vertical", command=toile.yview)
        toile.configure(yscrollcommand=defilement.set)
        defilement.pack(side="right", fill="y")
        toile.pack(side="left", fill="both", expand=True)
        liste = tk.Frame(toile, bg=C["panneau"])
        fenetre_liste = toile.create_window((0, 0), window=liste, anchor="nw")
        liste.bind("<Configure>", lambda _e: toile.configure(scrollregion=toile.bbox("all")))
        toile.bind("<Configure>", lambda e: toile.itemconfigure(fenetre_liste, width=e.width))
        def molette(e):
            toile.yview_scroll(-1 if (e.num == 4 or e.delta > 0) else 1, "units")
        for evenement in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            fenetre.bind(evenement, molette)

        choix = {nom: tk.BooleanVar(value=nom in self.series_programmation) for nom in series}

        def remplir(*_):
            try:
                maximum = max(1, int(v_taille.get()))
            except ValueError:
                return
            for enfant in liste.winfo_children():
                enfant.destroy()
            petites = sorted((n for n, i in series.items() if i["films"] <= maximum), key=lambda n: (series[n]["films"], n.lower()))
            for nom in petites:
                infos = series[nom]
                programmation = max(infos["programmations"], key=infos["programmations"].get) if infos["programmations"] else "aucune programmation : resterait dans Série/"
                CaseNeon(liste, f"{nom}   ({infos['possedes']} chez vous · {infos['films']} au total)", choix[nom], self.f_ui,
                         f"→ {programmation}").pack(anchor="w", padx=12, pady=4)
            l_compte.config(text=f"{len(petites)} affichée(s) sur {len(series)} série(s) de votre inventaire")
            self.petites_affichees = petites
        v_taille.trace_add("write", remplir)
        self.petites_affichees: list[str] = []
        remplir()

        def tout(etat: bool):
            for nom in self.petites_affichees:
                choix[nom].set(etat)

        def enregistrer():
            try:
                self.taille_petite_serie = max(1, int(v_taille.get()))
            except ValueError:
                pass
            visibles = set(self.petites_affichees)
            self.series_programmation = sorted(n for n, v in choix.items() if v.get() and n in visibles)
            self._maj_resume_series()
            self._sauver_reglages()
            fenetre.destroy()

        pied = tk.Frame(fenetre, bg=C["fond"])
        pied.pack(fill="x", padx=16, pady=12)
        BoutonNeon(pied, "TOUT COCHER", lambda: tout(True), C["mauve"], fond=C["fond"], police=self.f_gras).pack(side="left")
        BoutonNeon(pied, "TOUT DÉCOCHER", lambda: tout(False), C["discret"], fond=C["fond"], police=self.f_gras).pack(side="left", padx=8)
        BoutonNeon(pied, "ENREGISTRER", enregistrer, C["vert"], fond=C["fond"], police=self.f_gras).pack(side="right")
        BoutonNeon(pied, "ANNULER", fenetre.destroy, C["rose"], fond=C["fond"], police=self.f_gras).pack(side="right", padx=8)
        fenetre.grab_set()

    # -- Hallmark : préparation
    def _chemins_hallmark(self) -> tuple[Path, Path, Path, Path] | None:
        brut = self.v_hallmark_brut.get().strip()
        if not brut or not Path(brut).is_file():
            self.erreur("Indiquez le CSV Hallmark d'origine (champ de l'étape 5a).")
            return None
        brut = Path(brut)
        enrichi = brut.with_name(brut.stem + "_enrichi.csv")
        a_corriger = brut.with_name(brut.stem + "_a_corriger.csv")
        base = enrichi.stem[: -len("_enrichi")] if enrichi.stem.endswith("_enrichi") else enrichi.stem
        return brut, enrichi, a_corriger, enrichi.with_name(base + "_final.csv")

    def _fichiers_imdb_prepa(self) -> tuple[Path, Path] | None:
        dossier = Path(self.v_imdb.get().strip() or ".")
        akas, basics = dossier / "title.akas.tsv.gz", dossier / "title.basics.tsv.gz"
        if not akas.is_file() or not basics.is_file():
            self.erreur(f"title.akas.tsv.gz et title.basics.tsv.gz doivent se trouver dans :\n{dossier}")
            return None
        return akas, basics

    def act_enrichir(self) -> None:
        chemins, imdb = self._chemins_hallmark(), self._fichiers_imdb_prepa()
        if not chemins or not imdb:
            return
        brut, enrichi, a_corriger, _ = chemins

        def apres() -> None:
            if a_corriger.exists():
                self._ecrire("Des cas ambigus sont à relire : corrigez la colonne imdb_id du fichier « _a_corriger », puis cliquez sur FUSIONNER.\n", "warn")
            else:
                self.v_hallmark.set(str(enrichi))
                self._ecrire("Aucun cas à corriger : le CSV enrichi est prêt et a été sélectionné pour l'étape 5b.\n", "ok")

        if a_corriger.exists():
            a_corriger.unlink(missing_ok=True)  # évite de confondre avec un ancien fichier
        self.lancer("prepa", "enrichir_hallmark_v3.py", [brut, imdb[0], "--basics", imdb[1]], suivi=self.suivi_generique, apres_succes=apres)

    def act_ouvrir_a_corriger(self) -> None:
        chemins = self._chemins_hallmark()
        if chemins:
            if chemins[2].is_file():
                ouvrir_dans_systeme(chemins[2])
            else:
                self.erreur(f"Le fichier à corriger n'existe pas :\n{chemins[2]}\n\nLancez d'abord « Enrichir » (il n'est créé que s'il reste des cas ambigus).")

    def act_fusionner(self) -> None:
        chemins, imdb = self._chemins_hallmark(), self._fichiers_imdb_prepa()
        if not chemins or not imdb:
            return
        _, enrichi, a_corriger, final = chemins
        if not enrichi.is_file() or not a_corriger.is_file():
            self.erreur("Il faut les deux fichiers « _enrichi » et « _a_corriger » : lancez d'abord « Enrichir ».")
            return

        def apres() -> None:
            self.v_hallmark.set(str(final))
            self._ecrire(f"CSV final sélectionné pour l'étape 5b : {final.name}\n", "ok")

        self.lancer("prepa", "enrichir_hallmark_v3.py", ["fusionner", enrichi, a_corriger, "--akas", imdb[0]], suivi=self.suivi_generique, apres_succes=apres)

    # ---------------------------------------------------------------- tableau de bord
    def rafraichir_stats(self) -> None:
        chemin = Path(self.v_csv.get().strip()) if self.v_csv.get().strip() else None
        if not chemin or not chemin.is_file():
            for tuile in self.tuiles.values():
                tuile.config(text="-")
            self.legendes["sures"].config(text="IDs sûrs")
            return
        try:
            colonnes, lignes = lire_csv(chemin)
            videos = [
                l for l in lignes
                if l.get("type") == "fichier" and est_video(Path(l.get("nom", ""))) and not dans_corbeille(l.get("chemin_complet", ""))
            ]
            sures = sum(1 for l in videos if statut_utilisable(l.get("statut_imdb", "")))
            averifier = sum(1 for l in videos if normaliser(l.get("statut_imdb", "")) == "a verifier")
            nontraites = sum(1 for l in videos if not l.get("statut_imdb", "").strip() and not l.get("imdb_id", "").strip())
            ranges = sum(1 for l in videos if l.get("dossier_cible", "").strip() or l.get("dossier_studio", "").strip())
            try:
                doublons = len(trouver_doublons(lignes))
            except KeyError:
                doublons = 0
        except Exception:  # noqa: BLE001  (CSV ouvert ailleurs, mal formé...)
            return
        pourcentage = f" {sures / len(videos):.0%}" if videos and "statut_imdb" in colonnes else ""
        valeurs = {
            "videos": str(len(videos)), "sures": str(sures),
            "averifier": str(averifier), "nontraites": str(nontraites) if "statut_imdb" in colonnes else "-",
            "doublons": str(doublons) if "statut_imdb" in colonnes else "-", "ranges": str(ranges),
        }
        for cle, texte in valeurs.items():
            self.tuiles[cle].config(text=texte)
        self.legendes["sures"].config(text=f"IDs sûrs{' · ' + pourcentage.strip() if pourcentage else ''}")


def main() -> None:
    racine = tk.Tk()
    Application(racine)
    racine.mainloop()


if __name__ == "__main__":
    main()
