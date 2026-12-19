"""Fenêtres de l'interface graphique : choisir les studios, les catégories, trancher les films ambigus, etc.

Ce fichier n'est pas à lancer : il est utilisé par lancer_gui.py. Chaque fenêtre est une petite classe qui
hérite de Dialogue (titre, aide, pied avec ANNULER / ENREGISTRER) et rend son résultat par une fonction
`quand_fini(...)` : elle ne touche jamais elle-même aux fichiers de configuration.
"""

import tkinter as tk
from collections import defaultdict
from tkinter import messagebox

from classement import (
    ConfigInvalide, Regles, compter_classiques, dict_en_lignes, fusionner_defauts, lignes_en_dict, suggestions_genres,
)
from gui_widgets import BoutonNeon, C, CaseNeon, ChampSaisie, ChoixNeon, MenuNeon, liste_defilante


class Dialogue(tk.Toplevel):
    """Fenêtre de base : titre, texte d'aide, zone centrale `corps` et boutons ANNULER / ENREGISTRER."""

    def __init__(self, app, titre: str, aide: str, taille: str = "1120x800", mini: tuple[int, int] = (940, 640)):
        super().__init__(app.racine)
        self.app = app
        self.title(titre)
        self.configure(bg=C["fond"])
        self.geometry(taille)
        self.minsize(*mini)
        self.transient(app.racine)
        tk.Label(self, text=titre, bg=C["fond"], fg=C["mauve"], font=app.f_titre).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(self, text=aide, bg=C["fond"], fg=C["discret"], font=app.f_ui, justify="left", anchor="w", wraplength=int(taille.split("x")[0]) - 60).pack(anchor="w", padx=16)
        self.pied = tk.Frame(self, bg=C["fond"])
        self.pied.pack(side="bottom", fill="x", padx=16, pady=12)
        self.corps = tk.Frame(self, bg=C["fond"])
        self.corps.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        BoutonNeon(self.pied, "ENREGISTRER", self.enregistrer, C["vert"], fond=C["fond"], police=app.f_gras).pack(side="right")
        BoutonNeon(self.pied, "ANNULER", self.destroy, C["rose"], fond=C["fond"], police=app.f_gras).pack(side="right", padx=8)
        try:
            self.grab_set()
        except tk.TclError:  # fenêtre pas encore affichée sur certains systèmes : sans gravité
            pass

    def enregistrer(self) -> None:
        raise NotImplementedError

    def titre_section(self, parent, texte: str) -> tk.Label:
        return tk.Label(parent, text=texte, bg=C["fond"], fg=C["texte"], font=self.app.f_gras, anchor="w")

    def zone_texte(self, parent, hauteur: int, contenu: str = "", largeur: int | None = None, lecture_seule: bool = False):
        """Zone de texte avec barre de défilement. Retourne (cadre à placer, widget Text)."""
        cadre = tk.Frame(parent, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
        zone = tk.Text(
            cadre, height=hauteur, wrap="none", bg=C["console"] if lecture_seule else C["panneau2"], fg=C["texte"],
            insertbackground=C["mauve"], relief="flat", font=self.app.f_mono, undo=True, highlightthickness=0, padx=8, pady=6,
        )
        if largeur:
            zone.config(width=largeur)
        barre = self.app.ttk.Scrollbar(cadre, orient="vertical", command=zone.yview)
        zone.config(yscrollcommand=barre.set)
        barre.pack(side="right", fill="y")
        zone.pack(side="left", fill="both", expand=True)
        zone.insert("1.0", contenu)
        if lecture_seule:
            zone.config(state="disabled")
        return cadre, zone

    def liste_choix(self, parent, largeur: int = 40, hauteur: int = 12):
        """Liste à sélection multiple avec barre de défilement. Retourne (cadre à placer, Listbox)."""
        cadre = tk.Frame(parent, bg=C["panneau"], highlightthickness=1, highlightbackground=C["ligne"])
        liste = tk.Listbox(
            cadre, selectmode="extended", width=largeur, height=hauteur, bg=C["console"], fg=C["texte"], font=self.app.f_mono,
            selectbackground=C["mauve"], selectforeground=C["fond"], relief="flat", highlightthickness=0, activestyle="none",
        )
        barre = self.app.ttk.Scrollbar(cadre, orient="vertical", command=liste.yview)
        liste.config(yscrollcommand=barre.set)
        barre.pack(side="right", fill="y")
        liste.pack(side="left", fill="both", expand=True)
        return cadre, liste

    def erreur_saisie(self, message: str) -> None:
        messagebox.showerror("À corriger", message, parent=self)


def _min_films(valeur: str, defaut: int = 5) -> int:
    try:
        return max(1, int(valeur))
    except ValueError:
        return defaut


# --------------------------------------------------------------------------
# Studios
# --------------------------------------------------------------------------

class DialogueStudios(Dialogue):
    """Regrouper les studios (Walt Disney Pictures + Pixar -> « Disney ») et dire quoi faire des autres."""

    def __init__(self, app, config: dict, stats: dict, quand_fini):
        super().__init__(
            app, "Regrouper les studios",
            "Une ligne par dossier : « Disney: Disney, Pixar, Marvel Studios ». Un film va dans le premier groupe (de haut en bas) dont un nom "
            "apparaît, en mots entiers, dans l'un de ses studios (« Disney » reconnaît « Walt Disney Pictures »). Pour créer un groupe sans "
            "rien taper : sélectionnez des studios dans la liste de droite (Ctrl ou Maj pour plusieurs), donnez un nom, cliquez sur REGROUPER.",
        )
        self.stats, self.quand_fini = stats, quand_fini
        self.corps.columnconfigure(0, weight=1)
        self.corps.rowconfigure(0, weight=1)

        gauche = tk.Frame(self.corps, bg=C["fond"])
        gauche.grid(row=0, column=0, sticky="nsew")
        gauche.columnconfigure(0, weight=1)
        gauche.rowconfigure(1, weight=1)
        self.titre_section(gauche, "Mes groupes de studios (l'ordre est la priorité)").grid(row=0, column=0, sticky="w")
        cadre, self.t_groupes = self.zone_texte(gauche, 10, dict_en_lignes(config["studios"]))
        cadre.grid(row=1, column=0, sticky="nsew", pady=(2, 10))
        self.titre_section(gauche, "Les films des autres studios (ou sans studio connu)").grid(row=2, column=0, sticky="w")
        self.v_autres = tk.StringVar(value=config["autres_studios"])
        self.v_dossier_autres = tk.StringVar(value=config["dossier_autres_studios"])
        ChoixNeon(
            gauche, [("laisser", "restent où ils sont"), ("sans_dossier", "sans dossier studio (par genre seulement)"), ("dossier", "dans le dossier :")],
            self.v_autres, app.f_ui, fond=C["fond"],
        ).grid(row=3, column=0, sticky="w", pady=(2, 0))
        ChampSaisie(gauche, "", self.v_dossier_autres, app.f_ui, largeur=24, fond=C["fond"]).grid(row=4, column=0, sticky="w", pady=(2, 0))

        droite = tk.Frame(self.corps, bg=C["fond"])
        droite.grid(row=0, column=1, sticky="ns", padx=(16, 0))
        self.titre_section(droite, "Studios de votre inventaire").pack(anchor="w")
        self.v_min = tk.StringVar(value="3")
        ChampSaisie(droite, "Seulement ceux d'au moins", self.v_min, app.f_ui, largeur=4, aide="films", fond=C["fond"]).pack(anchor="w", pady=4)
        cadre_liste, self.liste = self.liste_choix(droite, largeur=44, hauteur=16)
        cadre_liste.pack(fill="both", expand=True)
        self.v_nom = tk.StringVar()
        ChampSaisie(droite, "Nom du groupe", self.v_nom, app.f_ui, largeur=22, fond=C["fond"]).pack(anchor="w", pady=(8, 4))
        BoutonNeon(droite, "REGROUPER LA SÉLECTION", self.regrouper, C["vert"], fond=C["fond"], police=app.f_gras).pack(anchor="w")
        self.v_min.trace_add("write", lambda *_: self.remplir_liste())
        self.t_groupes.bind("<KeyRelease>", lambda _e: self.remplir_liste())
        self.remplir_liste()

    def groupes_saisis(self) -> dict:
        return lignes_en_dict(self.t_groupes.get("1.0", "end"), "Groupes de studios")

    def remplir_liste(self) -> None:
        """Liste des studios fréquents ; ceux déjà couverts par un groupe sont marqués « → groupe »."""
        try:
            regles = Regles(fusionner_defauts({"studios": self.groupes_saisis()}))
        except ConfigInvalide:
            regles = None
        minimum = _min_films(self.v_min.get(), 3)
        self.noms = []
        self.liste.delete(0, "end")
        for nom, nombre in self.stats["studios"].most_common():
            if nombre < minimum:
                break
            groupe = regles.groupe_studio([nom]) if regles else None
            self.liste.insert("end", f"{nombre:4d}  {nom}" + (f"  → {groupe}" if groupe else ""))
            self.noms.append(nom)

    def regrouper(self) -> None:
        choisis = [self.noms[i] for i in self.liste.curselection()]
        nom = self.v_nom.get().strip() or (choisis[0] if choisis else "")
        if not choisis or not nom:
            self.erreur_saisie("Sélectionnez au moins un studio dans la liste, et donnez un nom au groupe.")
            return
        try:
            groupes = self.groupes_saisis()
        except ConfigInvalide as e:
            self.erreur_saisie(str(e))
            return
        groupes[nom] = list(dict.fromkeys(groupes.get(nom, []) + choisis))  # ajoute à un groupe existant du même nom
        self.t_groupes.delete("1.0", "end")
        self.t_groupes.insert("1.0", dict_en_lignes(groupes))
        self.v_nom.set("")
        self.remplir_liste()

    def enregistrer(self) -> None:
        try:
            modifs = {"studios": self.groupes_saisis(), "autres_studios": self.v_autres.get(), "dossier_autres_studios": self.v_dossier_autres.get().strip()}
            Regles(fusionner_defauts(modifs))
        except ConfigInvalide as e:
            self.erreur_saisie(str(e))
            return
        self.quand_fini(modifs)
        self.destroy()


# --------------------------------------------------------------------------
# Catégories de genres
# --------------------------------------------------------------------------

class DialogueCategories(Dialogue):
    """Définir les dossiers de genres (y compris les combinaisons), les grands classiques et le comportement si ambigu."""

    def __init__(self, app, config: dict, stats: dict, lignes: list[dict], quand_fini):
        super().__init__(
            app, "Catégories de genres",
            "Une ligne par dossier. « Comédie romantique: Comedy + Romance » = les films qui ont les DEUX genres. « Famille: Family, Animation » = "
            "les films qui ont l'UN OU L'AUTRE. Une combinaison est plus précise qu'un genre seul et l'emporte sur lui. Quand plusieurs catégories "
            "restent possibles, le film est « ambigu » : on vous demande de choisir. À droite, les genres de VOTRE inventaire (double-clic pour en faire un dossier).",
        )
        self.stats, self.lignes, self.quand_fini = stats, lignes, quand_fini
        self.corps.columnconfigure(0, weight=1)
        self.corps.rowconfigure(0, weight=1)

        gauche = tk.Frame(self.corps, bg=C["fond"])
        gauche.grid(row=0, column=0, sticky="nsew")
        gauche.columnconfigure(0, weight=1)
        gauche.rowconfigure(1, weight=1)
        self.titre_section(gauche, "Mes catégories").grid(row=0, column=0, sticky="w")
        cadre, self.t_categories = self.zone_texte(gauche, 12, dict_en_lignes(config["categories"]))
        cadre.grid(row=1, column=0, sticky="nsew", pady=(2, 8))

        options = tk.Frame(gauche, bg=C["fond"])
        options.grid(row=2, column=0, sticky="ew")
        self.titre_section(options, "Si un film correspond à plusieurs catégories").grid(row=0, column=0, sticky="w")
        self.v_ambigu = tk.StringVar(value=config["si_ambigu"])
        ChoixNeon(options, [("demander", "me demander"), ("premiere", "prendre la première de ma liste")], self.v_ambigu, app.f_ui, fond=C["fond"]).grid(row=1, column=0, sticky="w")

        self.titre_section(options, "Grands classiques (beaucoup de votes ET bonne note)").grid(row=2, column=0, sticky="w", pady=(10, 0))
        classiques = config["classiques"]
        self.v_votes, self.v_note, self.v_dossier_classiques = (tk.StringVar(value=str(classiques["votes_min"])), tk.StringVar(value=str(classiques["note_min"])), tk.StringVar(value=classiques["dossier"]))
        ligne = tk.Frame(options, bg=C["fond"])
        ligne.grid(row=3, column=0, sticky="w", pady=2)
        ChampSaisie(ligne, "au moins", self.v_votes, app.f_ui, largeur=9, aide="votes   et note ≥", fond=C["fond"]).pack(side="left")
        ChampSaisie(ligne, "", self.v_note, app.f_ui, largeur=5, fond=C["fond"]).pack(side="left", padx=(0, 10))
        self.l_classiques = tk.Label(ligne, text="", bg=C["fond"], fg=C["vert"], font=app.f_ui)
        self.l_classiques.pack(side="left")
        ChampSaisie(options, "Dossier à part (facultatif)", self.v_dossier_classiques, app.f_ui, largeur=22, fond=C["fond"]).grid(row=4, column=0, sticky="w", pady=2)
        tk.Label(
            options, bg=C["fond"], fg=C["discret"], font=app.f_ui, justify="left", anchor="w", wraplength=660,
            text="0 votes = fonction désactivée. Sans dossier à part, « Classique » reste utilisable comme un genre dans vos catégories "
                 "(ex. « Classiques Disney: Classique + Animation »).",
        ).grid(row=5, column=0, sticky="w")

        self.titre_section(options, "Noms des niveaux").grid(row=6, column=0, sticky="w", pady=(10, 0))
        self.v_films, self.v_series, self.v_defaut = tk.StringVar(value=config["dossier_films"]), tk.StringVar(value=config["dossier_series"]), tk.StringVar(value=config["categorie_par_defaut"])
        ligne2 = tk.Frame(options, bg=C["fond"])
        ligne2.grid(row=7, column=0, sticky="w", pady=2)
        ChampSaisie(ligne2, "Films", self.v_films, app.f_ui, largeur=10, fond=C["fond"]).pack(side="left", padx=(0, 14))
        ChampSaisie(ligne2, "Séries", self.v_series, app.f_ui, largeur=10, fond=C["fond"]).pack(side="left", padx=(0, 14))
        ChampSaisie(ligne2, "Aucune catégorie", self.v_defaut, app.f_ui, largeur=10, fond=C["fond"]).pack(side="left")
        for variable in (self.v_votes, self.v_note):
            variable.trace_add("write", lambda *_: self.maj_classiques())
        self.maj_classiques()

        droite = tk.Frame(self.corps, bg=C["fond"])
        droite.grid(row=0, column=1, sticky="ns", padx=(16, 0))
        self.titre_section(droite, "Genres de votre inventaire").pack(anchor="w")
        self.v_min = tk.StringVar(value="10")
        ChampSaisie(droite, "Seulement ceux d'au moins", self.v_min, app.f_ui, largeur=4, aide="films", fond=C["fond"]).pack(anchor="w", pady=4)
        cadre_liste, self.liste = self.liste_choix(droite, largeur=34, hauteur=18)
        cadre_liste.pack(fill="both", expand=True)
        self.liste.bind("<Double-Button-1>", lambda _e: self.ajouter())
        BoutonNeon(droite, "AJOUTER LA SÉLECTION", self.ajouter, C["vert"], fond=C["fond"], police=app.f_gras).pack(anchor="w", pady=(8, 0))
        self.v_min.trace_add("write", lambda *_: self.remplir_liste())
        self.remplir_liste()

    def maj_classiques(self) -> None:
        try:
            nombre = compter_classiques(self.lignes, int(self.v_votes.get() or 0), float(self.v_note.get().replace(",", ".") or 0))
            self.l_classiques.config(text=f"→ {nombre} film(s) de votre inventaire")
        except ValueError:
            self.l_classiques.config(text="")

    def remplir_liste(self) -> None:
        self.suggestions = suggestions_genres(self.stats, _min_films(self.v_min.get(), 10))
        self.liste.delete(0, "end")
        for regle, nombre in self.suggestions:
            self.liste.insert("end", f"{nombre:4d}  {regle}")

    def ajouter(self) -> None:
        try:
            categories = lignes_en_dict(self.t_categories.get("1.0", "end"), "Catégories")
        except ConfigInvalide as e:
            self.erreur_saisie(str(e))
            return
        for i in self.liste.curselection():
            regle = self.suggestions[i][0]
            categories.setdefault(regle.replace(" + ", "-"), [regle])
        self.t_categories.delete("1.0", "end")
        self.t_categories.insert("1.0", dict_en_lignes(categories))

    def enregistrer(self) -> None:
        try:
            modifs = {
                "categories": lignes_en_dict(self.t_categories.get("1.0", "end"), "Catégories"),
                "si_ambigu": self.v_ambigu.get(), "dossier_films": self.v_films.get().strip(), "dossier_series": self.v_series.get().strip(),
                "categorie_par_defaut": self.v_defaut.get().strip(),
                "classiques": {"votes_min": self.v_votes.get().strip() or 0, "note_min": self.v_note.get().strip().replace(",", ".") or 0, "dossier": self.v_dossier_classiques.get().strip()},
            }
            Regles(fusionner_defauts(modifs))
        except ConfigInvalide as e:
            self.erreur_saisie(str(e))
            return
        self.quand_fini(modifs)
        self.destroy()


# --------------------------------------------------------------------------
# Films ambigus
# --------------------------------------------------------------------------

SANS_CHOIX = "(à choisir)"
COMME_GROUPE = "(comme le groupe)"


class DialogueAmbigus(Dialogue):
    """Trancher les films qui correspondent à plusieurs catégories : un choix par combinaison de genres, ou film par film."""

    def __init__(self, app, ambigus: list, choix: dict, quand_fini):
        super().__init__(
            app, "Films ambigus",
            "Ces films correspondent à plusieurs catégories. Ils sont regroupés par combinaison de genres : un seul choix règle tout le groupe "
            "(et sera retenu pour les futurs films de même combinaison). Cliquez sur « voir les films » pour faire une exception film par film.",
        )
        self.choix, self.quand_fini = choix, quand_fini
        groupes: dict[str, list] = defaultdict(list)
        for a in ambigus:
            groupes[a.cle].append(a)
        self.v_groupes: dict[str, tk.StringVar] = {}
        self.v_films: dict[str, tk.StringVar] = {}
        self.titre_section(self.corps, f"{len(ambigus)} film(s) ambigu(s) · {len(groupes)} combinaison(s) de genres").pack(anchor="w")
        cadre, interieur = liste_defilante(self.corps)
        cadre.pack(fill="both", expand=True, pady=(4, 0))
        for cle, films in sorted(groupes.items(), key=lambda t: -len(t[1])):
            self.ajouter_groupe(interieur, cle, films)

    def ajouter_groupe(self, parent, cle: str, films: list) -> None:
        app, candidats = self.app, films[0].candidats
        cadre = tk.Frame(parent, bg=C["panneau"])
        cadre.pack(fill="x", padx=8, pady=5)
        entete = tk.Frame(cadre, bg=C["panneau"])
        entete.pack(fill="x")
        tk.Label(entete, text=f"{films[0].genres}", bg=C["panneau"], fg=C["rose"], font=app.f_gras, anchor="w", width=34).pack(side="left")
        tk.Label(entete, text=f"{len(films)} film(s)   → pour tous :", bg=C["panneau"], fg=C["discret"], font=app.f_ui, anchor="w", width=24).pack(side="left")
        retenu = self.choix["groupes"].get(cle)
        v_groupe = tk.StringVar(value=retenu if retenu in candidats else SANS_CHOIX)
        self.v_groupes[cle] = v_groupe
        MenuNeon(entete, v_groupe, [SANS_CHOIX] + candidats, app.f_ui, largeur=24).pack(side="left", padx=8)
        detail = tk.Frame(cadre, bg=C["panneau"])
        etat = {"ouvert": False}
        bouton = tk.Label(entete, text="voir les films ▸", bg=C["panneau"], fg=C["mauve"], font=app.f_ui, cursor="hand2")
        bouton.pack(side="right", padx=8)

        def basculer(_e=None):
            etat["ouvert"] = not etat["ouvert"]
            bouton.config(text="masquer ▾" if etat["ouvert"] else "voir les films ▸")
            if etat["ouvert"]:
                detail.pack(fill="x", padx=14, pady=(4, 2))
            else:
                detail.pack_forget()
        bouton.bind("<Button-1>", basculer)

        for a in films:
            imdb_id = a.film["imdb_id"]
            memorise = self.choix["films"].get(imdb_id)
            v_film = tk.StringVar(value=memorise if memorise in candidats else COMME_GROUPE)
            self.v_films[imdb_id] = v_film
            ligne = tk.Frame(detail, bg=C["panneau"])
            ligne.pack(fill="x", pady=1)
            tk.Label(ligne, text=a.film["nom"], bg=C["panneau"], fg=C["texte"], font=app.f_ui, anchor="w").pack(side="left")
            MenuNeon(ligne, v_film, [COMME_GROUPE] + candidats, app.f_ui, largeur=24).pack(side="right")

    def enregistrer(self) -> None:
        for cle, variable in self.v_groupes.items():
            if variable.get() == SANS_CHOIX:
                self.choix["groupes"].pop(cle, None)
            else:
                self.choix["groupes"][cle] = variable.get()
        for imdb_id, variable in self.v_films.items():
            if variable.get() == COMME_GROUPE:
                self.choix["films"].pop(imdb_id, None)
            else:
                self.choix["films"][imdb_id] = variable.get()
        self.quand_fini(self.choix)
        self.destroy()


# --------------------------------------------------------------------------
# Petites séries Hallmark
# --------------------------------------------------------------------------

class DialogueSeries(Dialogue):
    """Choisir les petites séries Hallmark à ranger par seasonal programming plutôt que dans Série/<nom>/."""

    def __init__(self, app, series: dict, choisies: list[str], taille: int, quand_fini):
        super().__init__(
            app, "Petites séries : Série/ ou programmation ?",
            "Séries présentes dans VOTRE inventaire. Cochez celles dont les films doivent être rangés dans le dossier de leur seasonal "
            "programming (comme des films isolés). Les séries décochées restent dans Série/<nom de la série>/.",
            taille="780x660", mini=(700, 520),
        )
        self.series, self.quand_fini, self.affichees = series, quand_fini, []
        self.cases = {nom: tk.BooleanVar(value=nom in choisies) for nom in series}
        entete = tk.Frame(self.corps, bg=C["fond"])
        entete.pack(fill="x", pady=(0, 8))
        self.v_taille = tk.StringVar(value=str(taille))
        ChampSaisie(entete, "Séries de", self.v_taille, app.f_ui, largeur=4, aide="films ou moins (au total)", fond=C["fond"]).pack(side="left")
        self.l_compte = tk.Label(entete, text="", bg=C["fond"], fg=C["discret"], font=app.f_ui)
        self.l_compte.pack(side="right")
        cadre, self.liste = liste_defilante(self.corps)
        cadre.pack(fill="both", expand=True)
        BoutonNeon(self.pied, "TOUT COCHER", lambda: self.tout(True), C["mauve"], fond=C["fond"], police=app.f_gras).pack(side="left")
        BoutonNeon(self.pied, "TOUT DÉCOCHER", lambda: self.tout(False), C["discret"], fond=C["fond"], police=app.f_gras).pack(side="left", padx=8)
        self.v_taille.trace_add("write", lambda *_: self.remplir())
        self.remplir()

    def remplir(self) -> None:
        try:
            maximum = max(1, int(self.v_taille.get()))
        except ValueError:
            return
        for enfant in self.liste.winfo_children():
            enfant.destroy()
        self.affichees = sorted((n for n, i in self.series.items() if i["films"] <= maximum), key=lambda n: (self.series[n]["films"], n.lower()))
        for nom in self.affichees:
            infos = self.series[nom]
            programmations = infos["programmations"]
            cible = max(programmations, key=programmations.get) if programmations else "aucune programmation : resterait dans Série/"
            CaseNeon(self.liste, f"{nom}   ({infos['possedes']} chez vous · {infos['films']} au total)", self.cases[nom], self.app.f_ui, f"→ {cible}").pack(anchor="w", padx=12, pady=4)
        self.l_compte.config(text=f"{len(self.affichees)} affichée(s) sur {len(self.series)} série(s) de votre inventaire")

    def tout(self, etat: bool) -> None:
        for nom in self.affichees:
            self.cases[nom].set(etat)

    def enregistrer(self) -> None:
        visibles = set(self.affichees)
        try:
            taille = max(1, int(self.v_taille.get()))
        except ValueError:
            taille = 5
        self.quand_fini(sorted(n for n, v in self.cases.items() if v.get() and n in visibles), taille)
        self.destroy()
