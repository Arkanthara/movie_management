"""Règles de classement des films : configuration, choix du dossier de chaque film, planification.

Ce fichier n'est pas à lancer : il est utilisé par classer.py (en ligne de commande) et par l'interface
graphique. Il ne fait AUCUN déplacement ; il calcule seulement où chaque film irait (« le plan »).

Deux modes (clé "mode" de la configuration) :
    "normal"   : par studio et/ou par genre, avec en option les films Hallmark rangés à part ;
    "hallmark" : seuls les films du CSV Hallmark sont rangés, par programmation saisonnière ou par série.

Mode normal : <Studio>/<Movies ou Series>/<Catégorie>/, où le niveau studio et le niveau catégorie sont
chacun facultatifs (clés "par_studio" et "par_genre").
Mode hallmark (ou films Hallmark à part) : <Hallmark>/<programmation>/ ou <Hallmark>/Série/<nom de la série>/.
"""

import json
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from commun import (
    GENRES_FR, est_film_a_traiter, extraire_imdb_id, lire_csv, nettoyer_nom, normaliser, statut_utilisable,
)
from studios import SUFFIXE_DISTRIBUTEUR

NOM_CONFIG = "classement.json"
NOM_CHOIX = "choix_classement.json"
DOSSIER_SERIES_HALLMARK = "Série"
GENRE_CLASSIQUE = "Classique"  # genre « virtuel » ajouté aux grands classiques (utilisable dans les catégories)

DEFAUTS = {
    "mode": "normal",
    "par_studio": False,
    "par_genre": True,
    "studios": {
        "Disney": ["Disney", "Pixar", "Marvel Studios", "Lucasfilm"],
        "DreamWorks": ["DreamWorks"],
        "Warner Bros": ["Warner Bros", "New Line Cinema"],
        "Universal": ["Universal Pictures", "Illumination"],
    },
    "autres_studios": "laisser",           # laisser | sans_dossier | dossier
    "dossier_autres_studios": "Autres studios",
    "categories": {
        "Animation": ["Animation"],
        "Action-Aventure": ["Action + Adventure"],
        "Comédie romantique": ["Comedy + Romance"],
        "Action": ["Action"],
        "Aventure": ["Adventure"],
        "Famille": ["Family"],
        "Comédie": ["Comedy"],
        "Romance": ["Romance"],
        "Drame": ["Drama"],
        "Thriller": ["Thriller", "Crime", "Mystery"],
        "Horreur": ["Horror"],
        "Science-fiction et Fantastique": ["Sci-Fi", "Fantasy"],
    },
    "categorie_par_defaut": "Autres",
    "si_ambigu": "demander",               # demander | premiere
    "classiques": {"votes_min": 0, "note_min": 7.5, "dossier": ""},  # votes_min 0 = fonction désactivée
    "dossier_films": "Movies",
    "dossier_series": "Series",
    "hallmark": {"a_part": False, "dossier": "Hallmark", "series_par_programmation": [], "non_hallmark": ""},
}
CHOIX_MODE = ("normal", "hallmark")
CHOIX_AUTRES_STUDIOS = ("laisser", "sans_dossier", "dossier")
CHOIX_AMBIGU = ("demander", "premiere")


class ConfigInvalide(ValueError):
    """Le fichier de configuration (ou ce que l'utilisateur a saisi) contient une erreur, expliquée en français."""


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def fusionner_defauts(brut: dict) -> dict:
    """Configuration complète : valeurs par défaut, remplacées par celles de `brut` (les clés « _... » sont ignorées)."""
    config = json.loads(json.dumps(DEFAUTS))  # copie profonde
    for cle, valeur in brut.items():
        if cle.startswith("_") or cle not in config:
            continue
        if isinstance(config[cle], dict) and cle in ("classiques", "hallmark") and isinstance(valeur, dict):
            config[cle].update(valeur)
        else:
            config[cle] = valeur
    return config


