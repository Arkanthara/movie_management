"""Tout ce qui touche aux datasets IMDb : téléchargement, lecture, recherche d'un film par son titre.

Ce fichier n'est pas à lancer : il est utilisé par trouver_imdb_id.py (inventaire ET CSV Hallmark)
et par telecharger_imdb.py.

Seuls 3 des 7 fichiers de https://datasets.imdbws.com/ sont nécessaires :
    title.basics   titres, années, genres, types
    title.akas     titres alternatifs (français, anglais...)
    title.ratings  note et nombre de votes (départage les homonymes, repère les grands classiques)
Les autres (name.basics, title.crew, title.episode, title.principals) ne servent à rien ici.
"""

import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from commun import GENRES_FR, lire_tsv, normaliser

URL_DATASETS = "https://datasets.imdbws.com/"
FICHIERS = {
    "title.basics": "titres, années, genres",
    "title.akas": "titres français et anglais",
    "title.ratings": "notes et nombre de votes",
}

# Types IMDb cherchés, par « étages » : on essaie le premier étage, puis le suivant s'il n'a rien donné.
# Les films d'abord ; les sorties vidéo (ex. suites Disney) et les émissions spéciales en secours.
TYPES_FILMS = [{"movie", "tvMovie"}, {"video", "tvSpecial"}]
TYPES_SERIES = [{"tvSeries", "tvMiniSeries"}]

ANNEE_TOLERANCE = 1  # écart d'année toléré (les dates de sortie varient selon les pays)
REGIONS_FRANCAIS = ["FR", "CA", "BE", "CH"]  # par ordre de préférence
REGIONS_ANGLAIS = ["US", "GB"]
TRADUIRE_GENRES = True  # False = garder les noms anglais d'IMDb (table GENRES_FR dans commun.py)

RAISON_AUCUN = "aucun titre correspondant dans IMDb"
RAISON_AUTRE_ANNEE = "titre trouvé mais avec une autre année"


# --------------------------------------------------------------------------
# Téléchargement
# --------------------------------------------------------------------------

class TelechargementImpossible(Exception):
    """Internet est coupé, ou le site d'IMDb ne répond pas."""


def etat_fichiers(dossier: Path) -> dict[str, tuple[float, float] | None]:
    """{nom: (âge en jours, taille en Mo)} pour chaque dataset nécessaire, ou None s'il est absent."""
    etat = {}
    for nom in FICHIERS:
        fichier = dossier / f"{nom}.tsv.gz"
        etat[nom] = (
            ((time.time() - fichier.stat().st_mtime) / 86400, fichier.stat().st_size / 1_048_576)
            if fichier.is_file() else None
        )
    return etat


def _taille_distante(url: str) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as reponse:
            return int(reponse.headers.get("Content-Length") or 0)
    except (urllib.error.URLError, OSError, ValueError):
        return 0


def telecharger(dossier: Path, age_max_jours: float | None = None, forcer: bool = False, base_url: str = URL_DATASETS) -> int:
    """Télécharge les datasets manquants (ou plus vieux que age_max_jours, ou tous si forcer). Retourne leur nombre.

    Écrit des lignes « PROGRES fait/total » (en Mo) que l'interface graphique transforme en barre de progression.
    """
    dossier.mkdir(parents=True, exist_ok=True)
    etat = etat_fichiers(dossier)
    a_telecharger = [
        nom for nom, infos in etat.items()
        if forcer or infos is None or (age_max_jours is not None and infos[0] > age_max_jours)
    ]
    for nom in FICHIERS:
        if nom not in a_telecharger:
            print(f"{nom}.tsv.gz : déjà là (téléchargé il y a {etat[nom][0]:.0f} jour(s)), ignoré.")
    if not a_telecharger:
        return 0

    tailles = {nom: _taille_distante(f"{base_url}{nom}.tsv.gz") for nom in a_telecharger}
    total_mo = sum(tailles.values()) / 1_048_576
    deja_mo = 0.0
    for nom in a_telecharger:
        url, cible = f"{base_url}{nom}.tsv.gz", dossier / f"{nom}.tsv.gz"
        partiel = cible.with_name(cible.name + ".part")
        print(f"Téléchargement de {nom}.tsv.gz ({FICHIERS[nom]})...", flush=True)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bibliotheque-films"}), timeout=60) as reponse, \
                    open(partiel, "wb") as sortie:
                lus, dernier_affichage = 0, 0.0
                while bloc := reponse.read(1 << 20):
                    sortie.write(bloc)
                    lus += len(bloc)
                    if int(total_mo) and time.time() - dernier_affichage > 0.3:
                        dernier_affichage = time.time()
                        print(f"PROGRES {int(deja_mo + lus / 1_048_576)}/{int(total_mo)}", flush=True)
            if tailles[nom] and lus != tailles[nom]:
                raise TelechargementImpossible(f"{nom} : téléchargement incomplet ({lus} octets sur {tailles[nom]})")
            partiel.replace(cible)
        except (urllib.error.URLError, OSError, TimeoutError) as erreur:
            partiel.unlink(missing_ok=True)
            raise TelechargementImpossible(f"{nom} : {erreur}") from erreur
        except TelechargementImpossible:
            partiel.unlink(missing_ok=True)
            raise
        deja_mo += lus / 1_048_576
        print(f"{nom}.tsv.gz : terminé ({lus / 1_048_576:.0f} Mo).")
    return len(a_telecharger)


