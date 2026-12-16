#!/usr/bin/env python3
"""Étape 4 (facultative) : réunit les doublons dans un dossier pour choisir lesquels garder, puis les remet à leur place.

Deux fichiers sont des doublons quand ils ont le même IMDb ID (et, pour une série, le
même numéro d'épisode). Les langues et les sous-titres ne comptent pas : un film en
[fr] et le même film en [fr+en] sont des doublons, de même qu'un film avec d'autres
sous-titres. Seuls les films dont le statut_imdb est "automatique" ou "vérifié" sont
concernés : un ID encore "à vérifier" n'est pas assez fiable pour déclarer un doublon.

Cela se fait en trois temps :

  1. rassembler : chaque film en double est placé dans un sous-dossier à son nom,
     dans <racine>/_Doublons/, avec toutes ses versions côte à côte :
         _Doublons/Le Parrain - The Godfather (1972) [tt0068646]/
             Le Parrain - The Godfather (1972) [fr] [ST fr].mkv
             Le Parrain - The Godfather (1972) [fr+en].mkv
     Un rapport doublons_a_trier.csv donne pour chaque version la taille, les langues,
     les sous-titres et l'emplacement d'origine. L'emplacement d'origine est aussi
     mémorisé dans l'inventaire (colonne emplacement_origine).

  2. Vous : ouvrez _Doublons et SUPPRIMEZ les versions dont vous ne voulez plus.
     Ne renommez ni ne déplacez rien : ce qui reste est conservé.

  3. remettre : les versions conservées retournent dans leur dossier d'origine, avec le
     nom standard (le numéro (2) d'un doublon disparaît s'il est devenu inutile).
     Les fichiers supprimés sont retirés de l'inventaire, et les dossiers de tri vides
     sont supprimés.

Tant qu'un film est en cours de tri, renommer_films.py et classer_hallmark.py le laissent
tranquille.

Par sécurité, chaque commande ne fait qu'un APERÇU par défaut : rien n'est déplacé tant
que --appliquer n'est pas indiqué.

Exemples :
    python gerer_doublons.py rassembler films.csv --racine "/chemin/mes_films"
    python gerer_doublons.py rassembler films.csv --racine "/chemin/mes_films" --appliquer
    (... vous supprimez les versions en trop dans _Doublons ...)
    python gerer_doublons.py remettre films.csv
    python gerer_doublons.py remettre films.csv --appliquer
"""

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

from commun import (
    chemin_libre, construire_nom, ecrire_csv, lire_csv, nettoyer_nom, nom_de_base,
    statut_utilisable, supprimer_dossiers_vides, trouver_doublons,
)

DOSSIER_DOUBLONS = "_Doublons"  # créé dans --racine (nom modifiable ici)
COLONNE_ORIGINE = "emplacement_origine"  # chemin d'origine d'un film en cours de tri

COLONNES_REQUISES = [
    "type", "nom", "chemin_complet", "dossier", "langues_audio", "sous_titres",
    "imdb_id", "statut_imdb", "titre_fr", "titre_en", "annee",
]
COLONNES_RAPPORT = [
    "film", "imdb_id", "fichier", "taille_mo", "langues_audio", "sous_titres",
    "dossier_origine", "chemin_origine", "emplacement_actuel",
]


def charger_inventaire(chemin: Path) -> tuple[list[str], list[dict]]:
    """Lit l'inventaire et vérifie qu'il a bien été complété par trouver_imdb_id.py."""
    if not chemin.is_file():
        sys.exit(f"Erreur : fichier introuvable : {chemin}")
    colonnes, lignes = lire_csv(chemin)
    manquantes = [colonne for colonne in COLONNES_REQUISES if colonne not in colonnes]
    if manquantes:
        sys.exit(
            f"Erreur : colonnes absentes : {', '.join(manquantes)}.\n"
            "Lancez d'abord inventaire_films.py puis trouver_imdb_id.py."
        )
    if COLONNE_ORIGINE not in colonnes:
        colonnes.append(COLONNE_ORIGINE)
        for ligne in lignes:
            ligne[COLONNE_ORIGINE] = ""
    return colonnes, lignes


def nom_dossier_groupe(film: dict, imdb_id: str) -> str:
    """Nom du sous-dossier d'un film en double : "titre fr - titre en (année) [ttXXXXXXX]"."""
    base = nettoyer_nom(nom_de_base(film))
    return f"{base} [{imdb_id}]" if base else imdb_id


def supprimer_si_vide(dossier: Path) -> None:
    if dossier.is_dir() and not any(dossier.iterdir()):
        dossier.rmdir()


# --------------------------------------------------------------------------
# Étape 1 : rassembler
# --------------------------------------------------------------------------

