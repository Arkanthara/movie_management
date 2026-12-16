#!/usr/bin/env python3
"""Étape 2 : ajoute à chaque film de l'inventaire son IMDb ID, ses titres et son année.

Le script complète le CSV créé par inventaire_films.py avec les colonnes :
    imdb_id, statut_imdb, titre_fr, titre_en, annee, genres, studio
    (+ imdb_id_precedent, raison, autres_candidats : colonnes d'aide au contrôle)

Genres : lus dans title.basics (« Comédie, Romance »), donc entièrement en local.
Studio de production : IMDb ne le fournit pas ; il est demandé à Wikidata (Internet requis, une
seule fois par film : les réponses sont gardées dans cache_studios.json à côté du CSV). Pour saisir
ou corriger un studio à la main (ou travailler hors ligne), créez à côté du CSV un fichier
studios_locaux.csv avec les colonnes imdb_id;studio : il est prioritaire. --sans-studio désactive
cette recherche.

La colonne statut_imdb vaut :
    - "automatique" : un seul film correspond, l'ID est considéré comme sûr ;
    - "à vérifier"  : le script hésite. imdb_id contient sa meilleure proposition
                      (ou reste vide s'il n'a rien trouvé) ;
    - "vérifié"     : l'ID a été contrôlé ou corrigé à la main.

Contrôle manuel (dans le CSV, avec Excel par exemple) :
    - pour corriger : modifiez la colonne imdb_id (un ID ou une URL IMDb) ;
    - pour confirmer la proposition telle quelle : écrivez "ok" dans statut_imdb.
    Puis relancez la même commande : le script prend en compte vos corrections et
    met à jour les titres. Il ne refait jamais la recherche pour un film déjà traité
    (pour en refaire une : videz imdb_id et statut_imdb de sa ligne).

Noms de fichiers reconnus : en plus des noms propres ("Inception (2010).mkv"), le script
sait ignorer le "bruit" ajouté par les sites de replay et YouTube, par exemple
    "Coup de Cœur en Campagne _ TF1+.mp4"
    "COUP DE FOUDRE AU RESTAURANT # Film complet en Français HD # ROMANCE.mp4"
Tout ce qui suit un séparateur " _ ", " # " ou " | " est ignoré. Un épisode de série
("Le cœur a ses raisons - S01 E04 - Le choix du silence _ TF1+.mp4") est cherché parmi les
séries : l'ID proposé est celui de la SÉRIE, toujours "à vérifier", et le numéro
d'épisode (S01E04) est conservé dans la colonne "episode".

Titre noyé dans du bruit : si la recherche stricte ne trouve rien ("Inception_blabla_h34..lkjf.mp4"),
le script teste toutes les suites de mots du nom (les plus longues d'abord) et propose le film
dont le titre y figure. Ces propositions sont toujours "à vérifier" : un titre trouvé dans une
partie du nom peut être un film différent ("Mission Impossible 4" contient "Mission Impossible").

Recherche de secours facultative : elle peut être désactivée avec --sans-recherche-dans-nom
(plus rapide : les films dont la recherche stricte échoue restent alors « à vérifier » sans proposition).

Films dont la recherche a échoué : après une amélioration du script ou un changement de nom
de fichier, l'option --reessayer relance la recherche des films restés "à vérifier" sans
que vous y ayez touché.

Datasets IMDb nécessaires (à télécharger depuis https://datasets.imdbws.com/,
sans les décompresser) et à placer dans un même dossier :
    - title.basics.tsv.gz   (titres, années, types)
    - title.akas.tsv.gz     (titres alternatifs : français, anglais, etc.)
    - title.ratings.tsv.gz  (nombre de votes, sert à départager les homonymes)

Comptez quelques minutes de traitement (title.akas est volumineux) et
plusieurs centaines de Mo de mémoire.

Exemple :
    python trouver_imdb_id.py films.csv --imdb-dir ./imdb
"""

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from commun import (
    GENRES_FR, dans_corbeille, ecrire_csv, est_video, extraire_imdb_id, lire_csv, lire_tsv, normaliser,
)
from studios import NOM_CACHE, NOM_LOCAUX, rechercher_studios