def charger_config(chemin: Path) -> dict:
    """Lit la configuration (valeurs par défaut si le fichier n'existe pas) et la valide."""
    brut = {}
    if chemin.is_file():
        try:
            brut = json.loads(chemin.read_text(encoding="utf-8-sig"))
        except ValueError as erreur:
            raise ConfigInvalide(
                f"{chemin.name} n'est pas un JSON valide ({erreur}). Une virgule oubliée ou en trop, ou un guillemet "
                "manquant, est la cause habituelle."
            ) from erreur
        if not isinstance(brut, dict):
            raise ConfigInvalide(f"{chemin.name} doit contenir un objet JSON {{ ... }}.")
    config = fusionner_defauts(brut)
    Regles(config)  # valide
    return config


def sauver_config(chemin: Path, config: dict) -> None:
    Regles(config)  # ne jamais écrire une configuration mal formée
    chemin.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _liste_de_textes(valeur, endroit: str) -> list[str]:
    if isinstance(valeur, str):
        valeur = [valeur]
    if not isinstance(valeur, list) or not all(isinstance(v, str) for v in valeur):
        raise ConfigInvalide(f"{endroit} doit être une liste de textes.")
    return [v.strip() for v in valeur if v.strip()]


# --------------------------------------------------------------------------
# Genres
# --------------------------------------------------------------------------

# Nom de genre (anglais ou français, sans accents) -> forme canonique : on compare sans se soucier de la langue.
_CANONIQUE = {normaliser(en): normaliser(en) for en in GENRES_FR}
_CANONIQUE.update({normaliser(fr): normaliser(en) for en, fr in GENRES_FR.items()})
_CANONIQUE.update({"crime": "crime", "classic": "classique", "classique": "classique"})


def genre_canonique(genre: str) -> str:
    texte = normaliser(genre)
    return _CANONIQUE.get(texte, texte)


def parser_regle(regle, endroit: str = "catégorie") -> list[frozenset[str]]:
    """"Action + Adventure, Family" -> [{action, adventure}, {family}] : alternatives séparées par « , »,
    genres à combiner (tous requis) séparés par « + ». Accepte aussi une liste d'alternatives."""
    morceaux = [regle] if isinstance(regle, str) else regle
    alternatives = []
    for morceau in _liste_de_textes(morceaux, endroit):
        for alternative in morceau.split(","):
            genres = frozenset(genre_canonique(g) for g in alternative.split("+") if g.strip())
            if genres:
                alternatives.append(genres)
    if not alternatives:
        raise ConfigInvalide(f"{endroit} : aucun genre indiqué.")
    return alternatives


def separer_genres(texte: str) -> list[str]:
    return [g.strip() for g in (texte or "").split(",") if g.strip()]


def separer_studios(texte: str) -> tuple[list[str], bool]:
    """"Pixar, Walt Disney Pictures" -> (["Pixar", "Walt Disney Pictures"], False). « (distrib.) » est retiré et signalé."""
    texte = (texte or "").strip()
    suffixe = SUFFIXE_DISTRIBUTEUR.strip()
    distributeur = texte.endswith(suffixe)
    if distributeur:
        texte = texte[: -len(suffixe)]
    return [s.strip() for s in texte.split(",") if s.strip()], distributeur


# --------------------------------------------------------------------------
# Règles
# --------------------------------------------------------------------------