def rassembler(args: argparse.Namespace) -> None:
    if not args.racine.is_dir():
        sys.exit(f"Erreur : '{args.racine}' n'est pas un dossier valide.")
    colonnes, lignes = charger_inventaire(args.inventaire)

    groupes = trouver_doublons(lignes)
    if not groupes:
        print("Aucun doublon trouvé.")
        return

    plan = []  # liste de (nom du groupe, ligne d'inventaire, ancien chemin, nouveau chemin)
    ignores, reserves = [], set()
    for (imdb_id, _), films in sorted(groupes.items()):
        presents = []
        for film in films:
            chemin = Path(film["chemin_complet"])
            if chemin.is_file():
                presents.append((film, chemin))
            else:
                ignores.append(f"{chemin.name} : fichier introuvable")
        if len(presents) < 2:
            continue

        presents.sort(key=lambda p: p[1].stat().st_size, reverse=True)  # les plus gros d'abord
        dossier_groupe = args.racine / DOSSIER_DOUBLONS / nom_dossier_groupe(presents[0][0], imdb_id)
        for film, chemin in presents:
            nouveau = chemin_libre(dossier_groupe, chemin.name, reserves=reserves)
            reserves.add(nouveau)
            plan.append((dossier_groupe.name, film, chemin, nouveau))

    courant = None
    for groupe, film, ancien, _ in plan:
        if groupe != courant:
            print(f"\n{groupe}")
            courant = groupe
        taille = ancien.stat().st_size / 1_048_576
        print(f"  {ancien.name}")
        print(
            f"      {taille:,.0f} Mo | audio : {film['langues_audio'] or '?'}"
            f" | ST : {film['sous_titres'] or '-'} | depuis : {ancien.parent}"
        )

    if ignores:
        print(f"\n{len(ignores)} fichier(s) ignoré(s) :", file=sys.stderr)
        for message in ignores:
            print(f"  - {message}", file=sys.stderr)

    nb_groupes = len({groupe for groupe, *_ in plan})
    print(f"\n{nb_groupes} film(s) en double, {len(plan)} fichier(s) à rassembler dans {args.racine / DOSSIER_DOUBLONS}.")
    if args.supprimer_dossiers_vides:
        a_supprimer = supprimer_dossiers_vides(
            {ancien.parent for _, _, ancien, _ in plan}, proteges=[args.racine / DOSSIER_DOUBLONS],
            limite=args.racine, appliquer=False, retires=[ancien for _, _, ancien, _ in plan],
        )
        print(f"{len(a_supprimer)} dossier(s) deviendraient vides et seraient supprimés.")
    if not args.appliquer:
        print("Aperçu uniquement : relancez avec --appliquer pour rassembler.")
        return

    rapport = []
    for groupe, film, ancien, nouveau in plan:
        taille_mo = round(ancien.stat().st_size / 1_048_576, 1)
        try:
            nouveau.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(ancien), str(nouveau))
        except OSError as erreur:
            print(f"Échec : {ancien.name} ({erreur})", file=sys.stderr)
            continue
        rapport.append({
            "film": groupe, "imdb_id": film["imdb_id"], "fichier": nouveau.name, "taille_mo": taille_mo,
            "langues_audio": film["langues_audio"], "sous_titres": film["sous_titres"],
            "dossier_origine": str(ancien.parent), "chemin_origine": str(ancien),
            "emplacement_actuel": str(nouveau),
        })
        film[COLONNE_ORIGINE] = str(ancien)  # mémorise d'où vient le fichier
        film["chemin_complet"], film["nom"], film["dossier"] = str(nouveau), nouveau.name, str(nouveau.parent)

    ecrire_csv(args.inventaire, colonnes, lignes)
    ecrire_csv(args.rapport, COLONNES_RAPPORT, rapport)
    if args.supprimer_dossiers_vides:
        supprimes = supprimer_dossiers_vides(
            {Path(ligne["dossier_origine"]) for ligne in rapport},
            proteges=[args.racine / DOSSIER_DOUBLONS], limite=args.racine,
        )
        print(f"{len(supprimes)} dossier(s) vide(s) supprimé(s).")
    print(f"{len(rapport)} fichier(s) rassemblé(s). Inventaire mis à jour : {args.inventaire}")
    print(f"Rapport (taille, langues, emplacement d'origine) : {args.rapport}")
    print(
        f"\nÀ vous : ouvrez {args.racine / DOSSIER_DOUBLONS} et supprimez les versions dont vous ne voulez plus.\n"
        f"Puis : python gerer_doublons.py remettre {args.inventaire} --appliquer"
    )


# --------------------------------------------------------------------------
# Étape 3 : remettre
# --------------------------------------------------------------------------