# Types IMDb cherchés : les films (cas général) et les séries (pour les fichiers d'épisodes).
TYPES_FILMS = {"movie", "tvMovie"}
TYPES_SERIES = {"tvSeries", "tvMiniSeries"}

# Écart d'année toléré entre le nom du fichier et IMDb (les dates de sortie varient selon les pays).
ANNEE_TOLERANCE = 1

# Régions IMDb utilisées pour trouver le titre français et le titre anglais (par ordre de préférence).
REGIONS_FRANCAIS = ["FR", "CA", "BE", "CH"]
REGIONS_ANGLAIS = ["US", "GB"]

# Recherche d'un titre à l'intérieur du nom de fichier (secours quand la recherche stricte échoue).
MAX_MOTS_NOM = 20       # seuls les 20 premiers mots du nom sont examinés (le titre est en général au début)
MAX_MOTS_TITRE = 8      # longueur maximale d'un titre cherché, en mots
MIN_LETTRES_MOT_SEUL = 4  # un titre d'un seul mot doit faire au moins 4 lettres ("Inception" oui, "It" non)
# Mots qui, seuls, ne forment pas un titre (vocabulaire des sites de replay / YouTube).
MOTS_BRUIT = {
    "film", "complet", "francais", "en", "hd", "full", "movie", "tf1", "replay", "romance",
    "vf", "vostfr", "episode", "partie", "saison",
}

STATUT_AUTO = "automatique"
STATUT_A_VERIFIER = "à vérifier"
STATUT_VERIFIE = "vérifié"
# Ce que l'on peut écrire dans statut_imdb pour confirmer une proposition (comparé sans accents ni casse).
MOTS_VALIDATION = {"ok", "oui", "verifie", "valide"}

COLONNES_IMDB = [
    "imdb_id", "statut_imdb", "titre_fr", "titre_en", "annee",
    "imdb_id_precedent", "raison", "autres_candidats", "episode", "genres", "studio",
]

# Mettre TRADUIRE_GENRES = False pour garder les noms anglais d'IMDb (table GENRES_FR dans commun.py).
TRADUIRE_GENRES = True

# Repère le début des mentions techniques dans un nom de fichier (qualité, codec, source...).
RE_MOTS_TECHNIQUES = re.compile(
    r"\b(?:\d{3,4}p|4k|uhd|blu-?ray|brrip|bdrip|web-?rip|web-?dl|dvdrip|hdtv|hdrip|hd"
    r"|[xh] ?26[45]|hevc|xvid|remux|multi|vostfr|truefrench|subfrench"
    r"|film complet|t[ée]l[ée]film|en fran[cç]ais|full movie|tf1\+?|6play)(?!\w)",
    re.IGNORECASE,
)
# Séparateur entre le titre et le "bruit" ajouté par les sites de replay / YouTube :
# " _ TF1+", " # Film complet en Français HD", " | M6", " #romance".
# Les "_" collés aux mots (L_Apprenti_Sorcier) ne sont pas concernés.
RE_SEPARATEUR_SITE = re.compile(r"\s+[_#|]+(?:\s+|$)|\s+#\w+")
# Numéro d'épisode : "S01 E04", "S01E04", "1x04".
RE_EPISODE = re.compile(r"\bS(\d{1,2})[\s._-]*E(\d{1,3})\b|\b(\d{1,2})x(\d{2})\b", re.IGNORECASE)
RE_ANNEE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
RE_CROCHETS = re.compile(r"\[[^\]]*\]")  # ex. [fr+en]
RE_SEPARATEUR_TITRES = re.compile(r"\s+-\s+")  # " - " entre deux titres
CARACTERES_DECORATIFS = " ()[]-"


# --------------------------------------------------------------------------
# Analyse des noms de fichiers
# --------------------------------------------------------------------------

class NomAnalyse(NamedTuple):
    """Résultat de l'analyse d'un nom de fichier."""
    titres: list[str]   # titres à essayer, dans l'ordre
    annee: int | None
    episode: str        # "S01E04" si le fichier est un épisode de série, sinon ""


