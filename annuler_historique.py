#!/usr/bin/env python3
"""Revenir en arrière : annule un renommage ou un déplacement à partir de son CSV d'historique.

Historiques compris :
    historique_renommage_<date>.csv   (renommer_films.py)
    historique_classement_<date>.csv  (classer_hallmark.py)
    historique_doublons_<date>.csv    (gerer_doublons.py remettre : les fichiers « remis » retournent
                                       dans _Doublons ; ceux « supprimés » ne peuvent pas revenir)
    doublons_a_trier.csv              (gerer_doublons.py rassembler : les fichiers retournent à leur
                                       emplacement d'origine ; ceux supprimés entre-temps sont ignorés)
    historique_annulation_<date>.csv  (une annulation précédente : on peut annuler une annulation)

Chaque fichier est remis à son ancien emplacement (dossiers recréés au besoin), dans l'ordre inverse
de l'opération. Un fichier qui n'est plus où l'historique le dit, ou dont l'ancien emplacement est
déjà occupé, est ignoré et signalé. L'inventaire (colonnes chemin_complet, nom, dossier) est mis à jour.

Par sécurité, le script ne fait qu'un APERÇU par défaut : rien n'est déplacé tant que --appliquer
n'est pas indiqué. Une annulation réelle écrit son propre historique (historique_annulation_<date>.csv).

Exemples :
    python annuler_historique.py historique_renommage_20260101_120000.csv --inventaire films.csv
    python annuler_historique.py historique_classement_20260101_120000.csv --inventaire films.csv --appliquer
"""

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from commun import ecrire_csv, lire_csv, supprimer_dossiers_vides

COLONNE_ORIGINE = "emplacement_origine"


def lire_operations(chemin: Path) -> tuple[str, list[tuple[Path, Path]], list[str]]:
    """Lit l'historique. Retourne (genre, [(emplacement actuel, ancien emplacement)], messages d'avertissement).

    Les opérations sont déjà dans l'ordre inverse de celui de l'historique.
    """
    colonnes, lignes = lire_csv(chemin)
    avertissements: list[str] = []
    if {"ancien_chemin", "nouveau_chemin"} <= set(colonnes):
        operations = [(Path(l["nouveau_chemin"]), Path(l["ancien_chemin"])) for l in lignes if l["nouveau_chemin"]]
        nom = chemin.name.lower()
        genre = "classement" if "classement" in nom else "renommage" if "renommage" in nom else "annulation" if "annulation" in nom else "deplacement"
    elif {"action", "depuis", "vers"} <= set(colonnes):
        operations = []
        for ligne in lignes:
            if ligne["action"] == "remis":
                operations.append((Path(ligne["vers"]), Path(ligne["depuis"])))
            elif ligne["action"] == "supprimé":
                avertissements.append(f"{Path(ligne['depuis']).name} : supprimé par vous, impossible de le restaurer")
        genre = "remise"
    elif {"chemin_origine", "emplacement_actuel"} <= set(colonnes):
        operations = [(Path(l["emplacement_actuel"]), Path(l["chemin_origine"])) for l in lignes]
        genre = "rassemblement"
    else:
        sys.exit(f"Erreur : {chemin} n'est pas un historique reconnu (colonnes : {', '.join(colonnes)}).")
    return genre, list(reversed(operations)), avertissements