def remettre(args: argparse.Namespace) -> None:
    colonnes, lignes = charger_inventaire(args.inventaire)
    en_tri = [film for film in lignes if film[COLONNE_ORIGINE]]
    if not en_tri:
        print("Aucun film en cours de tri.")
        return

    remis, supprimes, reserves = [], [], set()
    for film in en_tri:
        chemin, origine = Path(film["chemin_complet"]), Path(film[COLONNE_ORIGINE])
        if not chemin.is_file():  # supprimé par l'utilisateur pendant le tri
            supprimes.append((film, chemin))
            continue

        nom = origine.name
        if not args.sans_renommage and (film["titre_fr"] or film["titre_en"]) and statut_utilisable(film["statut_imdb"]):
            nom = construire_nom(film, chemin.suffix)  # nom standard (retire un numéro (2) devenu inutile)
        nouveau = chemin_libre(origine.parent, nom, reserves=reserves)
        reserves.add(nouveau)
        remis.append((film, chemin, nouveau))

    # Aperçu, film par film (le dossier de tri porte le nom du film).
    noms_groupes = sorted({chemin.parent.name for _, chemin, _ in remis} | {chemin.parent.name for _, chemin in supprimes})
    for groupe in noms_groupes:
        print(f"\n{groupe}")
        for _, chemin, nouveau in remis:
            if chemin.parent.name == groupe:
                suite = f"  (renommé : {nouveau.name})" if nouveau.name != chemin.name else ""
                print(f"  garde     : {chemin.name}{suite}\n              -> {nouveau.parent}")
        for _, chemin in supprimes:
            if chemin.parent.name == groupe:
                print(f"  supprimé  : {chemin.name}")
        if not any(c.parent.name == groupe for _, c, _ in remis):
            print("  ATTENTION : aucune version conservée de ce film !")

    print(f"\n{len(remis)} fichier(s) à remettre, {len(supprimes)} supprimé(s) à retirer de l'inventaire.")
    if not args.appliquer:
        print("Aperçu uniquement : relancez avec --appliquer pour remettre les fichiers.")
        return

    historique = []
    for film, chemin, nouveau in remis:
        try:
            nouveau.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(chemin), str(nouveau))
        except OSError as erreur:
            print(f"Échec : {chemin.name} ({erreur})", file=sys.stderr)
            continue
        historique.append({"action": "remis", "depuis": str(chemin), "vers": str(nouveau)})
        film["chemin_complet"], film["nom"], film["dossier"] = str(nouveau), nouveau.name, str(nouveau.parent)
        film[COLONNE_ORIGINE] = ""

    for film, chemin in supprimes:
        historique.append({"action": "supprimé", "depuis": str(chemin), "vers": ""})
    ids_supprimes = {id(film) for film, _ in supprimes}
    lignes = [ligne for ligne in lignes if id(ligne) not in ids_supprimes]

    ecrire_csv(args.inventaire, colonnes, lignes)
    chemin_historique = args.historique or Path(f"historique_doublons_{datetime.now():%Y%m%d_%H%M%S}.csv")
    ecrire_csv(chemin_historique, ["action", "depuis", "vers"], historique)

    # Nettoyage : dossiers de tri vides, puis _Doublons s'il est vide.
    for dossier in {chemin.parent for _, chemin, _ in remis} | {chemin.parent for _, chemin in supprimes}:
        supprimer_si_vide(dossier)
        if dossier.parent.name == DOSSIER_DOUBLONS:
            supprimer_si_vide(dossier.parent)

    print(f"{len(historique) - len(supprimes)} fichier(s) remis, {len(supprimes)} retiré(s) de l'inventaire.")
    print(f"Inventaire mis à jour : {args.inventaire}\nHistorique : {chemin_historique}")


# --------------------------------------------------------------------------
# Programme principal
# --------------------------------------------------------------------------

def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description="Réunit les doublons dans un dossier pour choisir lesquels garder, puis les remet à leur place."
    )
    commandes = parseur.add_subparsers(dest="commande", required=True)

    cmd_rassembler = commandes.add_parser("rassembler", help="Réunit les doublons dans le dossier de tri")
    cmd_rassembler.add_argument("inventaire", type=Path, help="CSV complété par trouver_imdb_id.py (modifié sur place)")
    cmd_rassembler.add_argument(
        "--racine", type=Path, required=True,
        help=f"Dossier dans lequel créer {DOSSIER_DOUBLONS} (en général le dossier de la bibliothèque)",
    )
    cmd_rassembler.add_argument(
        "--rapport", type=Path, default=Path("doublons_a_trier.csv"),
        help="CSV décrivant chaque version (défaut : doublons_a_trier.csv)",
    )
    cmd_rassembler.add_argument(
        "--supprimer-dossiers-vides", action="store_true",
        help="Supprime les dossiers d'origine devenus vides (jamais le dossier racine)",
    )
    cmd_rassembler.add_argument(
        "--appliquer", action="store_true",
        help="Déplace réellement les fichiers (sans cette option : aperçu uniquement)",
    )
    cmd_rassembler.set_defaults(fonction=rassembler)

    cmd_remettre = commandes.add_parser("remettre", help="Remet les versions conservées à leur place d'origine")
    cmd_remettre.add_argument("inventaire", type=Path, help="CSV d'inventaire (modifié sur place)")
    cmd_remettre.add_argument(
        "--sans-renommage", action="store_true",
        help="Remet chaque fichier sous son nom d'origine au lieu du nom standard",
    )
    cmd_remettre.add_argument(
        "--appliquer", action="store_true",
        help="Remet réellement les fichiers (sans cette option : aperçu uniquement)",
    )
    cmd_remettre.add_argument(
        "--historique", type=Path, default=None,
        help="CSV d'historique (défaut : historique_doublons_<date>.csv)",
    )
    cmd_remettre.set_defaults(fonction=remettre)

    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()
    args.fonction(args)


if __name__ == "__main__":
    main()