def analyser_nom(nom_fichier: str) -> NomAnalyse:
    """Extrait les titres possibles, l'année probable et l'éventuel numéro d'épisode d'un nom de fichier.

    "Inception.2010.1080p.BluRay.x264-GRP.mkv"          -> titres ["Inception"], année 2010
    "Coup de Cœur en Campagne _ TF1+.mp4"               -> titres ["Coup de Cœur en Campagne"]
    "Romance par Accident # Film complet.mp4"           -> titres ["Romance par Accident"]
    "Le cœur a ses raisons - S01 E04 - Le choix _ TF1+" -> titres ["Le cœur a ses raisons"], épisode "S01E04"

    Format "titre français - titre anglais - programme TV (année) [langues]" :
    on retourne le titre complet, puis le titre français et le titre anglais
    (les deux premiers morceaux séparés par " - "). Le 3e morceau (nom du
    programme TV) est ignoré.
    """
    nom = Path(nom_fichier).stem
    # Tout ce qui suit " _ ", " # " ou " | " est du bruit de site (TF1+, "Film complet"...).
    texte = RE_SEPARATEUR_SITE.split(nom, maxsplit=1)[0].strip() or nom
    texte = re.sub(r"[._]", " ", texte)

    # Épisode de série : le titre cherché est celui qui précède le numéro d'épisode.
    episode = ""
    marque = RE_EPISODE.search(texte)
    if marque and texte[: marque.start()].strip(CARACTERES_DECORATIFS):
        saison = marque.group(1) or marque.group(3)
        numero = marque.group(2) or marque.group(4)
        episode = f"S{int(saison):02d}E{int(numero):02d}"
        texte = texte[: marque.start()]

    annee = None
    annees = list(RE_ANNEE.finditer(texte))
    # On prend la dernière année, sauf si elle constitue tout le titre (ex. "1917.mkv").
    if annees and texte[: annees[-1].start()].strip(CARACTERES_DECORATIFS):
        annee = int(annees[-1].group())
        texte = texte[: annees[-1].start()]

    mots_techniques = RE_MOTS_TECHNIQUES.search(texte)
    if mots_techniques and texte[: mots_techniques.start()].strip(CARACTERES_DECORATIFS):
        texte = texte[: mots_techniques.start()]

    titre_complet = RE_CROCHETS.sub(" ", texte).strip(CARACTERES_DECORATIFS)
    morceaux = [m.strip(CARACTERES_DECORATIFS) for m in RE_SEPARATEUR_TITRES.split(titre_complet)]

    titres = [titre_complet]
    if len(morceaux) > 1:
        titres += morceaux[:2]
    return NomAnalyse([titre for titre in titres if titre], annee, episode)


def ngrammes_du_nom(nom_fichier: str) -> list[str]:
    """Toutes les suites de mots du nom de fichier, de la plus longue à la plus courte.

    "Inception_blabla_h34..lkjf.mp4" -> ["inception blabla h34 lkjf", ..., "inception", ...]
    À longueur égale, la suite la plus proche du début passe en premier. Un titre d'un seul
    mot n'est accepté qu'en tête de nom (sinon "love" ou "home" au milieu d'un nom ferait
    trouver n'importe quoi).
    """
    mots = normaliser(Path(nom_fichier).stem).split()[:MAX_MOTS_NOM]
    suites = []
    for debut in range(len(mots)):
        for longueur in range(1, min(MAX_MOTS_TITRE, len(mots) - debut) + 1):
            suite = mots[debut:debut + longueur]
            if all(mot in MOTS_BRUIT for mot in suite):
                continue
            if longueur == 1 and (debut > 0 or len(suite[0]) < MIN_LETTRES_MOT_SEUL):
                continue
            suites.append((longueur, debut, " ".join(suite)))
    suites.sort(key=lambda suite: (-suite[0], suite[1]))
    return [texte for _, _, texte in suites]


# --------------------------------------------------------------------------
# Datasets IMDb
# --------------------------------------------------------------------------

