#!/usr/bin/env python3
"""Étape 6 (facultative) : range les films (non Hallmark) dans  <Studio>/<Movies>/<Catégorie>/.

Exemple : Disney/Movies/Animation/Le Roi Lion - The Lion King (1994) [fr+en].mkv

À lancer après trouver_imdb_id.py (il faut les colonnes imdb_id, genres et studio).

Tout se règle dans un fichier de configuration (classement_studios.json, à côté du CSV d'inventaire) :
    - "studios"    : les groupes de studios voulus. Exemple : "Disney": ["Disney", "Pixar", "Marvel Studios"]
                     regroupe sous « Disney » tous les films dont un studio contient l'un de ces noms
                     (mots entiers, sans tenir compte des accents ni des majuscules). Le nom du groupe
                     compte aussi. L'ordre des groupes est l'ordre de priorité. Un film dont le studio
                     n'est dans aucun groupe reste en place (sauf si vous donnez un dossier à
                     "dossier_autres_studios").
    - "categories" : les catégories voulues, chacune avec les genres IMDb qu'elle regroupe, par exemple
                     "Action & Adventure": ["Action", "Adventure"]. Genres en anglais ou en français.
                     Un film dont aucun genre n'est dans une catégorie va dans "categorie_par_defaut".
    - "priorite_categories" : "ordre_des_categories" (la première catégorie de la liste qui convient
                     l'emporte) ou "premier_genre_du_film" (le premier genre du film qui appartient à
                     une catégorie décide).
    - "dossier_films" / "dossier_series" : nom du niveau « type » (Movies / Series). Un fichier avec
                     un numéro d'épisode (S01E04) va dans "dossier_series". Vide = niveau supprimé.
    - "structure"  : ordre des niveaux, par défaut ["studio", "type", "categorie"].
    - "inclure_distributeurs" : accepter un studio qui n'est que distributeur (marqué « (distrib.) »).

Les films Hallmark ne sont pas touchés : ceux déjà classés par classer_hallmark.py (colonne
dossier_cible remplie) et, avec --hallmark, tous ceux du CSV Hallmark.

Trois commandes :
    modele   écrit un fichier de configuration d'exemple à modifier
    lister   montre les studios et les genres de VOTRE inventaire, et où chacun serait rangé
    classer  range les films (aperçu par défaut, --appliquer pour déplacer)

Seuls les films dont le statut_imdb est « automatique » ou « vérifié » sont déplacés. Quand il
déplace, le script met à jour l'inventaire (colonnes chemin_complet, dossier, studio_groupe, categorie
et dossier_studio) et écrit un historique horodaté (historique_classement_studios_<date>.csv) que
annuler_historique.py sait annuler.

Exemples :
    python classer_studios.py modele classement_studios.json
    python classer_studios.py lister films.csv
    python classer_studios.py classer films.csv --racine "/chemin/mes_films" --hallmark hallmark_final.csv
    python classer_studios.py classer films.csv --racine "/chemin/mes_films" --hallmark hallmark_final.csv --appliquer
"""

import argparse
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from commun import (
    GENRES_FR, dans_corbeille, ecrire_csv, est_video, extraire_imdb_id, lire_csv, nettoyer_nom, normaliser,
    statut_utilisable, supprimer_dossiers_vides,
)
from studios import SUFFIXE_DISTRIBUTEUR

NOM_CONFIG = "classement_studios.json"
COLONNES_STUDIO = ["studio_groupe", "categorie", "dossier_studio"]
COLONNES_INVENTAIRE_REQUISES = ["type", "nom", "chemin_complet", "dossier", "imdb_id", "statut_imdb", "genres", "studio"]
NIVEAUX = ("studio", "type", "categorie")
PRIORITES = ("ordre_des_categories", "premier_genre_du_film")

