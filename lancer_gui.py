#!/usr/bin/env python3
"""Interface graphique (thème pastel sombre) pour la chaîne de scripts de gestion de films.

Lancement :
    python lancer_gui.py          (Windows : double-clic sur Lancer_GUI.bat)

Ce fichier doit rester dans le même dossier que les autres scripts. Rien à installer : tkinter est fourni
avec Python. Chaque étape lance le script correspondant en tâche de fond ; la sortie s'affiche dans la
console de la fenêtre, avec une barre de progression. Les fenêtres de choix (studios, catégories, films
ambigus...) sont dans gui_dialogues.py, les widgets dans gui_widgets.py.

Les réglages de l'interface sont mémorisés dans gui_reglages.json ; ceux du classement (studios, catégories...)
dans classement.json, à côté du CSV d'inventaire (modifiable à la main, voir classement.py).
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
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import font as tkfont

DOSSIER_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(DOSSIER_SCRIPTS))
try:
    from classement import (
        NOM_CHOIX, NOM_CONFIG, ConfigInvalide, Regles, charger_choix, charger_config, charger_hallmark, planifier,
        sauver_choix, sauver_config, statistiques,
    )
    from commun import est_film_a_traiter, extraire_imdb_id, lire_csv, normaliser, statut_utilisable, trouver_doublons
    from gui_dialogues import DialogueAmbigus, DialogueCategories, DialogueSeries, DialogueStudios
    from gui_widgets import (
        BarreProgression, BoutonNeon, C, CaseNeon, ChampChemin, ChampSaisie, ChoixNeon, melange, ouvrir_dans_systeme, python_exe,
    )
    from imdb_donnees import FICHIERS as DATASETS_IMDB
    from imdb_donnees import etat_fichiers
except ImportError as erreur:
    print(f"Erreur : fichier du programme introuvable ({erreur}). Gardez tous les scripts dans le même dossier.")
    raise SystemExit(1)

FICHIER_REGLAGES = DOSSIER_SCRIPTS / "gui_reglages.json"
DOSSIER_DOUBLONS = "_Doublons"
AGE_MAX_DATASETS = 30  # jours : au-delà, le bouton « Télécharger » remet les datasets IMDb à jour

ETAPES = [
    ("inventaire", "1", "Inventaire", "Lister ou mettre à jour les fichiers"),
    ("imdb", "2", "IMDb ID", "Identifier chaque film"),
    ("renommer", "3", "Renommer", "Appliquer le nom standard"),
    ("doublons", "4", "Doublons", "Trier les copies en trop"),
    ("classer", "5", "Classer", "Par studio, par genre ou Hallmark"),
    ("annuler", "↩", "Revenir en arrière", "Annuler une opération"),
]
MOTIFS_HISTORIQUE = [  # le premier motif qui reconnaît un fichier l'emporte
    ("historique_renommage_*.csv", "Renommage"), ("historique_classement_*.csv", "Classement"),
    ("historique_doublons_*.csv", "Remise des doublons"), ("historique_annulation_*.csv", "Annulation"),
    ("doublons_a_trier.csv", "Rassemblement doublons"),
]
COULEUR_STATUT = {"idle": "discret", "encours": "mauve", "ok": "vert", "apercu": "ambre", "erreur": "rouge"}


class Application:
    def __init__(self, racine: tk.Tk) -> None:
        self.racine = racine
        racine.title("Ciné-Console : bibliothèque de films")
        racine.configure(bg=C["fond"])
        racine.geometry("1240x940")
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

        # Réglages de l'interface (dossiers, options).
        reglages = self._charger_reglages()
        self.v_biblio = tk.StringVar(value=reglages.get("biblio", ""))
        self.v_csv = tk.StringVar(value=reglages.get("csv", str(DOSSIER_SCRIPTS / "films.csv")))
        self.v_imdb = tk.StringVar(value=reglages.get("imdb", str(DOSSIER_SCRIPTS / "imdb")))
        self.v_hallmark = tk.StringVar(value=reglages.get("hallmark", ""))
        self.v_destination = tk.StringVar(value=reglages.get("destination", ""))
        self.v_secours = tk.BooleanVar(value=reglages.get("secours", False))
        self.v_reessayer = tk.BooleanVar(value=reglages.get("reessayer", False))
        self.v_studio = tk.BooleanVar(value=reglages.get("studio", True))
        self.v_sans_renommage = tk.BooleanVar(value=reglages.get("sans_renommage", False))
        self.v_dossiers_vides = tk.BooleanVar(value=reglages.get("dossiers_vides", False))
        self.taille_petite_serie = int(reglages.get("taille_petite_serie", 5))
        self.statuts = {cle: reglages.get("statuts", {}).get(cle, "idle") for cle, *_ in ETAPES}
        self.historiques: list[Path] = []

        # Réglages du classement : le dictionnaire `classement` est le contenu de classement.json.
        self.classement: dict = {}
        self.classement_modifiable = True   # False si classement.json est illisible : on ne l'écrase pas
        self.liaisons: list[tuple[tk.Variable, tuple]] = []
        self.v_mode = tk.StringVar()
        self.v_par_studio, self.v_par_genre, self.v_hm_a_part = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self.v_hm_dossier, self.v_non_hallmark = tk.StringVar(), tk.StringVar()
        self._chargement = False

        # Exécution d'un script en arrière-plan.
        self.file: queue.Queue = queue.Queue()
        self.processus: subprocess.Popen | None = None
        self.interrompu = False
        self.etape_en_cours = ""
        self.rail_en_cours = True
        self.est_apercu = False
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
        self.charger_classement()
        self.v_csv.trace_add("write", lambda *_: self.racine.after(400, self._csv_modifie))
        self.choisir_etape("inventaire")
        self.rafraichir_stats()
        self.rafraichir_etat_imdb()
        self._pomper()
        self._pulser(True)
        racine.protocol("WM_DELETE_WINDOW", self._quitter)

    # ---------------------------------------------------------------- réglages de l'interface
    def _charger_reglages(self) -> dict:
        try:
            return json.loads(FICHIER_REGLAGES.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _sauver_reglages(self) -> None:
        donnees = {
            "biblio": self.v_biblio.get(), "csv": self.v_csv.get(), "imdb": self.v_imdb.get(), "hallmark": self.v_hallmark.get(),
            "destination": self.v_destination.get(), "secours": self.v_secours.get(), "reessayer": self.v_reessayer.get(),
            "studio": self.v_studio.get(), "sans_renommage": self.v_sans_renommage.get(), "dossiers_vides": self.v_dossiers_vides.get(),
            "taille_petite_serie": self.taille_petite_serie,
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
            text="inventaire  >  IMDb  >  renommage  >  doublons  >  classement",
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
        ]
        for i, (libelle, variable, mode) in enumerate(champs):
            champ = ChampChemin(interieur, libelle, variable, mode, self.f_ui)
            champ.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 14) if i % 2 == 0 else 0, pady=3)
            if variable is self.v_imdb:
                variable.trace_add("write", lambda *_: self.racine.after(400, self.rafraichir_etat_imdb))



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

        # Colonne de droite : tuiles, panneau de l'étape, progression, console.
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
            "doublons": self._panneau_doublons, "classer": self._panneau_classer, "annuler": self._panneau_annuler,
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

    def _rangee_boutons(self, cadre, boutons, titre="", verrouillables=True) -> tk.Frame:
        """Une rangée de boutons (texte, couleur, commande). Ceux des actions sont grisés pendant qu'un script tourne."""
        if titre:
            tk.Label(cadre, text=titre, bg=C["panneau"], fg=C["texte"], font=self.f_gras).pack(anchor="w", pady=(8, 3))
        rangee = tk.Frame(cadre, bg=C["panneau"])
        rangee.pack(anchor="w", pady=(4, 0))
        for texte, couleur, commande in boutons:
            bouton = BoutonNeon(rangee, texte, commande, couleur, police=self.f_gras)
            bouton.pack(side="left", padx=(0, 10))
            if verrouillables:
                self.boutons_actions.append(bouton)
        return rangee

    def _case(self, cadre, texte, variable, aide="") -> CaseNeon:
        case = CaseNeon(cadre, texte, variable, self.f_ui, aide)
        case.pack(anchor="w", pady=(0, 4))
        return case

    def _panneau_inventaire(self, cadre) -> None:
        self._entete_panneau(
            cadre, "1 · Inventaire",
            "Parcourt le dossier des films (sous-dossiers compris) et note, pour chaque vidéo, les langues audio et les sous-titres "
            "intégrés (via ffprobe). Si le CSV existe déjà, il est MIS À JOUR sans rien perdre de votre travail : les films que vous avez "
            "supprimés sont retirés, les nouveaux sont ajoutés (seuls eux sont analysés), un film déplacé à la main garde son IMDb ID.",
        )
        self._rangee_boutons(cadre, [
            ("LANCER / METTRE À JOUR L'INVENTAIRE", C["mauve"], self.act_inventaire),
            ("TOUT RECRÉER DE ZÉRO…", C["discret"], lambda: self.act_inventaire(recreer=True)),
        ])

    def _panneau_imdb(self, cadre) -> None:
        self._entete_panneau(
            cadre, "2 · Trouver les IMDb ID",
            "Associe chaque film à son IMDb ID, ses titres français et anglais, son année, ses genres, sa note et son studio. Les cas "
            "douteux sont marqués « à vérifier » : ouvrez le CSV, corrigez imdb_id (ou écrivez « ok » dans statut_imdb), enregistrez, fermez "
            "Excel puis relancez cette étape. La lecture de title.akas prend plusieurs minutes : c'est normal.",
        )
        ligne = tk.Frame(cadre, bg=C["panneau"])
        ligne.pack(anchor="w", pady=(0, 8))
        tk.Label(ligne, text="Datasets IMDb :", bg=C["panneau"], fg=C["texte"], font=self.f_gras).pack(side="left")
        self.l_datasets = tk.Label(ligne, text="", bg=C["panneau"], fg=C["discret"], font=self.f_ui)
        self.l_datasets.pack(side="left", padx=10)
        bouton = BoutonNeon(ligne, "TÉLÉCHARGER / METTRE À JOUR", self.act_telecharger, C["vert"], police=self.f_gras)
        bouton.pack(side="left")
        self.boutons_actions.append(bouton)
        self._case(
            cadre, "Recherche de secours : chercher le titre à l'intérieur du nom de fichier", self.v_secours,
            "Décochée = plus rapide. Cochée, les films introuvables en recherche stricte sont testés avec toutes les suites de mots de leur nom. "
            "Les propositions restent toujours « à vérifier ».",
        )
        self._case(cadre, "Retenter les films « à vérifier » que je n'ai pas touchés", self.v_reessayer,
                   "À utiliser après avoir corrigé un nom de fichier ou changé la recherche de secours.")
        self._case(
            cadre, "Chercher le studio de production (Wikidata, nécessite Internet)", self.v_studio,
            "Demandé une seule fois par film puis gardé dans cache_studios.json. Pour en saisir un à la main : studios_locaux.csv (imdb_id;studio).",
        )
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
            ("APERÇU", C["mauve"], lambda: self.act_renommer(False)),
            ("APPLIQUER", C["rose"], lambda: self.act_renommer(True)),
        ])

    def _panneau_doublons(self, cadre) -> None:
        self._entete_panneau(
            cadre, "4 · Trier les doublons",
            "Deux fichiers sont des doublons s'ils ont le même IMDb ID (langues et sous-titres ne comptent pas). Trois temps : rassembler les "
            "copies dans _Doublons, supprimer à la main celles dont vous ne voulez plus, puis remettre les versions gardées à leur place.",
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
        tk.Frame(cadre, bg=C["panneau"], height=6).pack()
        self._case(cadre, "Remettre sous le nom d'origine (sans renommer au format standard)", self.v_sans_renommage)
        self._case(cadre, "Au rassemblement : supprimer les dossiers d'origine devenus vides", self.v_dossiers_vides)

    def _panneau_classer(self, cadre) -> None:
        self._entete_panneau(
            cadre, "5 · Classer les films",
            "Range vos films dans des dossiers. Choisissez un mode, puis faites un APERÇU (rien n'est déplacé) avant d'APPLIQUER. "
            "Vos choix sont enregistrés dans classement.json, à côté du CSV d'inventaire.",
        )
        ChoixNeon(
            cadre, [("normal", "Normal : par studio et/ou par genre"), ("hallmark", "Hallmark : par programmation saisonnière / série")],
            self.v_mode, self.f_ui,
        ).pack(anchor="w", pady=(0, 8))
        self._lier(self.v_mode, "mode")

        modes = tk.Frame(cadre, bg=C["panneau"])
        modes.pack(anchor="w", fill="x")
        modes.columnconfigure(0, weight=1)
        self.bloc_normal, self.bloc_hallmark, self.bloc_csv_hallmark = (tk.Frame(modes, bg=C["panneau"]) for _ in range(3))
        for ligne_grille, bloc in enumerate((self.bloc_normal, self.bloc_hallmark, self.bloc_csv_hallmark)):
            bloc.grid(row=ligne_grille, column=0, sticky="ew", pady=(6, 0) if bloc is self.bloc_csv_hallmark else 0)

        # Mode normal.
        self.l_resume_studios = self._ligne_option(
            self.bloc_normal, "Ranger par studio", self.v_par_studio, "par_studio", "CHOISIR LES STUDIOS…", self.dialogue_studios)
        self.l_resume_genres = self._ligne_option(
            self.bloc_normal, "Ranger par genre", self.v_par_genre, "par_genre", "CHOISIR LES CATÉGORIES…", self.dialogue_categories,
            ("FILMS AMBIGUS…", self.act_trancher))
        ligne = tk.Frame(self.bloc_normal, bg=C["panneau"])
        ligne.pack(anchor="w", pady=(0, 4))
        case = CaseNeon(ligne, "Ranger les films Hallmark à part, dans le dossier", self.v_hm_a_part, self.f_ui)
        case.pack(side="left")
        ChampSaisie(ligne, "", self.v_hm_dossier, self.f_ui, largeur=16).pack(side="left", padx=(6, 0))
        self._lier(self.v_hm_a_part, "hallmark", "a_part")

        # Mode Hallmark.
        ChampSaisie(self.bloc_hallmark, "Dossier des films Hallmark", self.v_hm_dossier, self.f_ui, largeur=18, largeur_libelle=30).pack(anchor="w", pady=2)
        ChampSaisie(self.bloc_hallmark, "Les autres films vont dans le dossier", self.v_non_hallmark, self.f_ui, largeur=18,
                    aide="(vide = ils restent où ils sont)", largeur_libelle=30).pack(anchor="w", pady=2)
        self._lier(self.v_hm_dossier, "hallmark", "dossier")
        self._lier(self.v_non_hallmark, "hallmark", "non_hallmark")

        # CSV Hallmark (mode Hallmark, ou films Hallmark à part).
        ChampChemin(self.bloc_csv_hallmark, "CSV Hallmark", self.v_hallmark, "fichier", self.f_ui,
                    aide="Colonne « title » obligatoire ; year, series, seasonal_programming...").pack(fill="x")
        rangee = self._rangee_boutons(self.bloc_csv_hallmark, [
            ("PRÉPARER LE CSV (IMDb ID)", C["mauve"], self.act_preparer_hallmark),
            ("OUVRIR LE CSV", C["rose"], self.act_ouvrir_hallmark),
        ])
        BoutonNeon(rangee, "PETITES SÉRIES…", self.dialogue_series, C["vert"], police=self.f_gras).pack(side="left")
        self.l_series = tk.Label(rangee, text="", bg=C["panneau"], fg=C["discret"], font=self.f_ui)
        self.l_series.pack(side="left", padx=12)

        # Commun aux deux modes.
        tk.Frame(cadre, bg=C["ligne"], height=1).pack(fill="x", pady=10)
        ChampChemin(cadre, "Dossier de destination", self.v_destination, "dossier", self.f_ui,
                    aide="Vide = le dossier des films.").pack(fill="x", pady=(0, 4))
        self._case(cadre, "Supprimer les dossiers devenus vides après le déplacement", self.v_dossiers_vides)
        self._rangee_boutons(cadre, [
            ("APERÇU", C["mauve"], lambda: self.act_classer(False)),
            ("APPLIQUER", C["rose"], lambda: self.act_classer(True)),
        ])

    def _ligne_option(self, parent, texte, variable, cle, texte_bouton, commande, bouton2=None) -> tk.Label:
        """Une case à cocher, son bouton « choisir… », éventuellement un 2e bouton, et un résumé. Retourne le résumé."""
        ligne = tk.Frame(parent, bg=C["panneau"])
        ligne.pack(anchor="w", pady=(0, 4), fill="x")
        CaseNeon(ligne, texte, variable, self.f_ui).pack(side="left")
        BoutonNeon(ligne, texte_bouton, commande, C["vert"], police=self.f_gras).pack(side="left", padx=10)
        if bouton2:
            BoutonNeon(ligne, bouton2[0], bouton2[1], C["ambre"], police=self.f_gras).pack(side="left")
        resume = tk.Label(ligne, text="", bg=C["panneau"], fg=C["discret"], font=self.f_ui)
        resume.pack(side="left", padx=10)
        self._lier(variable, cle)
        return resume

    def _panneau_annuler(self, cadre) -> None:
        self._entete_panneau(
            cadre, "↩ Revenir en arrière",
            "Annule un renommage, un classement ou un tri de doublons à partir de son CSV d'historique : chaque fichier retourne à son ancien "
            "emplacement et l'inventaire est mis à jour. Les historiques sont ceux du dossier du CSV d'inventaire. Une annulation écrit "
            "elle-même un historique : on peut donc aussi l'annuler.",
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
        tk.Frame(cadre, bg=C["panneau"], height=6).pack()
        self._case(cadre, "Supprimer les dossiers devenus vides après l'annulation", self.v_dossiers_vides)
        self._rangee_boutons(cadre, [
            ("APERÇU DE L'ANNULATION", C["mauve"], lambda: self.act_annuler(False)),
            ("ANNULER CETTE OPÉRATION", C["rose"], lambda: self.act_annuler(True)),
            ("ACTUALISER", C["vert"], self.rafraichir_historiques),
            ("AUTRE FICHIER…", C["discret"], self.choisir_historique),
        ])

    # ---------------------------------------------------------------- navigation / états
    def choisir_etape(self, cle: str) -> None:
        self.etape_choisie = cle
        for autre, panneau in self.panneaux.items():  # seul le panneau choisi occupe de la place
            panneau.grid() if autre == cle else panneau.grid_remove()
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
        if not self.rail_en_cours:  # script annexe (téléchargement, préparation Hallmark) : pas d'étape à colorer
            return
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

    def lancer(self, cle: str, script: str, arguments: list, suivi=None, apercu=False, apres_succes=None, cwd=None, rail: bool = True) -> None:
        """Lance un script en arrière-plan. rail=False : l'avancement n'est pas reporté sur l'étape de la colonne de gauche."""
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
        self.interrompu, self.etape_en_cours, self.debut, self.rail_en_cours = False, cle, time.time(), rail
        self.apres_succes, self.est_apercu = apres_succes, apercu
        self.suivi, self.suivi_etat = suivi, {"phase": 0, "total": 6}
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


    # ---------------------------------------------------------------- réglages du classement (classement.json)
    def _fichier_classement(self) -> Path | None:
        texte = self.v_csv.get().strip()
        return Path(texte).with_name(NOM_CONFIG) if texte else None

    def _lier(self, variable: tk.Variable, *chemin: str) -> None:
        """Relie un widget à une clé de la configuration : chaque modification y est écrite puis enregistrée."""
        def mettre_a_jour(*_):
            if self._chargement:
                return
            cible = self.classement
            for cle in chemin[:-1]:
                cible = cible[cle]
            valeur = variable.get()
            cible[chemin[-1]] = valeur.strip() if isinstance(valeur, str) else valeur
            self._sauver_classement()
            self._maj_visibilite()
        variable.trace_add("write", mettre_a_jour)
        self.liaisons.append((variable, chemin))

    def charger_classement(self) -> None:
        """Lit classement.json (valeurs par défaut s'il n'existe pas) et met à jour tous les widgets liés."""
        fichier = self._fichier_classement()
        self.classement_modifiable = True
        try:
            self.classement = charger_config(fichier or Path("."))
        except ConfigInvalide as erreur:
            self.classement = charger_config(Path("."))
            self.classement_modifiable = False  # on n'écrase pas un fichier que l'utilisateur doit corriger
            messagebox.showwarning(
                "classement.json à corriger",
                f"{erreur}\n\nCorrigez le fichier (ou supprimez-le pour repartir de zéro). En attendant, les réglages du classement "
                "ne seront pas enregistrés.",
            )
        self._chargement = True
        for variable, chemin in self.liaisons:
            valeur = self.classement
            for cle in chemin:
                valeur = valeur[cle]
            variable.set(valeur if valeur is not None else "")
        self._chargement = False
        self._maj_visibilite()
        self._maj_resumes()

    def _sauver_classement(self) -> None:
        fichier = self._fichier_classement()
        if not fichier or not fichier.parent.is_dir() or not self.classement_modifiable:
            return
        try:
            sauver_config(fichier, self.classement)
        except (ConfigInvalide, OSError) as erreur:
            self._ecrire(f"Avertissement : réglages du classement non enregistrés ({erreur})\n", "warn")

    def _modifier_classement(self, modifs: dict) -> None:
        """Appelé par les fenêtres de choix une fois validées."""
        self.classement.update(modifs)
        self._sauver_classement()
        self._maj_resumes()

    def _maj_visibilite(self) -> None:
        """N'affiche que les réglages utiles au mode choisi."""
        mode_hallmark = self.v_mode.get() == "hallmark"
        hallmark_utile = mode_hallmark or self.v_hm_a_part.get()
        for bloc, visible in ((self.bloc_normal, not mode_hallmark), (self.bloc_hallmark, mode_hallmark), (self.bloc_csv_hallmark, hallmark_utile)):
            bloc.grid() if visible else bloc.grid_remove()

    def _maj_resumes(self) -> None:
        c = self.classement
        studios = list(c["studios"])
        self.l_resume_studios.config(text=f"{len(studios)} groupe(s)" if studios else "aucun groupe")
        self.l_resume_genres.config(text=f"{len(c['categories'])} catégorie(s)")
        n = len(c["hallmark"]["series_par_programmation"])
        self.l_series.config(text=f"{n} exception(s)" if n else "aucune exception", fg=C["vert"] if n else C["discret"])

    def _csv_modifie(self) -> None:
        self.charger_classement()
        self.rafraichir_stats()

    # ---------------------------------------------------------------- fenêtres de choix
    def _lignes_inventaire(self, colonnes_requises=("genres", "studio")) -> list[dict] | None:
        csv = self._chemin_csv()
        if not csv:
            return None
        try:
            colonnes, lignes = lire_csv(csv)
        except Exception as erreur:  # noqa: BLE001
            self.erreur(f"Impossible de lire l'inventaire :\n{erreur}")
            return None
        if any(c not in colonnes for c in colonnes_requises):
            self.erreur("L'inventaire n'a pas encore les colonnes genres et studio : lancez d'abord l'étape 2 (IMDb ID).")
            return None
        return lignes

    def _regles(self) -> Regles | None:
        try:
            return Regles(self.classement)
        except ConfigInvalide:
            return None

    def dialogue_studios(self) -> None:
        if (lignes := self._lignes_inventaire()) is not None:
            DialogueStudios(self, self.classement, statistiques(lignes, self._regles()), self._modifier_classement)

    def dialogue_categories(self) -> None:
        if (lignes := self._lignes_inventaire()) is not None:
            DialogueCategories(self, self.classement, statistiques(lignes, self._regles()), lignes, self._modifier_classement)

    def dialogue_series(self) -> None:
        hallmark = self._csv_hallmark_pret()
        if not hallmark or (lignes := self._lignes_inventaire(("imdb_id",))) is None:
            return
        try:
            from classement import charger_series
            catalogue, (films_hallmark, _) = charger_series(hallmark), charger_hallmark(hallmark)
        except (ConfigInvalide, OSError) as erreur:
            self.erreur(f"Impossible de lire le CSV Hallmark :\n{erreur}")
            return
        possedes: dict[str, set[str]] = {}  # séries dont au moins un film est dans l'inventaire (identifié de façon sûre)
        for ligne in filter(est_film_a_traiter, lignes):
            infos = films_hallmark.get(extraire_imdb_id(ligne["imdb_id"]))
            if infos and infos["serie"] and not ligne.get("emplacement_origine") and statut_utilisable(ligne["statut_imdb"]):
                possedes.setdefault(infos["serie"], set()).add(extraire_imdb_id(ligne["imdb_id"]))
        series = {
            nom: {"films": catalogue.get(nom, {}).get("films", len(ids)), "possedes": len(ids),
                  "programmations": catalogue.get(nom, {}).get("programmations", {})}
            for nom, ids in possedes.items()
        }
        if not series:
            self.erreur("Aucun film de série Hallmark trouvé dans votre inventaire.\n\nVérifiez que l'étape 2 est faite, que les films sont "
                        "« automatique » ou « vérifié », et que le CSV Hallmark contient leurs imdb_id (bouton « Préparer le CSV »).")
            return

        def fini(choisies: list[str], taille: int) -> None:
            self.taille_petite_serie = taille
            self._modifier_classement({"hallmark": {**self.classement["hallmark"], "series_par_programmation": choisies}})
            self._sauver_reglages()
        DialogueSeries(self, series, self.classement["hallmark"]["series_par_programmation"], self.taille_petite_serie, fini)

    # ---------------------------------------------------------------- actions : étapes 1 à 4
    def _confirmer_application(self, cle: str, verbe: str) -> bool:
        if cle not in self.apercus and not messagebox.askyesno(
            "Pas d'aperçu", "Vous n'avez pas encore fait d'aperçu pour cette étape.\nÀ votre place, je commencerais par là. Appliquer quand même ?"
        ):
            return False
        return messagebox.askyesno("Confirmer", f"Cette opération va {verbe} des fichiers sur le disque (un historique permet de revenir en arrière).\n\nContinuer ?")

    def act_inventaire(self, recreer: bool = False) -> None:
        biblio, csv = self._dossier_biblio(), self._chemin_csv()
        if not biblio or not csv:
            return
        arguments: list = [biblio, "-o", csv]
        if csv.exists():
            if recreer:
                if not messagebox.askyesno("Tout recréer ?", "Le CSV existant sera remplacé : les IMDb ID, corrections et studios déjà trouvés seront PERDUS.\n\nPour garder votre travail, utilisez plutôt « Lancer / mettre à jour ».\n\nTout recréer quand même ?"):
                    return
                arguments.append("--ecraser")
            else:
                arguments.append("--mettre-a-jour")
        if (recreer or not csv.exists()) and shutil.which("ffprobe") is None:
            self.erreur("ffprobe est introuvable. Installez FFmpeg (voir le README) puis relancez.")
            return
        self.lancer("inventaire", "inventaire_films.py", arguments, suivi=self.suivi_inventaire, apres_succes=self.rafraichir_stats)

    def _datasets_prets(self) -> Path | None:
        dossier = Path(self.v_imdb.get().strip() or ".")
        if any(etat is None for etat in etat_fichiers(dossier).values()):
            if messagebox.askyesno("Datasets IMDb manquants", f"Les fichiers IMDb ne sont pas (tous) dans :\n{dossier}\n\nLes télécharger maintenant (environ 1 Go) ?"):
                self.act_telecharger()
            return None
        return dossier

    def act_telecharger(self) -> None:
        texte = self.v_imdb.get().strip()
        if not texte:
            self.erreur("Indiquez le dossier où enregistrer les datasets IMDb (champ « Dossier des datasets IMDb »).")
            return
        if not messagebox.askyesno("Télécharger les datasets IMDb", f"Les fichiers manquants, ou vieux de plus de {AGE_MAX_DATASETS} jours, seront téléchargés "
                                   f"depuis datasets.imdbws.com (jusqu'à environ 1 Go) dans :\n{texte}\n\nContinuer ?"):
            return
        self.lancer("imdb", "telecharger_imdb.py", [texte, "--age-max", AGE_MAX_DATASETS], suivi=self.suivi_telechargement,
                    apres_succes=self.rafraichir_etat_imdb, rail=False)

    def rafraichir_etat_imdb(self) -> None:
        etat = etat_fichiers(Path(self.v_imdb.get().strip() or "."))
        manquants = [nom.removeprefix("title.") for nom, infos in etat.items() if infos is None]
        if manquants:
            self.l_datasets.config(text=f"manquant : {', '.join(manquants)}", fg=C["ambre"])
        else:
            age = max(infos[0] for infos in etat.values())
            self.l_datasets.config(text=f"{len(etat)} fichiers présents (le plus ancien : {age:.0f} jour(s))", fg=C["vert"])

    def act_imdb(self) -> None:
        csv = self._chemin_csv()
        dossier = self._datasets_prets() if csv else None
        if not csv or not dossier:
            return
        arguments: list = [csv, "--imdb-dir", dossier]
        if self.v_reessayer.get():
            arguments.append("--reessayer")
        if not self.v_secours.get():
            arguments.append("--sans-recherche-dans-nom")
        if not self.v_studio.get():
            arguments.append("--sans-studio")
        self.lancer("imdb", "trouver_imdb_id.py", arguments, suivi=self.suivi_imdb, apres_succes=self.rafraichir_stats)

    def act_ouvrir_csv(self) -> None:
        csv = self._chemin_csv()
        if csv:
            ouvrir_dans_systeme(csv)

    def act_renommer(self, appliquer: bool) -> None:
        csv = self._chemin_csv()
        if not csv:
            return
        arguments: list = [csv]
        if appliquer:
            if not self._confirmer_application("renommer", "renommer"):
                return
            arguments.append("--appliquer")
        self.lancer("renommer", "renommer_films.py", arguments, suivi=self.suivi_generique, apercu=not appliquer)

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

    def act_ouvrir_doublons(self) -> None:
        biblio = self._dossier_biblio()
        if not biblio:
            return
        dossier = biblio / DOSSIER_DOUBLONS
        if dossier.is_dir():
            ouvrir_dans_systeme(dossier)
        else:
            self.erreur(f"Le dossier {dossier} n'existe pas encore.\nLancez d'abord « Rassembler » (avec appliquer).")

    # ---------------------------------------------------------------- actions : classement
    def _csv_hallmark_pret(self) -> Path | None:
        texte = self.v_hallmark.get().strip()
        if not texte or not Path(texte).is_file():
            self.erreur("Indiquez le CSV Hallmark (champ « CSV Hallmark » du panneau Classer).")
            return None
        return Path(texte)

    def act_preparer_hallmark(self) -> None:
        hallmark = self._csv_hallmark_pret()
        dossier = self._datasets_prets() if hallmark else None
        if hallmark and dossier:
            self.lancer("classer", "trouver_imdb_id.py", [hallmark, "--imdb-dir", dossier], suivi=self.suivi_imdb, rail=False)

    def act_ouvrir_hallmark(self) -> None:
        if hallmark := self._csv_hallmark_pret():
            ouvrir_dans_systeme(hallmark)

    def _plan(self):
        """Calcule le plan de classement dans l'application (sans rien déplacer). Retourne le Plan, ou None après avoir expliqué."""
        csv, biblio = self._chemin_csv(), self._dossier_biblio()
        if not csv or not biblio:
            return None
        try:
            regles = Regles(self.classement)
            hallmark = None
            if regles.hallmark_actif:
                if not (fichier := self._csv_hallmark_pret()):
                    return None
                hallmark, _ = charger_hallmark(fichier)
            lignes = self._lignes_inventaire()
            if lignes is None:
                return None
            return planifier(lignes, regles, Path(self.v_destination.get().strip() or biblio), hallmark, charger_choix(csv.with_name(NOM_CHOIX)))
        except ConfigInvalide as erreur:
            self.erreur(str(erreur))
            return None

    def act_classer(self, appliquer: bool) -> None:
        csv, biblio = self._chemin_csv(), self._dossier_biblio()
        if not csv or not biblio:
            return
        if not self.classement_modifiable:
            self.erreur("classement.json est illisible : corrigez-le (ou supprimez-le), puis changez de CSV ou relancez l'interface.")
            return
        arguments: list = ["classer", csv, "--racine", self.v_destination.get().strip() or biblio, "--bibliotheque", biblio]
        if (self.v_mode.get() == "hallmark" or self.v_hm_a_part.get()):
            if not (hallmark := self._csv_hallmark_pret()):
                return
            arguments += ["--hallmark", hallmark]
        if self.v_dossiers_vides.get():
            arguments.append("--supprimer-dossiers-vides")
        if appliquer:
            plan = self._plan()
            if plan is None:
                return
            if plan.ambigus and not messagebox.askyesno(
                "Films ambigus", f"{len(plan.ambigus)} film(s) correspondent à plusieurs catégories et ne seront PAS déplacés tant que vous n'aurez pas "
                "choisi (bouton « Trancher les films ambigus »).\n\nAppliquer quand même pour tous les autres ?",
            ):
                return
            if not self._confirmer_application("classer", "déplacer"):
                return
            arguments.append("--appliquer")
        self.lancer("classer", "classer.py", arguments, suivi=self.suivi_generique, apercu=not appliquer,
                    apres_succes=None if appliquer else self._proposer_de_trancher)

    def _proposer_de_trancher(self) -> None:
        """Après un aperçu : s'il reste des films ambigus, propose de les trancher tout de suite."""
        plan = self._plan()
        if plan and plan.ambigus and messagebox.askyesno("Films ambigus", f"{len(plan.ambigus)} film(s) correspondent à plusieurs catégories.\n\nLes trancher maintenant ?"):
            self.act_trancher()

    def act_trancher(self) -> None:
        plan = self._plan()
        if plan is None:
            return
        if not plan.ambigus:
            messagebox.showinfo("Films ambigus", "Aucun film ambigu avec vos réglages actuels.")
            return
        fichier = self._chemin_csv().with_name(NOM_CHOIX)

        def fini(choix: dict) -> None:
            sauver_choix(fichier, choix)
            self._ecrire(f"Choix enregistrés dans {fichier.name}. Relancez l'aperçu pour voir le résultat.\n", "ok")
        DialogueAmbigus(self, plan.ambigus, charger_choix(fichier), fini)

    # ---------------------------------------------------------------- historiques et annulation
    def rafraichir_historiques(self) -> None:
        texte = self.v_csv.get().strip()
        dossier = Path(texte).parent if texte else None
        manuels = [h for h in self.historiques if dossier is None or h.parent != dossier]
        trouves, vus = [], set()
        if dossier and dossier.is_dir():
            for motif, libelle in MOTIFS_HISTORIQUE:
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
        arguments: list = [self.historiques[selection[0]], "--inventaire", csv]
        if biblio := self.v_biblio.get().strip():
            arguments += ["--bibliotheque", biblio]
        if self.v_dossiers_vides.get():
            arguments.append("--supprimer-dossiers-vides")
        if appliquer:
            if not self._confirmer_application("annuler", "remettre à leur ancien emplacement"):
                return
            arguments.append("--appliquer")
        self.lancer("annuler", "annuler_historique.py", arguments, suivi=self.suivi_generique, apercu=not appliquer)

    # ---------------------------------------------------------------- suivi de progression
    def suivi_inventaire(self, ligne: str) -> None:
        if m := re.match(r"PROGRES (\d+)/(\d+)", ligne):
            fait, total = int(m[1]), max(1, int(m[2]))
            self.barre.determine(fait / total)
            self.l_statut.config(text=f"Analyse des fichiers : {fait} / {total}", fg=C["mauve"])

    def suivi_telechargement(self, ligne: str) -> None:
        if m := re.match(r"PROGRES (\d+)/(\d+)", ligne):
            fait, total = int(m[1]), max(1, int(m[2]))
            self.barre.determine(fait / total)
            self.l_statut.config(text=f"Téléchargement : {fait} / {total} Mo", fg=C["mauve"])
        elif ligne.startswith("Téléchargement de"):
            self.l_statut.config(text=ligne.rstrip(".") , fg=C["mauve"])

    def suivi_imdb(self, ligne: str) -> None:
        """La recherche annonce son nombre de phases (« PROGRES phases=6 ») puis chaque lecture de dataset en démarre une."""
        etat = self.suivi_etat
        if m := re.match(r"PROGRES phases=(\d+)", ligne):
            etat["total"] = int(m[1])
        elif re.match(r"Lecture des? ", ligne):
            etat["phase"] += 1
            self.barre.determine(min(0.97, (etat["phase"] - 1) / etat["total"] + 0.02))
            self.l_statut.config(text=f"Phase {etat['phase']} / {etat['total']} : {ligne.rstrip('.')}", fg=C["mauve"])
        elif ligne.startswith("Studios :"):
            self.l_statut.config(text=ligne, fg=C["mauve"])

    def suivi_generique(self, ligne: str) -> None:
        pass

    # ---------------------------------------------------------------- tableau de bord
    def rafraichir_stats(self) -> None:
        csv = Path(self.v_csv.get().strip() or "x")
        if not csv.is_file():
            for etiquette in self.tuiles.values():
                etiquette.config(text="-")
            return
        try:
            colonnes, lignes = lire_csv(csv)
            videos = list(filter(est_film_a_traiter, lignes))
            avec_statut = "statut_imdb" in colonnes
            sures = sum(1 for l in videos if statut_utilisable(l.get("statut_imdb", "")))
            averifier = sum(1 for l in videos if l.get("statut_imdb") == "à vérifier")
            nontraites = sum(1 for l in videos if not l.get("statut_imdb", "").strip() and not l.get("imdb_id", "").strip())
            ranges = sum(1 for l in videos if l.get("dossier_classement", "").strip())
            try:
                doublons = len(trouver_doublons(lignes)) if avec_statut else "-"
            except KeyError:
                doublons = "-"
        except Exception:  # noqa: BLE001  (CSV ouvert ailleurs, mal formé...)
            return
        pourcentage = f" · {sures / len(videos):.0%}" if videos and avec_statut else ""
        valeurs = {"videos": len(videos), "sures": sures, "averifier": averifier, "nontraites": nontraites if avec_statut else "-", "doublons": doublons, "ranges": ranges}
        for cle, valeur in valeurs.items():
            self.tuiles[cle].config(text=str(valeur))
        self.legendes["sures"].config(text=f"IDs sûrs{pourcentage}")


def main() -> None:
    racine = tk.Tk()
    Application(racine)
    racine.mainloop()


if __name__ == "__main__":
    main()
