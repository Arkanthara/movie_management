#!/usr/bin/env python3
"""Étape 3 : renomme les films au format
"titre français - titre anglais (année) [langues audio] [ST sous-titres].ext".

Exemple : Le Parrain - The Godfather (1972) [fr+en] [ST fr+de].mkv
(audio en français et anglais, sous-titres en français et allemand)
Pour un épisode de série, le numéro est ajouté après l'année : Le coeur a ses raisons (2021) S01E04 [fr].mkv

Entrée : l'inventaire complété par trouver_imdb_id.py. Seuls les films dont le
statut_imdb est "automatique" ou "vérifié" sont renommés ; ceux qui sont encore
"à vérifier" sont laissés tels quels.

Les titres et l'année viennent de l'inventaire (colonnes titre_fr, titre_en,
annee), les langues audio de la colonne langues_audio et les sous-titres de la
colonne sous_titres : rien d'autre à installer. Une partie [..] est omise quand
aucune langue suivie (fr, en, de) n'est présente.

Doublons : deux films de même IMDb ID qui aboutiraient au même nom ne sont plus
ignorés. Le premier garde le nom standard, les suivants reçoivent un numéro :
    Le Parrain - The Godfather (1972) [fr+en].mkv
    Le Parrain - The Godfather (1972) [fr+en] (2).mkv
Triez-les ensuite avec gerer_doublons.py. Une fois les copies en trop supprimées,
relancer ce script retire le numéro du film restant.

Par sécurité, le script ne fait qu'un APERÇU par défaut : rien n'est renommé
tant que --appliquer n'est pas indiqué. Quand il renomme, il met à jour
l'inventaire (colonnes chemin_complet et nom) et garde un historique
(ancien chemin -> nouveau chemin) dans un CSV horodaté.

Exemples :
    python renommer_films.py films.csv
    python renommer_films.py films.csv --appliquer
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from commun import (
    chemin_libre, construire_nom, dans_corbeille, ecrire_csv, est_video, extraire_imdb_id, lire_csv,
    statut_utilisable, trouver_doublons,
)

COLONNES_REQUISES = [
    "type", "nom", "chemin_complet", "langues_audio", "sous_titres",
    "imdb_id", "statut_imdb", "titre_fr", "titre_en", "annee",
]


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description="Renomme les films en 'titre français - titre anglais (année) [langues]'."
    )
    parseur.add_argument("inventaire", type=Path, help="CSV complété par trouver_imdb_id.py (modifié sur place)")
    parseur.add_argument(
        "--appliquer", action="store_true",
        help="Renomme réellement les fichiers (sans cette option : aperçu uniquement)",
    )
    parseur.add_argument(
        "--historique", type=Path, default=None,
        help="CSV d'historique des renommages (défaut : historique_renommage_<date>.csv)",
    )
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()

    if not args.inventaire.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.inventaire}")
    colonnes, lignes = lire_csv(args.inventaire)
    manquantes = [colonne for colonne in COLONNES_REQUISES if colonne not in colonnes]
    if manquantes:
        sys.exit(
            f"Erreur : colonnes absentes : {', '.join(manquantes)}.\n"
            "Lancez d'abord inventaire_films.py puis trouver_imdb_id.py."
        )

    plan = []  # liste de (ligne d'inventaire, ancien chemin, nouveau chemin)
    nouveaux_chemins = set()
    en_attente = en_tri = nb_numerotes = 0
    ignores = []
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
        if not extraire_imdb_id(film["imdb_id"]) or not film["titre_en"]:
            ignores.append(f"{chemin.name} : pas d'IMDb ID ou de titre dans l'inventaire")
            continue
        if not chemin.is_file():
            ignores.append(f"{chemin.name} : fichier introuvable")
            continue

        nom_standard = construire_nom(film, chemin.suffix)
        # Un doublon qui aboutirait au même nom reçoit un numéro : (2), (3)...
        nouveau = chemin_libre(chemin.parent, nom_standard, actuel=chemin, reserves=nouveaux_chemins)
        if nouveau == chemin:
            continue  # déjà bien nommé
        if nouveau.name != nom_standard:
            nb_numerotes += 1

        nouveaux_chemins.add(nouveau)
        plan.append((film, chemin, nouveau))

    for _, ancien, nouveau in plan:
        print(f"{ancien.name}\n  -> {nouveau.name}")

    if ignores:
        print(f"\n{len(ignores)} film(s) ignoré(s) :", file=sys.stderr)
        for message in ignores:
            print(f"  - {message}", file=sys.stderr)
    if en_attente:
        print(f"\n{en_attente} film(s) non renommé(s) car pas encore vérifiés (statut_imdb « à vérifier »).")
    if en_tri:
        print(f"{en_tri} film(s) non renommé(s) car en cours de tri des doublons (voir gerer_doublons.py remettre).")
    if nb_numerotes:
        print(f"{nb_numerotes} film(s) en double numéroté(s) (2), (3)... pour ne pas écraser leur jumeau.")
    nb_groupes = len(trouver_doublons(lignes))
    if nb_groupes:
        print(f"{nb_groupes} film(s) existent en plusieurs exemplaires : triez-les avec gerer_doublons.py.")

    print(f"\n{len(plan)} film(s) à renommer.")
    if not args.appliquer:
        print("Aperçu uniquement : relancez avec --appliquer pour renommer.")
        return

    historique = []
    for film, ancien, nouveau in plan:
        try:
            ancien.rename(nouveau)
        except OSError as erreur:
            print(f"Échec : {ancien.name} ({erreur})", file=sys.stderr)
            continue
        film["chemin_complet"], film["nom"] = str(nouveau), nouveau.name
        historique.append({"ancien_chemin": str(ancien), "nouveau_chemin": str(nouveau)})

    ecrire_csv(args.inventaire, colonnes, lignes)  # l'inventaire reflète les nouveaux noms
    chemin_historique = args.historique or Path(
        f"historique_renommage_{datetime.now():%Y%m%d_%H%M%S}.csv"
    )
    ecrire_csv(chemin_historique, ["ancien_chemin", "nouveau_chemin"], historique)
    print(f"{len(historique)} film(s) renommé(s). Inventaire mis à jour : {args.inventaire}")
    print(f"Historique : {chemin_historique}")


if __name__ == "__main__":
    main()