CONFIG_MODELE = {
    "_aide": [
        "Fichier de configuration de classer_studios.py (les clés qui commencent par _ sont ignorées).",
        "studios : 'Nom du dossier': ['mot ou nom de studio', ...]. Un film est rangé dans le premier groupe (de haut en bas) "
        "dont l'un des noms apparaît (mots entiers) dans l'un de ses studios. Le nom du groupe compte aussi.",
        "categories : 'Nom du dossier': ['genre IMDb', ...]. Genres en anglais (Action, Adventure, Animation, Comedy, Crime, "
        "Documentary, Drama, Family, Fantasy, History, Horror, Music, Musical, Mystery, Romance, Sci-Fi, Thriller, War, Western...) "
        "ou en français.",
        "Lancez 'python classer_studios.py lister films.csv' pour voir les studios et les genres de votre inventaire.",
    ],
    "dossier_films": "Movies",
    "dossier_series": "Series",
    "structure": ["studio", "type", "categorie"],
    "priorite_categories": "ordre_des_categories",
    "categorie_par_defaut": "Autres",
    "inclure_distributeurs": True,
    "dossier_autres_studios": "",
    "dossier_studio_inconnu": "",
    "studios": {
        "Disney": ["Disney", "Pixar", "Marvel Studios", "Lucasfilm", "Touchstone Pictures", "20th Century Studios"],
        "DreamWorks": ["DreamWorks"],
        "Warner Bros": ["Warner Bros", "New Line Cinema", "DC Films"],
        "Universal": ["Universal Pictures", "Illumination", "Focus Features"],
        "Paramount": ["Paramount"],
        "Sony": ["Sony Pictures", "Columbia Pictures", "TriStar Pictures"],
        "Netflix": ["Netflix"],
    },
    "categories": {
        "Animation": ["Animation"],
        "Action": ["Action"],
        "Adventure": ["Adventure"],
        "Family": ["Family"],
        "Comedy": ["Comedy"],
        "Fantasy": ["Fantasy"],
        "Sci-Fi": ["Sci-Fi"],
        "Romance": ["Romance"],
        "Drama": ["Drama", "Biography", "History"],
        "Thriller": ["Thriller", "Crime", "Mystery"],
        "Horror": ["Horror"],
        "Musical": ["Music", "Musical"],
        "Documentary": ["Documentary"],
    },
}

# Nom de genre (anglais ou français, sans accents) -> forme canonique, pour comparer sans se soucier de la langue.
_CANONIQUE = {normaliser(en): normaliser(en) for en in GENRES_FR}
_CANONIQUE.update({normaliser(fr): normaliser(en) for en, fr in GENRES_FR.items()})
_CANONIQUE["crime"] = "crime"