def nettoyer(dossiers: set[Path], bibliotheque: Path | None, appliquer: bool, retires=()) -> list[Path]:
    """Supprime les dossiers vides. Dans la bibliothèque on remonte tant que c'est vide ; en dehors
    (ex. dossier de destination Hallmark) seul le dossier lui-même est supprimé, jamais ses parents."""
    base = bibliotheque.resolve() if bibliotheque else None
    dedans = {d for d in dossiers if base and base in d.resolve().parents}
    return (
        supprimer_dossiers_vides(dedans, limite=base, appliquer=appliquer, retires=retires)
        + supprimer_dossiers_vides(dossiers - dedans, appliquer=appliquer, retires=retires)
    )


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(description="Annule un renommage ou un déplacement d'après son CSV d'historique.")
    parseur.add_argument("historique", type=Path, help="CSV d'historique à annuler")
    parseur.add_argument("--inventaire", type=Path, default=None, help="CSV d'inventaire à mettre à jour (recommandé)")
    parseur.add_argument(
        "--supprimer-dossiers-vides", action="store_true",
        help="Supprime les dossiers devenus vides après l'annulation",
    )
    parseur.add_argument(
        "--bibliotheque", type=Path, default=None,
        help="Dossier de la bibliothèque : limite du nettoyage des dossiers vides (jamais supprimé ni dépassé)",
    )
    parseur.add_argument("--appliquer", action="store_true", help="Annule réellement (sans cette option : aperçu)")
    parseur.add_argument(
        "--sortie", type=Path, default=None,
        help="CSV d'historique de l'annulation (défaut : historique_annulation_<date>.csv)",
    )
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()
    if not args.historique.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.historique}")
    if args.inventaire is not None and not args.inventaire.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.inventaire}")

    genre, operations, avertissements = lire_operations(args.historique)
    print(f"Historique « {genre} » : {len(operations)} opération(s) à annuler.")

    colonnes, lignes, index = [], [], {}
    if args.inventaire:
        colonnes, lignes = lire_csv(args.inventaire)
        if genre == "remise" and COLONNE_ORIGINE not in colonnes:
            colonnes.append(COLONNE_ORIGINE)
            for ligne in lignes:
                ligne[COLONNE_ORIGINE] = ""
        index = {os.path.normcase(ligne.get("chemin_complet", "")): ligne for ligne in lignes}

    plan, ignores, reserves = [], list(avertissements), set()
    for actuel, retour in operations:
        if not actuel.is_file():
            ignores.append(f"{actuel.name} : introuvable à l'emplacement de l'historique ({actuel.parent})")
        elif retour in reserves or (retour.exists() and not retour.samefile(actuel)):
            ignores.append(f"{retour.name} : l'ancien emplacement est déjà occupé ({retour.parent})")
        else:
            reserves.add(retour)
            plan.append((actuel, retour))

    for actuel, retour in plan:
        print(f"{actuel.name}\n  -> {retour.parent}" + (f"  (sous le nom {retour.name})" if retour.name != actuel.name else ""))
    if ignores:
        print(f"\n{len(ignores)} élément(s) ignoré(s) :", file=sys.stderr)
        for message in ignores:
            print(f"  - {message}", file=sys.stderr)

    if args.supprimer_dossiers_vides:
        a_supprimer = nettoyer({actuel.parent for actuel, _ in plan}, args.bibliotheque, False, [actuel for actuel, _ in plan])
        print(f"\n{len(a_supprimer)} dossier(s) deviendraient vides et seraient supprimés.")
    print(f"\n{len(plan)} fichier(s) à remettre en place.")
    if not args.appliquer:
        print("Aperçu uniquement : relancez avec --appliquer pour annuler.")
        return

    historique, sources = [], set()
    for actuel, retour in plan:
        try:
            retour.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(actuel), str(retour))
        except OSError as erreur:
            print(f"Échec : {actuel.name} ({erreur})", file=sys.stderr)
            continue
        historique.append({"ancien_chemin": str(actuel), "nouveau_chemin": str(retour)})
        sources.add(actuel.parent)
        ligne = index.get(os.path.normcase(str(actuel)))
        if ligne is not None:
            ligne["chemin_complet"], ligne["nom"], ligne["dossier"] = str(retour), retour.name, str(retour.parent)
            if genre == "classement" and "dossier_cible" in ligne:
                ligne["dossier_cible"] = ""
            elif genre == "rassemblement" and COLONNE_ORIGINE in ligne:
                ligne[COLONNE_ORIGINE] = ""
            elif genre == "remise":  # le film est de nouveau en cours de tri
                ligne[COLONNE_ORIGINE] = str(actuel.parent / retour.name)
        elif args.inventaire:
            print(f"Avertissement : {actuel.name} absent de l'inventaire (fichier remis, inventaire inchangé)", file=sys.stderr)

    if args.inventaire:
        ecrire_csv(args.inventaire, colonnes, lignes)
    sortie = args.sortie or Path(f"historique_annulation_{datetime.now():%Y%m%d_%H%M%S}.csv")
    ecrire_csv(sortie, ["ancien_chemin", "nouveau_chemin"], historique)
    print(f"{len(historique)} fichier(s) remis en place." + (f" Inventaire mis à jour : {args.inventaire}" if args.inventaire else ""))
    print(f"Historique de l'annulation : {sortie}")
    if args.supprimer_dossiers_vides:
        supprimes = nettoyer(sources, args.bibliotheque, True)
        print(f"{len(supprimes)} dossier(s) vide(s) supprimé(s).")


if __name__ == "__main__":
    main()