class Regles:
    """Configuration validée, avec les méthodes qui décident du dossier d'un film."""

    def __init__(self, config: dict):
        self.config = config
        c = config
        if c["mode"] not in CHOIX_MODE:
            raise ConfigInvalide(f"« mode » doit valoir {' ou '.join(CHOIX_MODE)}.")
        for cle in ("par_studio", "par_genre"):
            if not isinstance(c[cle], bool):
                raise ConfigInvalide(f"« {cle} » doit valoir true ou false.")
        if c["autres_studios"] not in CHOIX_AUTRES_STUDIOS:
            raise ConfigInvalide(f"« autres_studios » doit valoir {', '.join(CHOIX_AUTRES_STUDIOS)}.")
        if c["si_ambigu"] not in CHOIX_AMBIGU:
            raise ConfigInvalide(f"« si_ambigu » doit valoir {' ou '.join(CHOIX_AMBIGU)}.")
        for cle in ("dossier_autres_studios", "categorie_par_defaut", "dossier_films", "dossier_series"):
            if not isinstance(c[cle], str):
                raise ConfigInvalide(f"« {cle} » doit être un texte.")
        if not isinstance(c["studios"], dict) or not isinstance(c["categories"], dict):
            raise ConfigInvalide("« studios » et « categories » doivent être des listes de lignes « Nom: ... ».")

        self.studios: list[tuple[str, set[str]]] = []
        for nom, alias in c["studios"].items():
            dossier = nettoyer_nom(nom)
            if not dossier:
                raise ConfigInvalide(f"Nom de groupe de studios invalide : « {nom} ».")
            noms = {normaliser(a) for a in _liste_de_textes(alias, f"Studios / {nom}")} | {normaliser(nom)}
            self.studios.append((dossier, noms - {""}))

        self.categories: list[tuple[str, list[frozenset[str]]]] = []
        for nom, regle in c["categories"].items():
            dossier = nettoyer_nom(nom)
            if not dossier:
                raise ConfigInvalide(f"Nom de catégorie invalide : « {nom} ».")
            self.categories.append((dossier, parser_regle(regle, f"Catégorie « {nom} »")))

        classiques = c["classiques"]
        try:
            self.votes_classique = max(0, int(classiques["votes_min"]))
            self.note_classique = float(classiques["note_min"])
        except (TypeError, ValueError) as erreur:
            raise ConfigInvalide("« classiques » : votes_min doit être un nombre entier et note_min un nombre (ex. 7.5).") from erreur
        self.dossier_classiques = nettoyer_nom(classiques["dossier"] or "")

        hm = c["hallmark"]
        self.hallmark_a_part = bool(hm["a_part"])
        self.dossier_hallmark = nettoyer_nom(hm["dossier"] or "")
        self.non_hallmark = nettoyer_nom(hm["non_hallmark"] or "")
        self.series_programmation = frozenset(normaliser(s) for s in _liste_de_textes(hm["series_par_programmation"], "Hallmark / séries"))

        self.mode_hallmark = c["mode"] == "hallmark"
        self.hallmark_actif = self.mode_hallmark or self.hallmark_a_part
        self.par_studio = c["par_studio"] and not self.mode_hallmark
        self.par_genre = c["par_genre"] and not self.mode_hallmark

    def verifier_pret(self) -> None:
        """Vérifie que la configuration permet de classer quelque chose (appelé juste avant de classer)."""
        if not self.mode_hallmark and not (self.par_studio or self.par_genre or self.hallmark_a_part):
            raise ConfigInvalide("Rien à faire : cochez « Ranger par studio », « Ranger par genre » ou « Films Hallmark à part ».")
        if self.par_studio and not self.studios:
            raise ConfigInvalide("« Ranger par studio » est coché mais aucun groupe de studios n'est défini.")
        if self.par_genre and not self.categories:
            raise ConfigInvalide("« Ranger par genre » est coché mais aucune catégorie n'est définie.")

    # -- studios
    def groupe_studio(self, studios: list[str]) -> str | None:
        """Premier groupe dont un nom figure (mots entiers) dans l'un des studios du film."""
        noms = [f" {normaliser(s)} " for s in studios]
        for dossier, alias in self.studios:
            if any(f" {a} " in nom for a in alias for nom in noms):
                return dossier
        return None

    # -- genres
    def est_classique(self, film: dict) -> bool:
        return est_classique(film, self.votes_classique, self.note_classique)

    def genres_du_film(self, film: dict) -> frozenset[str]:
        genres = {genre_canonique(g) for g in separer_genres(film.get("genres", ""))}
        if self.est_classique(film):
            genres.add(genre_canonique(GENRE_CLASSIQUE))
        return frozenset(genres)

    def categories_possibles(self, genres: frozenset[str]) -> list[str]:
        """Catégories qui conviennent à ces genres, en ne gardant que les plus précises.

        Une catégorie convient si l'une de ses alternatives est entièrement présente dans les genres du film.
        « Action + Adventure » (2 genres) est plus précise que « Action » (1 genre) : elle l'emporte.
        """
        scores = {}
        for dossier, alternatives in self.categories:
            satisfaites = [len(a) for a in alternatives if a <= genres]
            if satisfaites:
                scores[dossier] = max(satisfaites)
        if not scores:
            return []
        meilleur = max(scores.values())
        return [dossier for dossier, _ in self.categories if scores.get(dossier) == meilleur]


