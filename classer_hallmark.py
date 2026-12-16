#!/usr/bin/env python3
"""Étape 5 (facultative) : range les films Hallmark dans des sous-dossiers selon leur "seasonal programming".

À lancer après trouver_imdb_id.py (il faut les IMDb ID), avant ou après renommer_films.py.

Le script croise les IMDb ID de l'inventaire avec le CSV Hallmark (colonnes
imdb_id, series et seasonal_programming), puis range chaque film dans un
sous-dossier de --racine :

    - film isolé  -> <racine>/<seasonal programming>/film
                     ex. Countdown to Christmas/, Summer Nights/, Winter/
    - film de série (quelle que soit la taille de la série)
                  -> <racine>/Série/<nom de la série>/film
                     ex. Série/Garage Sale Mysteries/, Série/Sherlock Holmes/

Petites séries : avec --suivre-programmation "Nom de la série" (option répétable), les films
de cette série sont rangés selon leur seasonal programming, comme des films isolés, au lieu
d'aller dans Série/<nom>/. Utile pour les séries de 2 à 5 films. Si un film n'a pas de
seasonal programming, il reste dans Série/<nom>/.

Destinations : --racine est le dossier où sont créés les sous-dossiers Hallmark (en général la
bibliothèque, mais ce peut être un autre dossier ou un autre disque). Avec --dossier-non-hallmark,
les films absents du CSV Hallmark sont déplacés dans ce dossier (sinon ils restent en place).
Avec --supprimer-dossiers-vides, les dossiers d'origine devenus vides sont supprimés (en remontant,
sans jamais toucher à --bibliotheque, ni aux dossiers de destination). Les corbeilles ($RECYCLE.BIN,
.Trash...) ne sont jamais touchées.

Seuls les films dont le statut_imdb est "automatique" ou "vérifié" sont déplacés.
Les films absents du CSV Hallmark restent où ils sont.

Par sécurité, le script ne fait qu'un APERÇU par défaut : rien n'est déplacé
tant que --appliquer n'est pas indiqué. Quand il déplace, il met à jour
l'inventaire (colonnes chemin_complet et dossier, plus seasonal_programming,
serie et dossier_cible) et garde un historique (ancien -> nouveau chemin) dans
un CSV horodaté. Les anciens dossiers devenus vides ne sont pas supprimés.

Le CSV Hallmark doit contenir une colonne imdb_id : si votre CSV n'en a pas
encore, générez-la d'abord avec enrichir_hallmark_v3.py.

Exemples :
    python classer_hallmark.py films.csv --hallmark hallmark_final.csv --racine "/chemin/mes_films"
    python classer_hallmark.py films.csv --hallmark hallmark_final.csv --racine "/chemin/mes_films" --appliquer
"""

import argparse
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from commun import (
    dans_corbeille, ecrire_csv, est_video, extraire_imdb_id, lire_csv, nettoyer_nom, normaliser,
    statut_utilisable, supprimer_dossiers_vides,
)

DOSSIER_SERIES = "Série"  # dossier des séries : Série/<nom de la série>/ (modifiable ici)

COLONNES_HALLMARK = ["seasonal_programming", "serie", "dossier_cible"]
COLONNES_INVENTAIRE_REQUISES = ["type", "nom", "chemin_complet", "dossier", "imdb_id", "statut_imdb"]


def charger_hallmark(chemin: Path) -> tuple[dict[str, dict], set[str]]:
    """Lit le CSV Hallmark.

    Retourne ({imdb_id: {programmation, serie}}, ids en conflit).
    Un ID présent plusieurs fois avec des valeurs différentes est un conflit : le
    premier est gardé.
    """
    colonnes, lignes = lire_csv(chemin)
    if "imdb_id" not in colonnes:
        sys.exit(
            f"Erreur : {chemin} n'a pas de colonne imdb_id.\n"
            "Générez-la d'abord avec enrichir_hallmark_v3.py (voir le README)."
        )
    for colonne in ("series", "seasonal_programming"):
        if colonne not in colonnes:
            sys.exit(f"Erreur : colonne '{colonne}' absente de {chemin}")

    films, conflits = {}, set()
    for ligne in lignes:
        imdb_id = extraire_imdb_id(ligne["imdb_id"])
        if not imdb_id:
            continue
        infos = {
            "programmation": ligne["seasonal_programming"].strip(),
            "serie": ligne["series"].strip(),
        }
        if imdb_id in films and films[imdb_id] != infos:
            conflits.add(imdb_id)
        films.setdefault(imdb_id, infos)
    return films, conflits