def charger_index(dossier: Path, titres_recherches: set[str]):
    """Charge ce qui est utile des datasets IMDb pour chercher des films par titre.

    Retourne :
        infos : {imdb_id: (titre, année, type)} pour tous les films et séries IMDb
        index : {titre normalisé: {imdb_id, ...}}, limité aux titres recherchés
        votes : {imdb_id: nombre de votes}, limité aux candidats
    """
    infos: dict[str, tuple[str, int | None, str]] = {}
    index: dict[str, set[str]] = defaultdict(set)

    print("Lecture de title.basics...")
    for ligne in lire_tsv(dossier / "title.basics.tsv.gz"):
        if ligne["titleType"] not in TYPES_FILMS | TYPES_SERIES:
            continue
        imdb_id = ligne["tconst"]
        annee = int(ligne["startYear"]) if ligne["startYear"].isdigit() else None
        infos[imdb_id] = (ligne["primaryTitle"], annee, ligne["titleType"])
        for titre in (ligne["primaryTitle"], ligne["originalTitle"]):
            titre_normalise = normaliser(titre)
            if titre_normalise in titres_recherches:
                index[titre_normalise].add(imdb_id)

    print("Lecture de title.akas (titres alternatifs, c'est la partie la plus longue)...")
    for ligne in lire_tsv(dossier / "title.akas.tsv.gz"):
        if ligne["titleId"] in infos:
            titre_normalise = normaliser(ligne["title"])
            if titre_normalise in titres_recherches:
                index[titre_normalise].add(ligne["titleId"])

    print("Lecture de title.ratings...")
    candidats = set().union(*index.values()) if index else set()
    votes = {
        ligne["tconst"]: int(ligne["numVotes"])
        for ligne in lire_tsv(dossier / "title.ratings.tsv.gz")
        if ligne["tconst"] in candidats
    }
    return infos, index, votes


def formater_genres(genres_imdb: str) -> str:
    """"Comedy,Romance" (title.basics) -> "Comédie, Romance". "\\N" (inconnu) -> ""."""
    genres = [g for g in genres_imdb.split(",") if g and g != "\\N"]
    if TRADUIRE_GENRES:
        genres = [GENRES_FR.get(g, g) for g in genres]
    return ", ".join(genres)


def charger_titres(dossier: Path, ids: set[str]) -> dict[str, dict]:
    """Retourne {imdb_id: {"primaire", "annee", "fr", "en", "genres"}} pour les IDs demandés.

    "fr" et "en" valent None si IMDb n'a pas de titre pour cette langue.
    """
    films = {}

    print("Lecture des titres (title.basics)...")
    for ligne in lire_tsv(dossier / "title.basics.tsv.gz"):
        if ligne["tconst"] in ids:
            films[ligne["tconst"]] = {
                "primaire": ligne["primaryTitle"],
                "annee": ligne["startYear"] if ligne["startYear"].isdigit() else "",
                "fr": None,
                "en": None,
                "genres": formater_genres(ligne["genres"]),
            }

    print("Lecture des titres français et anglais (title.akas)...")
    meilleurs = {}  # (imdb_id, "fr" ou "en") -> (score, titre)
    for ligne in lire_tsv(dossier / "title.akas.tsv.gz"):
        imdb_id = ligne["titleId"]
        if imdb_id not in films:
            continue

        region = ligne["region"]
        if region in REGIONS_FRANCAIS and (region == "FR" or ligne["language"] == "fr"):
            langue, regions = "fr", REGIONS_FRANCAIS
        elif region in REGIONS_ANGLAIS:
            langue, regions = "en", REGIONS_ANGLAIS
        else:
            continue

        # Score le plus bas = meilleur : région préférée, puis titre d'affichage IMDb, puis ordre.
        score = (regions.index(region), "imdbDisplay" not in ligne["types"], int(ligne["ordering"]))
        cle = (imdb_id, langue)
        if cle not in meilleurs or score < meilleurs[cle][0]:
            meilleurs[cle] = (score, ligne["title"])

    for (imdb_id, langue), (_, titre) in meilleurs.items():
        films[imdb_id][langue] = titre
    return films


# --------------------------------------------------------------------------
# Recherche de l'IMDb ID
# --------------------------------------------------------------------------

def chercher_titre(titre, annee, index, infos, votes, types):
    """Cherche un titre dans IMDb, parmi les types donnés (TYPES_FILMS ou TYPES_SERIES).

    Retourne (id proposé ou None, est_sûr, raison si pas sûr, candidats classés par votes).
    """
    def classer(ids):
        return sorted(ids, key=lambda i: votes.get(i, 0), reverse=True)

    candidats = {i for i in index.get(normaliser(titre), set()) if infos[i][2] in types}
    if not candidats:
        return None, False, "aucun titre correspondant dans IMDb", []

    if annee:
        retenus = {i for i in candidats if infos[i][1] == annee}
        if not retenus:
            retenus = {
                i for i in candidats
                if infos[i][1] and abs(infos[i][1] - annee) <= ANNEE_TOLERANCE
            }
        if not retenus:
            classes = classer(candidats)
            return classes[0], False, "titre trouvé mais avec une autre année", classes
    else:
        retenus = candidats

    classes = classer(retenus)
    if len(classes) == 1:
        return classes[0], True, "", classes
    return classes[0], False, "plusieurs films possibles (proposition = le plus voté)", classes