# --------------------------------------------------------------------------
# Lecture
# --------------------------------------------------------------------------

class Index(NamedTuple):
    infos: dict[str, tuple[str, int | None, str]]   # imdb_id -> (titre, année, type)
    titres: dict[str, set[str]]                      # titre normalisé -> {imdb_id}
    votes: dict[str, int]                            # imdb_id -> nombre de votes


def formater_genres(genres_imdb: str) -> str:
    """"Comedy,Romance" (title.basics) -> "Comédie, Romance". "\\\\N" (inconnu) -> ""."""
    genres = [g for g in genres_imdb.split(",") if g and g != "\\N"]
    if TRADUIRE_GENRES:
        genres = [GENRES_FR.get(g, g) for g in genres]
    return ", ".join(genres)


def charger_index(dossier: Path, titres_recherches: set[str]) -> Index:
    """Charge ce qui sert à chercher des films par titre (limité aux titres recherchés, pour ménager la mémoire)."""
    types_utiles = set().union(*TYPES_FILMS, *TYPES_SERIES)
    infos: dict[str, tuple[str, int | None, str]] = {}
    titres: dict[str, set[str]] = defaultdict(set)

    print("Lecture de title.basics...")
    for ligne in lire_tsv(dossier / "title.basics.tsv.gz"):
        if ligne["titleType"] not in types_utiles:
            continue
        imdb_id = ligne["tconst"]
        annee = int(ligne["startYear"]) if ligne["startYear"].isdigit() else None
        infos[imdb_id] = (ligne["primaryTitle"], annee, ligne["titleType"])
        for titre in (ligne["primaryTitle"], ligne["originalTitle"]):
            if (normalise := normaliser(titre)) in titres_recherches:
                titres[normalise].add(imdb_id)

    print("Lecture de title.akas (titres alternatifs, c'est la partie la plus longue)...")
    for ligne in lire_tsv(dossier / "title.akas.tsv.gz"):
        if ligne["titleId"] in infos and (normalise := normaliser(ligne["title"])) in titres_recherches:
            titres[normalise].add(ligne["titleId"])

    print("Lecture de title.ratings...")
    candidats = set().union(*titres.values()) if titres else set()
    votes = {
        ligne["tconst"]: int(ligne["numVotes"])
        for ligne in lire_tsv(dossier / "title.ratings.tsv.gz") if ligne["tconst"] in candidats
    }
    return Index(infos, titres, votes)


def charger_fiches(dossier: Path, ids: set[str], avec_titres: bool = True) -> dict[str, dict]:
    """{imdb_id: {primaire, annee, fr, en, genres, note, votes}} pour les IDs demandés.

    avec_titres=False saute title.akas (le plus long) : suffisant pour compléter genres, note et votes.
    "fr" et "en" valent None si IMDb n'a pas de titre pour cette langue.
    """
    fiches: dict[str, dict] = {}
    print("Lecture des titres et des genres (title.basics)...")
    for ligne in lire_tsv(dossier / "title.basics.tsv.gz"):
        if ligne["tconst"] in ids:
            fiches[ligne["tconst"]] = {
                "primaire": ligne["primaryTitle"], "annee": ligne["startYear"] if ligne["startYear"].isdigit() else "",
                "fr": None, "en": None, "genres": formater_genres(ligne["genres"]), "note": "", "votes": "",
            }

    print("Lecture des notes (title.ratings)...")
    for ligne in lire_tsv(dossier / "title.ratings.tsv.gz"):
        if ligne["tconst"] in fiches:
            fiches[ligne["tconst"]].update(note=ligne["averageRating"], votes=ligne["numVotes"])

    if avec_titres:
        print("Lecture des titres français et anglais (title.akas)...")
        meilleurs: dict[tuple[str, str], tuple[tuple, str]] = {}  # (id, "fr"/"en") -> (score, titre)
        for ligne in lire_tsv(dossier / "title.akas.tsv.gz"):
            imdb_id, region = ligne["titleId"], ligne["region"]
            if imdb_id not in fiches:
                continue
            if region in REGIONS_FRANCAIS and (region == "FR" or ligne["language"] == "fr"):
                langue, regions = "fr", REGIONS_FRANCAIS
            elif region in REGIONS_ANGLAIS:
                langue, regions = "en", REGIONS_ANGLAIS
            else:
                continue
            # Score le plus bas = meilleur : région préférée, puis titre d'affichage IMDb, puis ordre.
            score = (regions.index(region), "imdbDisplay" not in ligne["types"], int(ligne["ordering"]))
            if (imdb_id, langue) not in meilleurs or score < meilleurs[(imdb_id, langue)][0]:
                meilleurs[(imdb_id, langue)] = (score, ligne["title"])
        for (imdb_id, langue), (_, titre) in meilleurs.items():
            fiches[imdb_id][langue] = titre
    return fiches