def charger_series(chemin: Path) -> dict[str, dict]:
    """Séries du CSV Hallmark : {nom: {"films": nombre de lignes, "programmations": Counter}}.

    Sert à repérer les petites séries (utilisé aussi par l'interface graphique).
    """
    colonnes, lignes = lire_csv(chemin)
    series: dict[str, dict] = {}
    for ligne in lignes:
        nom = ligne.get("series", "").strip()
        if not nom:
            continue
        infos = series.setdefault(nom, {"films": 0, "programmations": Counter()})
        infos["films"] += 1
        programmation = ligne.get("seasonal_programming", "").strip()
        if programmation:
            infos["programmations"][programmation] += 1
    return series


def dossier_cible(infos: dict, series_programmation: frozenset = frozenset()) -> Path | None:
    """Sous-dossier (relatif à la racine) où ranger un film, ou None si on ne sait pas.

    series_programmation : noms de séries (normalisés) à ranger selon leur seasonal programming.
    """
    dossier_serie = None
    if infos["serie"]:
        nom_serie = nettoyer_nom(infos["serie"])
        dossier_serie = Path(nettoyer_nom(DOSSIER_SERIES)) / nom_serie if nom_serie else None
        if normaliser(infos["serie"]) not in series_programmation or not infos["programmation"]:
            return dossier_serie

    nom = nettoyer_nom(infos["programmation"])
    return Path(nom) if nom else dossier_serie


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description="Range les films Hallmark dans des sous-dossiers selon leur seasonal programming et leur série."
    )
    parseur.add_argument("inventaire", type=Path, help="CSV complété par trouver_imdb_id.py (modifié sur place)")
    parseur.add_argument("--hallmark", type=Path, required=True, help="CSV Hallmark avec la colonne imdb_id")
    parseur.add_argument(
        "--racine", type=Path, required=True,
        help="Dossier de destination des films Hallmark (créé s'il n'existe pas)",
    )
    parseur.add_argument(
        "--dossier-non-hallmark", type=Path, default=None,
        help="Déplace les films absents du CSV Hallmark dans ce dossier (défaut : ils restent en place)",
    )
    parseur.add_argument(
        "--suivre-programmation", action="append", default=[], metavar="SÉRIE",
        help="Nom d'une (petite) série à ranger selon son seasonal programming et non dans Série/ (répétable)",
    )
    parseur.add_argument(
        "--supprimer-dossiers-vides", action="store_true",
        help="Supprime les dossiers d'origine devenus vides après le déplacement",
    )
    parseur.add_argument(
        "--bibliotheque", type=Path, default=None,
        help="Dossier de la bibliothèque : limite du nettoyage des dossiers vides (jamais supprimé ni dépassé)",
    )
    parseur.add_argument(
        "--appliquer", action="store_true",
        help="Déplace réellement les fichiers (sans cette option : aperçu uniquement)",
    )
    parseur.add_argument(
        "--historique", type=Path, default=None,
        help="CSV d'historique des déplacements (défaut : historique_classement_<date>.csv)",
    )
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()

    if not args.inventaire.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.inventaire}")
    if not args.hallmark.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.hallmark}")
    for dossier in (args.racine, args.dossier_non_hallmark):
        if dossier is not None and dossier.exists() and not dossier.is_dir():
            sys.exit(f"Erreur : '{dossier}' n'est pas un dossier valide.")

    series_programmation = frozenset(normaliser(nom) for nom in args.suivre_programmation)
    if series_programmation:
        connues = {normaliser(nom) for nom in charger_series(args.hallmark)}
        inconnues = [nom for nom in args.suivre_programmation if normaliser(nom) not in connues]
        print(f"{len(series_programmation)} série(s) rangée(s) selon leur seasonal programming : {', '.join(args.suivre_programmation)}")
        if inconnues:
            print(f"Avertissement : série(s) absente(s) du CSV Hallmark : {', '.join(inconnues)}", file=sys.stderr)

    hallmark, conflits = charger_hallmark(args.hallmark)
    print(f"{len(hallmark)} films avec un IMDb ID dans le CSV Hallmark.")
    if conflits:
        print(
            f"Avertissement : {len(conflits)} IMDb ID apparaissent plusieurs fois avec des valeurs "
            f"différentes dans le CSV Hallmark (le premier est gardé) : {', '.join(sorted(conflits)[:5])}",
            file=sys.stderr,
        )

    colonnes, lignes = lire_csv(args.inventaire)
    manquantes = [colonne for colonne in COLONNES_INVENTAIRE_REQUISES if colonne not in colonnes]
    if manquantes:
        sys.exit(
            f"Erreur : colonnes absentes : {', '.join(manquantes)}.\n"
            "Lancez d'abord inventaire_films.py puis trouver_imdb_id.py."
        )
    for colonne in COLONNES_HALLMARK:  # ajoutées en mémoire ; écrites seulement avec --appliquer
        if colonne not in colonnes:
            colonnes.append(colonne)
            for ligne in lignes:
                ligne[colonne] = ""

    plan = []  # liste de (ligne d'inventaire, ancien chemin, nouveau chemin, libellé du dossier)
    nouveaux_chemins = set()
    deja_bien_places = hors_hallmark = en_attente = en_tri = 0
    ignores = []

    def planifier(film: dict, chemin: Path, nouveau: Path, libelle: str) -> bool:
        """Ajoute le déplacement au plan s'il est possible ; sinon note pourquoi (ou compte « déjà bien rangé »)."""
        nonlocal deja_bien_places
        if not chemin.is_file():
            ignores.append(f"{chemin.name} : fichier introuvable")
            return False
        if nouveau.resolve() == chemin.resolve():
            deja_bien_places += 1
            return False
        if nouveau in nouveaux_chemins or nouveau.exists():
            ignores.append(f"{chemin.name} : existe déjà dans '{libelle}'")
            return False
        nouveaux_chemins.add(nouveau)
        plan.append((film, chemin, nouveau, libelle))
        return True

    for film in lignes:
        if film["type"] != "fichier" or not est_video(Path(film["nom"])) or dans_corbeille(film["chemin_complet"]):
            continue
        if film.get("emplacement_origine"):  # en cours de tri par gerer_doublons.py : on n'y touche pas
            en_tri += 1
            continue
        if not statut_utilisable(film["statut_imdb"]):
            en_attente += 1
            continue

        chemin = Path(film["chemin_complet"])
        infos = hallmark.get(extraire_imdb_id(film["imdb_id"]))
        if infos is None:
            hors_hallmark += 1
            if args.dossier_non_hallmark is not None:
                planifier(film, chemin, args.dossier_non_hallmark / chemin.name, f"(non Hallmark) {args.dossier_non_hallmark.name}")
            continue

        cible = dossier_cible(infos, series_programmation)
        film["seasonal_programming"] = infos["programmation"]
        film["serie"] = infos["serie"]
        film["dossier_cible"] = cible.as_posix() if cible else ""
        if cible is None:
            ignores.append(f"{chemin.name} : pas de seasonal programming dans le CSV Hallmark")
            continue
        planifier(film, chemin, args.racine / cible / chemin.name, cible.as_posix())

    for _, ancien, nouveau, libelle in plan:
        print(f"{ancien.name}\n  -> {libelle}/")

    if ignores:
        print(f"\n{len(ignores)} film(s) ignoré(s) :", file=sys.stderr)
        for message in ignores:
            print(f"  - {message}", file=sys.stderr)

    print("\nRésumé :")
    for dossier, nombre in Counter(libelle for *_, libelle in plan).most_common():
        print(f"  {nombre:4d}  {dossier}")
    print(f"\n{len(plan)} film(s) à déplacer, {deja_bien_places} déjà bien rangé(s).")
    if args.dossier_non_hallmark is None:
        print(f"{hors_hallmark} film(s) absent(s) du CSV Hallmark (laissés en place).")
    else:
        print(f"{hors_hallmark} film(s) absent(s) du CSV Hallmark (déplacés vers {args.dossier_non_hallmark}).")
    if en_attente:
        print(f"{en_attente} film(s) ignoré(s) car pas encore vérifiés (statut_imdb « à vérifier »).")
    if en_tri:
        print(f"{en_tri} film(s) ignoré(s) car en cours de tri des doublons (voir gerer_doublons.py remettre).")
    proteges = [dossier for dossier in (args.racine, args.dossier_non_hallmark) if dossier is not None]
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

    ecrire_csv(args.inventaire, colonnes, lignes)  # l'inventaire reflète les nouveaux emplacements
    chemin_historique = args.historique or Path(
        f"historique_classement_{datetime.now():%Y%m%d_%H%M%S}.csv"
    )
    ecrire_csv(chemin_historique, ["ancien_chemin", "nouveau_chemin"], historique)
    print(f"{len(historique)} film(s) déplacé(s). Inventaire mis à jour : {args.inventaire}")
    print(f"Historique : {chemin_historique}")
    if args.supprimer_dossiers_vides:
        supprimes = supprimer_dossiers_vides(sources, proteges=proteges, limite=args.bibliotheque)
        print(f"{len(supprimes)} dossier(s) vide(s) supprimé(s).")
        for dossier in supprimes:
            print(f"  - {dossier}")


if __name__ == "__main__":
    main()