def est_classique(film: dict, votes_min: int, note_min: float) -> bool:
    """Grand classique : au moins votes_min votes ET une note d'au moins note_min (votes_min = 0 : fonction désactivée)."""
    if not votes_min:
        return False
    try:
        votes = int(film.get("votes") or 0)
        note = float((film.get("note") or "0").replace(",", "."))
    except ValueError:
        return False
    return votes >= votes_min and note >= note_min


def compter_classiques(lignes: list[dict], votes_min: int, note_min: float) -> int:
    return sum(est_classique(f, votes_min, note_min) for f in filter(est_film_a_traiter, lignes))


def cle_genres(genres: frozenset[str]) -> str:
    return "+".join(sorted(genres))


# --------------------------------------------------------------------------
# Texte <-> configuration (format des lignes « Nom: règle » de l'interface)
# --------------------------------------------------------------------------

def lignes_en_dict(texte: str, nom_bloc: str) -> dict[str, list[str]]:
    """"Disney: Disney, Pixar" (une ligne par dossier) -> {"Disney": ["Disney", "Pixar"]}."""
    resultat = {}
    for numero, ligne in enumerate(texte.splitlines(), 1):
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        nom, deux_points, liste = ligne.partition(":")
        if not deux_points or not nom.strip():
            raise ConfigInvalide(f"{nom_bloc}, ligne {numero} : format attendu « Nom du dossier: ... » (reçu : « {ligne} »).")
        resultat[nom.strip()] = [x.strip() for x in liste.split(",") if x.strip()]
    return resultat


def dict_en_lignes(dico: dict) -> str:
    """Inverse de lignes_en_dict (une ligne « Nom: valeur 1, valeur 2 » par entrée)."""
    return "\n".join(f"{nom}: {', '.join(liste if isinstance(liste, list) else [liste])}" for nom, liste in dico.items())


# --------------------------------------------------------------------------
# Choix de l'utilisateur pour les films ambigus
# --------------------------------------------------------------------------

def charger_choix(chemin: Path) -> dict:
    """{"films": {imdb_id: dossier}, "groupes": {clé de genres: dossier}} (vide si le fichier n'existe pas)."""
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        donnees = {}
    return {"films": dict(donnees.get("films", {})), "groupes": dict(donnees.get("groupes", {}))}