def chercher_film(titres, annee, index, infos, votes, types):
    """Essaie tous les titres du nom de fichier et combine les résultats.

    Même valeur de retour que chercher_titre. Le résultat est sûr si un seul
    film est identifié de façon sûre par l'ensemble des titres.
    """
    resultats = [chercher_titre(titre, annee, index, infos, votes, types) for titre in titres]
    resultats = [resultat for resultat in resultats if resultat[0]]
    if not resultats:
        return None, False, "aucun titre correspondant dans IMDb", []

    ids_surs = {resultat[0] for resultat in resultats if resultat[1]}
    if len(ids_surs) == 1:
        return next(iter(ids_surs)), True, "", list(ids_surs)
    if len(ids_surs) > 1:
        classes = sorted(ids_surs, key=lambda i: votes.get(i, 0), reverse=True)
        return classes[0], False, "les titres du nom de fichier désignent des films différents", classes
    return resultats[0]


def chercher_dans_le_nom(suites, annee, index, infos, votes, types):
    """Secours : essaie chaque suite de mots du nom, la plus longue d'abord.

    Retourne (id proposé, explication, candidats) ou (None, "", []) si rien ne correspond.
    """
    for suite in suites:
        proposition, _, raison, classes = chercher_titre(suite, annee, index, infos, votes, types)
        if proposition:
            explication = f"titre « {suite} » retrouvé dans le nom du fichier (le reste du nom est ignoré)"
            return proposition, explication + (f" ; {raison}" if raison else ""), classes
    return None, "", []


def decrire(imdb_id, infos):
    titre, annee, _ = infos[imdb_id]
    return f"{imdb_id} ({titre}, {annee or '?'})"


# --------------------------------------------------------------------------
# Traitement de l'inventaire
# --------------------------------------------------------------------------

def marquer_verifie(film: dict, imdb_id: str) -> None:
    film.update(
        imdb_id=imdb_id, imdb_id_precedent=imdb_id, statut_imdb=STATUT_VERIFIE,
        raison="", autres_candidats="",
    )


def prendre_en_compte_saisies(film: dict) -> bool:
    """Détecte les corrections ou confirmations faites à la main dans le CSV.

    Retourne True si l'ID a changé (les titres sont alors à actualiser).
    """
    texte = film["imdb_id"].strip()
    imdb_id = extraire_imdb_id(texte)
    if texte and not imdb_id:
        print(f"Avertissement : IMDb ID invalide pour {film['nom']} : '{texte}'", file=sys.stderr)
        return False
    if not imdb_id:
        return False

    if imdb_id != film["imdb_id_precedent"]:  # ID saisi ou corrigé à la main
        marquer_verifie(film, imdb_id)
        return True
    film["imdb_id"] = imdb_id
    if normaliser(film["statut_imdb"]) in MOTS_VALIDATION:  # proposition confirmée telle quelle
        marquer_verifie(film, imdb_id)
    return False