# --------------------------------------------------------------------------
# Recherche d'un film par son titre
# --------------------------------------------------------------------------

class Resultat(NamedTuple):
    imdb_id: str | None
    sur: bool
    raison: str
    candidats: list[str]  # classés par nombre de votes décroissant


AUCUN = Resultat(None, False, RAISON_AUCUN, [])


def _par_votes(ids, idx: Index) -> list[str]:
    return sorted(ids, key=lambda i: idx.votes.get(i, 0), reverse=True)


def _chercher_dans_types(titre: str, annees: tuple[int, ...], idx: Index, types: set[str]) -> Resultat:
    candidats = {i for i in idx.titres.get(normaliser(titre), set()) if idx.infos[i][2] in types}
    if not candidats:
        return AUCUN
    if annees:
        retenus = {i for i in candidats if idx.infos[i][1] in annees}
        if not retenus:
            retenus = {
                i for i in candidats
                if idx.infos[i][1] and min(abs(idx.infos[i][1] - a) for a in annees) <= ANNEE_TOLERANCE
            }
        if not retenus:
            classes = _par_votes(candidats, idx)
            return Resultat(classes[0], False, RAISON_AUTRE_ANNEE, classes)
    else:
        retenus = candidats
    classes = _par_votes(retenus, idx)
    if len(classes) == 1:
        return Resultat(classes[0], True, "", classes)
    return Resultat(classes[0], False, "plusieurs films possibles (proposition = le plus voté)", classes)


def chercher_titre(titre: str, annees: tuple[int, ...], idx: Index, etages: list[set[str]]) -> Resultat:
    """Cherche un titre, étage de types par étage. Un étage qui ne donne qu'« une autre année » cède la place au suivant."""
    repli = AUCUN
    for types in etages:
        resultat = _chercher_dans_types(titre, annees, idx, types)
        if resultat.imdb_id and resultat.raison != RAISON_AUTRE_ANNEE:
            return resultat
        if repli.imdb_id is None:
            repli = resultat
    return repli


def chercher_film(titres: list[str], annees: tuple[int, ...], idx: Index, etages: list[set[str]]) -> Resultat:
    """Essaie tous les titres d'un film et combine les résultats (sûr si un seul film est identifié sûrement)."""
    resultats = [r for r in (chercher_titre(t, annees, idx, etages) for t in titres) if r.imdb_id]
    if not resultats:
        return AUCUN
    ids_surs = {r.imdb_id for r in resultats if r.sur}
    if len(ids_surs) == 1:
        return Resultat(next(iter(ids_surs)), True, "", list(ids_surs))
    if len(ids_surs) > 1:
        classes = _par_votes(ids_surs, idx)
        return Resultat(classes[0], False, "les titres du nom de fichier désignent des films différents", classes)
    return resultats[0]


def chercher_dans_le_nom(suites: list[str], annees: tuple[int, ...], idx: Index, etages: list[set[str]]) -> Resultat:
    """Secours : essaie chaque suite de mots d'un nom de fichier, la plus longue d'abord (toujours « pas sûr »)."""
    for suite in suites:
        resultat = chercher_titre(suite, annees, idx, etages)
        if resultat.imdb_id:
            explication = f"titre « {suite} » retrouvé dans le nom du fichier (le reste du nom est ignoré)"
            return Resultat(resultat.imdb_id, False, explication + (f" ; {resultat.raison}" if resultat.raison else ""), resultat.candidats)
    return AUCUN


def decrire(imdb_id: str, idx: Index) -> str:
    titre, annee, _ = idx.infos[imdb_id]
    return f"{imdb_id} ({titre}, {annee or '?'})"


if __name__ == "__main__":
    sys.exit("Ce fichier n'est pas à lancer : voir telecharger_imdb.py et trouver_imdb_id.py.")