def sauver_choix(chemin: Path, choix: dict) -> None:
    chemin.write_text(json.dumps(choix, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# CSV Hallmark
# --------------------------------------------------------------------------

def charger_hallmark(chemin: Path) -> tuple[dict[str, dict], int]:
    """Lit le CSV Hallmark. Retourne ({imdb_id: {programmation, serie}}, nombre de lignes « à vérifier » ignorées).

    Colonnes : imdb_id (ajoutée par trouver_imdb_id.py), series, seasonal_programming. Une ligne dont le
    statut_imdb est « à vérifier » est ignorée : son ID n'est pas assez sûr pour déplacer un fichier.
    """
    colonnes, lignes = lire_csv(chemin)
    for colonne in ("imdb_id", "series", "seasonal_programming"):
        if colonne not in colonnes:
            raise ConfigInvalide(
                f"Colonne « {colonne} » absente de {chemin.name}."
                + (" Lancez d'abord « Préparer le CSV Hallmark » (il ajoute imdb_id)." if colonne == "imdb_id" else "")
            )
    films, ignorees = {}, 0
    for ligne in lignes:
        imdb_id = extraire_imdb_id(ligne["imdb_id"])
        statut = ligne.get("statut_imdb", "")
        if not imdb_id:
            continue
        if statut.strip() and not statut_utilisable(statut):
            ignorees += 1
            continue
        films.setdefault(imdb_id, {"programmation": ligne["seasonal_programming"].strip(), "serie": ligne["series"].strip()})
    return films, ignorees


def charger_series(chemin: Path) -> dict[str, dict]:
    """Séries du CSV Hallmark : {nom: {"films": nombre de lignes, "programmations": Counter}} (pour repérer les petites séries)."""
    series: dict[str, dict] = {}
    for ligne in lire_csv(chemin)[1]:
        nom = ligne.get("series", "").strip()
        if nom:
            infos = series.setdefault(nom, {"films": 0, "programmations": Counter()})
            infos["films"] += 1
            if programmation := ligne.get("seasonal_programming", "").strip():
                infos["programmations"][programmation] += 1
    return series


def dossier_hallmark(infos: dict, regles: Regles) -> Path | None:
    """Sous-dossier d'un film Hallmark : <programmation>, ou Série/<nom> (sauf petites séries rangées par programmation)."""
    cible_serie = None
    if infos["serie"]:
        nom_serie = nettoyer_nom(infos["serie"])
        cible_serie = Path(DOSSIER_SERIES_HALLMARK) / nom_serie if nom_serie else None
        if normaliser(infos["serie"]) not in regles.series_programmation or not infos["programmation"]:
            return cible_serie
    programmation = nettoyer_nom(infos["programmation"])
    return Path(programmation) if programmation else cible_serie


# --------------------------------------------------------------------------
# Le plan : où ira chaque film
# --------------------------------------------------------------------------

class Deplacement(NamedTuple):
    film: dict
    ancien: Path
    nouveau: Path
    libelle: str  # dossier relatif, pour l'affichage


class Ambigu(NamedTuple):
    film: dict
    genres: str          # genres du film, tels qu'écrits dans l'inventaire
    cle: str             # clé des genres (pour mémoriser un choix valable pour toute la combinaison)
    candidats: list[str]


class Plan:
    def __init__(self):
        self.deplacements: list[Deplacement] = []
        self.ambigus: list[Ambigu] = []
        self.ignores: list[str] = []     # fichiers qui posent problème (introuvable, existe déjà...)
        self.compteurs: Counter = Counter()


def _categorie(film: dict, regles: Regles, choix: dict) -> tuple[str | None, Ambigu | None]:
    """(dossier de catégorie, None) ou (None, film ambigu à trancher)."""
    if regles.dossier_classiques and regles.est_classique(film):
        return regles.dossier_classiques, None
    genres = regles.genres_du_film(film)
    possibles = regles.categories_possibles(genres)
    if not possibles:
        return nettoyer_nom(regles.config["categorie_par_defaut"]) or "Autres", None
    if len(possibles) == 1:
        return possibles[0], None
    cle, imdb_id = cle_genres(genres), extraire_imdb_id(film["imdb_id"])
    for retenu in (choix["films"].get(imdb_id), choix["groupes"].get(cle)):
        if retenu in possibles:
            return retenu, None
    if regles.config["si_ambigu"] == "premiere":
        return possibles[0], None
    return None, Ambigu(film, film.get("genres", ""), cle, possibles)


def _dossier_normal(film: dict, regles: Regles, choix: dict) -> tuple[Path | None, str, Ambigu | None]:
    """(sous-dossier, raison si aucun, film ambigu). Raisons : studio_non_liste, ambigu, non_concerne."""
    if not (regles.par_studio or regles.par_genre):
        return None, "non_concerne", None
    parties = []
    if regles.par_studio:
        studios, _ = separer_studios(film.get("studio", ""))
        groupe = regles.groupe_studio(studios) if studios else None
        if groupe:
            parties.append(groupe)
        elif regles.config["autres_studios"] == "dossier" and nettoyer_nom(regles.config["dossier_autres_studios"]):
            parties.append(nettoyer_nom(regles.config["dossier_autres_studios"]))
        elif not (regles.config["autres_studios"] == "sans_dossier" and regles.par_genre):
            return None, "studio_non_liste", None
    type_film = nettoyer_nom(regles.config["dossier_series"] if film.get("episode") else regles.config["dossier_films"])
    if type_film:  # niveau « type » (Movies / Series), supprimé s'il est vide
        parties.append(type_film)
    if regles.par_genre:
        categorie, ambigu = _categorie(film, regles, choix)
        if categorie is None:
            return None, "ambigu", ambigu
        parties.append(categorie)
    return (Path(*parties) if parties else None), "", None


def planifier(
    lignes: list[dict], regles: Regles, racine: Path, hallmark: dict[str, dict] | None = None, choix: dict | None = None
) -> Plan:
    """Calcule le déplacement de chaque film de l'inventaire. Ne touche à aucun fichier.

    Remplit aussi la colonne dossier_classement des lignes concernées (en mémoire).
    """
    regles.verifier_pret()
    choix = choix or {"films": {}, "groupes": {}}
    if regles.hallmark_actif and hallmark is None:
        raise ConfigInvalide("Le CSV Hallmark est nécessaire (mode Hallmark, ou « Films Hallmark à part »).")
    plan, reserves = Plan(), set()

    def ajouter(film: dict, cible: Path) -> None:
        chemin = Path(film["chemin_complet"])
        nouveau = racine / cible / chemin.name
        film["dossier_classement"] = cible.as_posix()
        if not chemin.is_file():
            plan.ignores.append(f"{chemin.name} : fichier introuvable")
        elif nouveau.resolve() == chemin.resolve():
            plan.compteurs["deja_bien_places"] += 1
        elif nouveau in reserves or nouveau.exists():
            plan.ignores.append(f"{chemin.name} : existe déjà dans '{cible.as_posix()}'")
        else:
            reserves.add(nouveau)
            plan.deplacements.append(Deplacement(film, chemin, nouveau, cible.as_posix()))

    for film in filter(est_film_a_traiter, lignes):
        if film.get("emplacement_origine"):  # en cours de tri par gerer_doublons.py
            plan.compteurs["en_tri"] += 1
            continue
        if not statut_utilisable(film["statut_imdb"]):
            plan.compteurs["en_attente"] += 1
            continue

        infos = hallmark.get(extraire_imdb_id(film["imdb_id"])) if regles.hallmark_actif else None
        if infos is not None:  # film Hallmark
            sous_dossier = dossier_hallmark(infos, regles)
            if sous_dossier is None:
                plan.ignores.append(f"{film['nom']} : pas de seasonal programming dans le CSV Hallmark")
                continue
            plan.compteurs["hallmark"] += 1
            ajouter(film, Path(regles.dossier_hallmark) / sous_dossier if regles.dossier_hallmark else sous_dossier)
        elif regles.mode_hallmark:  # mode Hallmark : les autres films ne sont pas concernés
            plan.compteurs["hors_hallmark"] += 1
            if regles.non_hallmark:
                ajouter(film, Path(regles.non_hallmark))
        else:
            cible, raison, ambigu = _dossier_normal(film, regles, choix)
            if ambigu:
                plan.ambigus.append(ambigu)
            if cible is None:
                plan.compteurs[raison] += 1
            else:
                ajouter(film, cible)
    return plan


# --------------------------------------------------------------------------
# Statistiques et suggestions (aide à la configuration)
# --------------------------------------------------------------------------

def statistiques(lignes: list[dict], regles: Regles | None = None) -> dict:
    """Studios, genres et paires de genres de l'inventaire, avec leur nombre de films (+ grands classiques)."""
    studios, genres, paires, classiques, total = Counter(), Counter(), Counter(), 0, 0
    for film in filter(est_film_a_traiter, lignes):
        if not film.get("imdb_id", "").strip():
            continue
        total += 1
        studios.update(separer_studios(film.get("studio", ""))[0])
        noms = sorted(set(separer_genres(film.get("genres", ""))), key=genre_canonique)
        genres.update(noms)
        paires.update(combinations(noms, 2))
        classiques += bool(regles and regles.est_classique(film))
    return {"films": total, "studios": studios, "genres": genres, "paires": paires, "classiques": classiques}


def suggestions_genres(stats: dict, min_films: int) -> list[tuple[str, int]]:
    """Genres seuls et paires de genres concernant au moins min_films films : [(règle « A + B », nombre)]."""
    seuls = [(genre, n) for genre, n in stats["genres"].items() if n >= min_films]
    paires = [(" + ".join(paire), n) for paire, n in stats["paires"].items() if n >= min_films]
    return sorted(seuls + paires, key=lambda t: (-t[1], t[0]))