def rechercher_ids(films: list[dict], dossier: Path, recherche_dans_nom: bool = True) -> None:
    """Cherche l'IMDb ID des films donnés et remplit imdb_id, statut_imdb et les colonnes d'aide.

    recherche_dans_nom=False désactive la recherche de secours (titre noyé dans le nom).
    """
    analyses = {film["nom"]: analyser_nom(film["nom"]) for film in films}
    suites = {
        nom: [] if (analyse.episode or not recherche_dans_nom) else ngrammes_du_nom(nom)
        for nom, analyse in analyses.items()
    }
    titres_recherches = (
        {normaliser(titre) for analyse in analyses.values() for titre in analyse.titres}
        | {suite for liste in suites.values() for suite in liste}
    )
    infos, index, votes = charger_index(dossier, titres_recherches)

    for film in films:
        analyse = analyses[film["nom"]]
        types = TYPES_SERIES if analyse.episode else TYPES_FILMS
        proposition, sur, raison, classes = chercher_film(
            analyse.titres, analyse.annee, index, infos, votes, types
        )
        if not proposition and not analyse.episode and recherche_dans_nom:  # secours : le titre est-il noyé dans le nom ?
            trouve, explication, candidats = chercher_dans_le_nom(
                suites[film["nom"]], analyse.annee, index, infos, votes, types
            )
            if trouve:
                proposition, sur, raison, classes = trouve, False, explication, candidats
        if analyse.episode:  # l'ID d'une série ne désigne pas un épisode : toujours à confirmer
            sur = False
            raison = (
                f"épisode {analyse.episode} : l'ID proposé est celui de la série" if proposition
                else f"épisode {analyse.episode} : aucune série correspondante dans IMDb"
            )
        film.update(
            imdb_id=proposition or "",
            imdb_id_precedent=proposition or "",
            statut_imdb=STATUT_AUTO if sur else STATUT_A_VERIFIER,
            raison=raison,
            autres_candidats="" if sur else " | ".join(decrire(i, infos) for i in classes[1:4]),
            episode=analyse.episode,
        )


def remplir_titres(films: list[dict], dossier: Path) -> None:
    """Remplit titre_fr, titre_en et annee des films donnés d'après leur imdb_id."""
    titres = charger_titres(dossier, {film["imdb_id"] for film in films})
    for film in films:
        infos = titres.get(film["imdb_id"])
        if infos is None:
            print(f"Avertissement : {film['imdb_id']} absent des datasets IMDb ({film['nom']})", file=sys.stderr)
            film.update(titre_fr="", titre_en="", annee="", genres="")
            continue
        film.update(
            titre_fr=infos["fr"] or "", titre_en=infos["en"] or infos["primaire"],
            annee=infos["annee"], genres=infos["genres"],
        )


def remplir_genres(films: list[dict], dossier: Path) -> None:
    """Remplit seulement la colonne genres (lecture de title.basics uniquement : rapide).

    Sert à compléter un inventaire créé avant l'ajout de cette colonne, sans toucher aux titres.
    """
    ids = {film["imdb_id"] for film in films}
    genres = {}
    print("Lecture des genres (title.basics)...")
    for ligne in lire_tsv(dossier / "title.basics.tsv.gz"):
        if ligne["tconst"] in ids:
            genres[ligne["tconst"]] = formater_genres(ligne["genres"])
    for film in films:
        film["genres"] = genres.get(film["imdb_id"], "")