def genre_canonique(genre: str) -> str:
    texte = normaliser(genre)
    return _CANONIQUE.get(texte, texte)


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def ecrire_modele(chemin: Path, ecraser: bool = False) -> None:
    if chemin.exists() and not ecraser:
        sys.exit(f"Erreur : {chemin} existe déjà (ajoutez --ecraser pour le remplacer).")
    chemin.write_text(json.dumps(CONFIG_MODELE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _liste_de_textes(valeur, endroit: str) -> list[str]:
    if isinstance(valeur, str):
        valeur = [valeur]
    if not isinstance(valeur, list) or not all(isinstance(v, str) for v in valeur):
        sys.exit(f"Erreur de configuration : {endroit} doit être une liste de textes.")
    return [v.strip() for v in valeur if v.strip()]


def valider_config(brut) -> dict:
    """Vérifie la configuration lue et retourne une version prête à l'emploi."""
    if not isinstance(brut, dict):
        sys.exit("Erreur de configuration : le fichier doit contenir un objet JSON { ... }.")
    config = {**{k: v for k, v in CONFIG_MODELE.items() if not k.startswith("_")}, **{k: v for k, v in brut.items() if not k.startswith("_")}}

    for cle in ("dossier_films", "dossier_series", "categorie_par_defaut", "dossier_autres_studios", "dossier_studio_inconnu"):
        if not isinstance(config[cle], str):
            sys.exit(f"Erreur de configuration : « {cle} » doit être un texte.")
    if not isinstance(config["inclure_distributeurs"], bool):
        sys.exit("Erreur de configuration : « inclure_distributeurs » doit valoir true ou false.")
    if config["priorite_categories"] not in PRIORITES:
        sys.exit(f"Erreur de configuration : « priorite_categories » doit valoir {' ou '.join(PRIORITES)}.")
    structure = config["structure"]
    if (
        not isinstance(structure, list) or not structure or len(set(structure)) != len(structure)
        or any(niveau not in NIVEAUX for niveau in structure) or "studio" not in structure
    ):
        sys.exit(f"Erreur de configuration : « structure » est une liste, sans doublon, de {', '.join(NIVEAUX)} (« studio » obligatoire).")

    for cle in ("studios", "categories"):
        if not isinstance(config[cle], dict) or not config[cle]:
            sys.exit(f"Erreur de configuration : « {cle} » doit contenir au moins une entrée.")

    studios, deja_vu = [], {}
    for nom, alias in config["studios"].items():
        dossier = nettoyer_nom(nom)
        if not dossier:
            sys.exit(f"Erreur de configuration : nom de groupe de studios invalide : « {nom} ».")
        normalises = {normaliser(a) for a in _liste_de_textes(alias, f"studios / {nom}")} | {normaliser(nom)}
        normalises.discard("")
        for a in normalises:
            if a in deja_vu and deja_vu[a] != dossier:
                print(f"Avertissement : « {a} » est dans les groupes « {deja_vu[a]} » et « {dossier} » (le premier l'emporte).", file=sys.stderr)
            deja_vu.setdefault(a, dossier)
        studios.append((dossier, normalises))

    categories, genre_vers_categorie = [], {}
    for nom, genres in config["categories"].items():
        dossier = nettoyer_nom(nom)
        if not dossier:
            sys.exit(f"Erreur de configuration : nom de catégorie invalide : « {nom} ».")
        canoniques = {genre_canonique(g) for g in _liste_de_textes(genres, f"categories / {nom}")}
        for g in canoniques:
            if g in genre_vers_categorie and genre_vers_categorie[g] != dossier:
                print(f"Avertissement : le genre « {g} » est dans les catégories « {genre_vers_categorie[g]} » et « {dossier} ».", file=sys.stderr)
            genre_vers_categorie.setdefault(g, dossier)
        categories.append((dossier, canoniques))

    return {
        "studios": studios, "categories": categories, "structure": structure,
        "priorite": config["priorite_categories"], "inclure_distributeurs": config["inclure_distributeurs"],
        "dossier_films": nettoyer_nom(config["dossier_films"]), "dossier_series": nettoyer_nom(config["dossier_series"]),
        "categorie_par_defaut": nettoyer_nom(config["categorie_par_defaut"]),
        "dossier_autres_studios": nettoyer_nom(config["dossier_autres_studios"]),
        "dossier_studio_inconnu": nettoyer_nom(config["dossier_studio_inconnu"]),
    }


def charger_config(chemin: Path) -> dict:
    try:
        brut = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except OSError as erreur:
        sys.exit(f"Erreur : impossible de lire {chemin} ({erreur}).")
    except ValueError as erreur:
        sys.exit(f"Erreur : {chemin} n'est pas un JSON valide ({erreur}).\nUne virgule oubliée ou en trop, ou un guillemet manquant, est la cause habituelle.")
    return valider_config(brut)


# --------------------------------------------------------------------------
# Règles de classement
# --------------------------------------------------------------------------

def separer_studios(texte: str) -> tuple[list[str], bool]:
    """"Pixar, Walt Disney Pictures" -> (["Pixar", "Walt Disney Pictures"], False). Le suffixe (distrib.) est retiré et signalé."""
    texte = (texte or "").strip()
    distributeur = texte.endswith(SUFFIXE_DISTRIBUTEUR.strip())
    if distributeur:
        texte = texte[: -len(SUFFIXE_DISTRIBUTEUR.strip())]
    return [s.strip() for s in texte.split(",") if s.strip()], distributeur


def groupe_du_film(studios: list[str], config: dict) -> str | None:
    """Premier groupe de la configuration dont un nom figure (mots entiers) dans l'un des studios du film."""
    noms = [f" {normaliser(s)} " for s in studios]
    for dossier, alias in config["studios"]:
        if any(f" {a} " in nom for a in alias for nom in noms):
            return dossier
    return None


def categorie_du_film(genres: str, config: dict) -> str:
    """Catégorie (dossier) d'un film d'après ses genres, selon la priorité choisie."""
    genres_film = [genre_canonique(g) for g in genres.split(",") if g.strip()]
    if config["priorite"] == "premier_genre_du_film":
        for genre in genres_film:
            for dossier, canoniques in config["categories"]:
                if genre in canoniques:
                    return dossier
    else:
        for dossier, canoniques in config["categories"]:
            if any(genre in canoniques for genre in genres_film):
                return dossier
    return config["categorie_par_defaut"]


def dossier_cible(film: dict, config: dict) -> tuple[Path | None, str, str, str]:
    """Retourne (sous-dossier relatif à la racine ou None, raison si None, groupe, catégorie).

    raison : "sans_studio", "studio_non_liste" ou "distributeur_exclu" (vide si le film est rangé).
    """
    studios, distributeur = separer_studios(film.get("studio", ""))
    if not studios:
        dossier_studio, groupe = config["dossier_studio_inconnu"], ""
        if not dossier_studio:
            return None, "sans_studio", "", ""
    elif distributeur and not config["inclure_distributeurs"]:
        return None, "distributeur_exclu", "", ""
    else:
        groupe = groupe_du_film(studios, config) or ""
        dossier_studio = groupe or config["dossier_autres_studios"]
        if not dossier_studio:
            return None, "studio_non_liste", "", ""

    categorie = categorie_du_film(film.get("genres", ""), config)
    niveaux = {
        "studio": dossier_studio,
        "type": config["dossier_series"] if film.get("episode") else config["dossier_films"],
        "categorie": categorie,
    }
    parties = [niveaux[n] for n in config["structure"] if niveaux[n]]
    return Path(*parties), "", groupe or dossier_studio, categorie


# --------------------------------------------------------------------------
# Commandes
# --------------------------------------------------------------------------

def lire_inventaire(chemin: Path) -> tuple[list[str], list[dict]]:
    if not chemin.is_file():
        sys.exit(f"Erreur : fichier introuvable : {chemin}")
    colonnes, lignes = lire_csv(chemin)
    manquantes = [c for c in COLONNES_INVENTAIRE_REQUISES if c not in colonnes]
    if manquantes:
        sys.exit(
            f"Erreur : colonnes absentes : {', '.join(manquantes)}.\n"
            "Lancez d'abord inventaire_films.py puis trouver_imdb_id.py (étape 2 : elle ajoute genres et studio)."
        )
    return colonnes, lignes


def films_de_inventaire(lignes: list[dict]):
    for film in lignes:
        if film["type"] == "fichier" and est_video(Path(film["nom"])) and not dans_corbeille(film["chemin_complet"]):
            yield film


def commande_lister(args: argparse.Namespace) -> None:
    _, lignes = lire_inventaire(args.inventaire)
    config_chemin = args.config or args.inventaire.with_name(NOM_CONFIG)
    config = charger_config(config_chemin) if config_chemin.is_file() else None
    print(f"Configuration : {config_chemin} ({'lue' if config else 'absente : créez-la avec la commande « modele »'})\n")

    films = [f for f in films_de_inventaire(lignes) if f["imdb_id"].strip()]
    studios, genres, sans_studio, sans_genre = Counter(), Counter(), 0, 0
    for film in films:
        liste, _ = separer_studios(film["studio"])
        sans_studio += not liste
        studios.update(liste)
        liste_genres = [g.strip() for g in film["genres"].split(",") if g.strip()]
        sans_genre += not liste_genres
        genres.update(liste_genres)

    print(f"Studios de votre inventaire ({len(films)} films avec IMDb ID) :")
    for nom, nombre in studios.most_common():
        groupe = (groupe_du_film([nom], config) if config else None) or ""
        print(f"  {nombre:4d}  {nom}" + (f"   -> {groupe}" if groupe else ""))
    print(f"  {sans_studio:4d}  (film sans studio connu)\n")

    print("Genres de votre inventaire :")
    for nom, nombre in genres.most_common():
        dossier = ""
        if config:
            dossier = next((d for d, canoniques in config["categories"] if genre_canonique(nom) in canoniques), "")
        print(f"  {nombre:4d}  {nom}" + (f"   -> {dossier}" if dossier else ""))
    print(f"  {sans_genre:4d}  (film sans genre connu)")


def commande_classer(args: argparse.Namespace) -> None:
    config_chemin = args.config or args.inventaire.with_name(NOM_CONFIG)
    if not config_chemin.is_file():
        sys.exit(
            f"Erreur : configuration introuvable : {config_chemin}\n"
            f"Créez-la avec :  python classer_studios.py modele \"{config_chemin}\""
        )
    config = charger_config(config_chemin)
    if args.racine.exists() and not args.racine.is_dir():
        sys.exit(f"Erreur : '{args.racine}' n'est pas un dossier valide.")

    ids_hallmark: set[str] = set()
    if args.hallmark:
        if not args.hallmark.is_file():
            sys.exit(f"Erreur : fichier introuvable : {args.hallmark}")
        from classer_hallmark import charger_hallmark  # import tardif : inutile sans --hallmark
        ids_hallmark = set(charger_hallmark(args.hallmark)[0])
        print(f"{len(ids_hallmark)} films dans le CSV Hallmark (ils ne seront pas touchés).")

    colonnes, lignes = lire_inventaire(args.inventaire)
    for colonne in COLONNES_STUDIO:  # ajoutées en mémoire ; écrites seulement avec --appliquer
        if colonne not in colonnes:
            colonnes.append(colonne)
            for ligne in lignes:
                ligne[colonne] = ""

    plan = []  # (ligne d'inventaire, ancien chemin, nouveau chemin, libellé)
    nouveaux_chemins: set[Path] = set()
    ignores: list[str] = []
    compteurs = Counter()

    for film in films_de_inventaire(lignes):
        if film.get("emplacement_origine"):  # en cours de tri par gerer_doublons.py
            compteurs["en_tri"] += 1
            continue
        if not statut_utilisable(film["statut_imdb"]):
            compteurs["en_attente"] += 1
            continue
        if film.get("dossier_cible", "").strip() or extraire_imdb_id(film["imdb_id"]) in ids_hallmark:
            compteurs["hallmark"] += 1
            continue

        chemin = Path(film["chemin_complet"])
        cible, raison, groupe, categorie = dossier_cible(film, config)
        if cible is None:
            compteurs[raison] += 1
            continue
        film[COLONNES_STUDIO[0]], film[COLONNES_STUDIO[1]], film[COLONNES_STUDIO[2]] = groupe, categorie, cible.as_posix()

        nouveau = args.racine / cible / chemin.name
        if not chemin.is_file():
            ignores.append(f"{chemin.name} : fichier introuvable")
        elif nouveau.resolve() == chemin.resolve():
            compteurs["deja_bien_places"] += 1
        elif nouveau in nouveaux_chemins or nouveau.exists():
            ignores.append(f"{chemin.name} : existe déjà dans '{cible.as_posix()}'")
        else:
            nouveaux_chemins.add(nouveau)
            plan.append((film, chemin, nouveau, cible.as_posix()))

    for _, ancien, _, libelle in plan:
        print(f"{ancien.name}\n  -> {libelle}/")
    if ignores:
        print(f"\n{len(ignores)} film(s) ignoré(s) :", file=sys.stderr)
        for message in ignores:
            print(f"  - {message}", file=sys.stderr)

    print("\nRésumé :")
    for dossier, nombre in sorted(Counter(libelle for *_, libelle in plan).items()):
        print(f"  {nombre:4d}  {dossier}")
    print(f"\n{len(plan)} film(s) à déplacer, {compteurs['deja_bien_places']} déjà bien rangé(s).")
    explications = {
        "studio_non_liste": "film(s) dont le studio n'est dans aucun groupe (laissés en place)",
        "sans_studio": "film(s) sans studio connu (laissés en place)",
        "distributeur_exclu": "film(s) dont le studio n'est que distributeur (laissés en place)",
        "hallmark": "film(s) Hallmark (non concernés)",
        "en_attente": "film(s) ignoré(s) car pas encore vérifiés (statut_imdb « à vérifier »)",
        "en_tri": "film(s) ignoré(s) car en cours de tri des doublons (voir gerer_doublons.py remettre)",
    }
    for cle, texte in explications.items():
        if compteurs[cle]:
            print(f"{compteurs[cle]} {texte}.")

    proteges = [args.racine]
    if args.supprimer_dossiers_vides:
        a_supprimer = supprimer_dossiers_vides(
            {ancien.parent for _, ancien, _, _ in plan}, proteges=proteges, limite=args.bibliotheque,
            appliquer=False, retires=[ancien for _, ancien, _, _ in plan],
        )
        print(f"{len(a_supprimer)} dossier(s) deviendraient vides et seraient supprimés.")
    if not args.appliquer:
        print("\nAperçu uniquement : relancez avec --appliquer pour déplacer.")
        return

    historique, sources = [], set()
    for film, ancien, nouveau, _ in plan:
        try:
            nouveau.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(ancien), str(nouveau))
        except OSError as erreur:
            print(f"Échec : {ancien.name} ({erreur})", file=sys.stderr)
            continue
        film["chemin_complet"], film["dossier"] = str(nouveau), str(nouveau.parent)
        historique.append({"ancien_chemin": str(ancien), "nouveau_chemin": str(nouveau)})
        sources.add(ancien.parent)

    ecrire_csv(args.inventaire, colonnes, lignes)
    print(f"{len(historique)} film(s) déplacé(s). Inventaire mis à jour : {args.inventaire}")
    if historique:  # rien déplacé = rien à annuler : pas d'historique vide
        chemin_historique = args.historique or Path(f"historique_classement_studios_{datetime.now():%Y%m%d_%H%M%S}.csv")
        ecrire_csv(chemin_historique, ["ancien_chemin", "nouveau_chemin"], historique)
        print(f"Historique : {chemin_historique}")
    if args.supprimer_dossiers_vides:
        supprimes = supprimer_dossiers_vides(sources, proteges=proteges, limite=args.bibliotheque)
        print(f"{len(supprimes)} dossier(s) vide(s) supprimé(s).")
        for dossier in supprimes:
            print(f"  - {dossier}")


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(description="Range les films non Hallmark dans Studio/Movies/Catégorie.")
    sous = parseur.add_subparsers(dest="commande", required=True)

    modele = sous.add_parser("modele", help="écrit un fichier de configuration d'exemple")
    modele.add_argument("sortie", type=Path, nargs="?", default=Path(NOM_CONFIG))
    modele.add_argument("--ecraser", action="store_true", help="remplace le fichier s'il existe déjà")

    for nom, aide in (("lister", "montre les studios et genres de l'inventaire"), ("classer", "range les films")):
        commande = sous.add_parser(nom, help=aide)
        commande.add_argument("inventaire", type=Path, help="CSV complété par trouver_imdb_id.py")
        commande.add_argument("--config", type=Path, default=None, help=f"fichier de configuration (défaut : {NOM_CONFIG} à côté du CSV)")
        if nom == "classer":
            commande.add_argument("--racine", type=Path, required=True, help="dossier de destination (créé au besoin)")
            commande.add_argument("--hallmark", type=Path, default=None, help="CSV Hallmark (avec imdb_id) : ses films ne sont pas touchés")
            commande.add_argument("--supprimer-dossiers-vides", action="store_true", help="supprime les dossiers d'origine devenus vides")
            commande.add_argument("--bibliotheque", type=Path, default=None, help="limite du nettoyage des dossiers vides")
            commande.add_argument("--appliquer", action="store_true", help="déplace réellement (sans : aperçu)")
            commande.add_argument("--historique", type=Path, default=None, help="CSV d'historique (défaut : historique_classement_studios_<date>.csv)")
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()
    if args.commande == "modele":
        ecrire_modele(args.sortie, args.ecraser)
        print(f"Configuration d'exemple écrite : {args.sortie}\nModifiez-la (studios, catégories...) puis lancez « lister » ou « classer ».")
    elif args.commande == "lister":
        commande_lister(args)
    else:
        commande_classer(args)


if __name__ == "__main__":
    main()