def remplir_studios(films: list[dict], inventaire: Path, refaire_vides: bool = False) -> None:
    """Remplit la colonne studio des films qui ont un IMDb ID (Wikidata + cache + fichier local)."""
    ids = {extraire_imdb_id(film["imdb_id"]) for film in films} - {""}
    if not ids:
        return
    studios = rechercher_studios(
        ids, inventaire.with_name(NOM_CACHE), inventaire.with_name(NOM_LOCAUX), refaire_vides
    )
    for film in films:
        imdb_id = extraire_imdb_id(film["imdb_id"])
        if imdb_id in studios:  # absent = Wikidata injoignable : on laisse la case telle quelle
            film["studio"] = studios[imdb_id]


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description="Ajoute l'IMDb ID, les titres français/anglais et l'année aux films de l'inventaire CSV."
    )
    parseur.add_argument("inventaire", type=Path, help="CSV créé par inventaire_films.py (modifié sur place)")
    parseur.add_argument(
        "--imdb-dir", type=Path, default=Path("."),
        help="Dossier contenant les fichiers title.*.tsv.gz (défaut : dossier courant)",
    )
    parseur.add_argument(
        "--reessayer", action="store_true",
        help='Relance la recherche des films restés "à vérifier" sans que vous y ayez touché',
    )
    parseur.add_argument(
        "--sans-recherche-dans-nom", action="store_true",
        help="Désactive la recherche de secours (titre retrouvé à l'intérieur du nom de fichier) : plus rapide",
    )
    parseur.add_argument(
        "--sans-studio", action="store_true",
        help="Ne cherche pas le studio de production (aucun accès Internet)",
    )
    parseur.add_argument(
        "--refaire-studios", action="store_true",
        help="Redemande à Wikidata les films pour lesquels aucun studio n'avait été trouvé",
    )
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()

    if not args.inventaire.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.inventaire}")
    for nom in ("title.basics", "title.akas", "title.ratings"):
        if not (args.imdb_dir / f"{nom}.tsv.gz").is_file():
            sys.exit(f"Erreur : {nom}.tsv.gz introuvable dans {args.imdb_dir}")

    colonnes, lignes = lire_csv(args.inventaire)
    for colonne in ("type", "nom", "chemin_complet"):
        if colonne not in colonnes:
            sys.exit(f"Erreur : colonne '{colonne}' absente. Ce CSV vient-il de inventaire_films.py ?")
    colonne_genres_nouvelle = "genres" not in colonnes
    for colonne in COLONNES_IMDB:  # première exécution : on ajoute les colonnes manquantes
        if colonne not in colonnes:
            colonnes.append(colonne)
            for ligne in lignes:
                ligne[colonne] = ""

    films = [
        l for l in lignes
        if l["type"] == "fichier" and est_video(Path(l["nom"])) and not dans_corbeille(l["chemin_complet"])
    ]
    print(f"{len(films)} films dans l'inventaire.")

    # 1. Corrections et confirmations faites à la main.
    a_actualiser = {id(film) for film in films if prendre_en_compte_saisies(film)}
    nb_corriges = len(a_actualiser)

    # 2. Recherche de l'ID des films jamais traités.
    a_chercher = [
        f for f in films
        if (not f["imdb_id"].strip() and not f["statut_imdb"].strip())  # jamais traité
        or (args.reessayer and f["statut_imdb"] == STATUT_A_VERIFIER    # resté tel que le script l'a laissé
            and f["imdb_id"].strip() == f["imdb_id_precedent"])
    ]
    if a_chercher:
        print(f"{len(a_chercher)} films à identifier.")
        rechercher_ids(a_chercher, args.imdb_dir, recherche_dans_nom=not args.sans_recherche_dans_nom)
        a_actualiser |= {id(film) for film in a_chercher if film["imdb_id"]}

    # 3. Titres et année pour tout film qui a un ID mais pas (ou plus) de titres à jour.
    a_remplir = [
        f for f in films
        if f["imdb_id"] and (id(f) in a_actualiser or not (f["titre_fr"] or f["titre_en"] or f["annee"]))
    ]
    if a_remplir:
        remplir_titres(a_remplir, args.imdb_dir)

    # 4. Genres des films déjà traités avant l'ajout de la colonne (titres inchangés).
    deja_remplis = {id(f) for f in a_remplir}
    sans_genres = [f for f in films if f["imdb_id"] and not f["genres"] and id(f) not in deja_remplis]
    if sans_genres and colonne_genres_nouvelle:
        remplir_genres(sans_genres, args.imdb_dir)

    # 5. Studios de production (Wikidata). Un ID changé à la main rend l'ancien studio caduc.
    if not args.sans_studio:
        for film in films:
            if id(film) in a_actualiser:
                film["studio"] = ""
        remplir_studios(
            [f for f in films if f["imdb_id"] and (not f["studio"] or args.refaire_studios)],
            args.inventaire, refaire_vides=args.refaire_studios,
        )

    ecrire_csv(args.inventaire, colonnes, lignes)

    nb_a_verifier = sum(1 for f in films if f["statut_imdb"] == STATUT_A_VERIFIER)
    print(f"\nInventaire mis à jour : {args.inventaire}")
    print(f"  - {len(a_chercher)} film(s) recherché(s), {nb_corriges} correction(s) manuelle(s) prise(s) en compte")
    print(f"  - {nb_a_verifier} film(s) « {STATUT_A_VERIFIER} »")
    print(f"  - {sum(1 for f in films if f['genres'])} film(s) avec genre(s)", end="")
    print("" if args.sans_studio else f", {sum(1 for f in films if f['studio'])} avec studio")
    if nb_a_verifier:
        print(
            "Pour chacun : corrigez imdb_id, ou écrivez « ok » dans statut_imdb pour confirmer la\n"
            "proposition. Puis relancez cette même commande."
        )


if __name__ == "__main__":
    main()
