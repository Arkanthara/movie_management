#!/usr/bin/env python3
"""Étape 5 : range les films dans des dossiers (par studio, par genre, ou à la façon Hallmark).

Tous les réglages sont dans un fichier de configuration (classement.json, à côté du CSV d'inventaire), que
l'interface graphique remplit pour vous. Voir classement.py pour la description complète des règles.

    "mode": "normal"    ->  <Studio>/<Movies>/<Catégorie>/   (niveaux studio et genre au choix)
                            + en option les films Hallmark rangés à part (CSV Hallmark requis)
    "mode": "hallmark"  ->  <Hallmark>/<programmation>/  ou  <Hallmark>/Série/<série>/

Catégories : « Comédie romantique: Comedy + Romance » = films qui ont les DEUX genres ;
« Famille: Family, Animation » = films qui ont l'UN OU L'AUTRE. Un film qui correspond à plusieurs catégories
de même précision est « ambigu » : le script vous le signale et c'est vous qui choisissez (interface
graphique, ou fichier choix_classement.json), ou bien la première catégorie de la liste est prise
(réglage "si_ambigu": "premiere"). Les grands classiques (beaucoup de votes ET bonne note) peuvent avoir
leur propre dossier ou servir de genre « Classique » dans les catégories.

Trois commandes :
    modele   écrit une configuration d'exemple
    lister   montre les studios, genres et combinaisons de genres de votre inventaire
    classer  range les films (aperçu par défaut ; --appliquer pour déplacer vraiment)

Seuls les films dont le statut_imdb est « automatique » ou « vérifié » sont déplacés. Un historique
(historique_classement_<date>.csv) permet d'annuler avec annuler_historique.py.

Exemples :
    python classer.py modele classement.json
    python classer.py lister films.csv --min-films 10
    python classer.py classer films.csv --racine "/chemin/mes_films" --hallmark hallmark.csv
    python classer.py classer films.csv --racine "/chemin/mes_films" --hallmark hallmark.csv --appliquer
"""

import argparse
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from classement import (
    DEFAUTS, NOM_CHOIX, NOM_CONFIG, ConfigInvalide, Regles, charger_choix, charger_config, charger_hallmark,
    planifier, sauver_config, statistiques, suggestions_genres,
)
from commun import ajouter_colonnes, ecrire_csv, lire_csv, supprimer_dossiers_vides

COLONNES_REQUISES = ["type", "nom", "chemin_complet", "dossier", "imdb_id", "statut_imdb", "genres", "studio"]
RAISONS = {
    "studio_non_liste": "film(s) dont le studio n'est dans aucun de vos groupes (laissés en place)",
    "non_concerne": "film(s) non concernés par ce classement (laissés en place)",
    "hors_hallmark": "film(s) hors Hallmark (laissés en place ou rangés dans le dossier « non Hallmark »)",
    "en_attente": "film(s) ignoré(s) car pas encore vérifiés (statut_imdb « à vérifier »)",
    "en_tri": "film(s) ignoré(s) car en cours de tri des doublons (voir gerer_doublons.py remettre)",
}


def erreur(texte: str):
    sys.exit(f"Erreur : {texte}")


def lire_inventaire(chemin: Path) -> tuple[list[str], list[dict]]:
    if not chemin.is_file():
        erreur(f"fichier introuvable : {chemin}")
    colonnes, lignes = lire_csv(chemin)
    manquantes = [c for c in COLONNES_REQUISES if c not in colonnes]
    if manquantes:
        erreur(f"colonnes absentes : {', '.join(manquantes)}.\nLancez d'abord l'étape 2 (IMDb) : elle ajoute genres et studio.")
    return colonnes, lignes


def charger_regles(args: argparse.Namespace) -> Regles:
    try:
        return Regles(charger_config(args.config or args.inventaire.with_name(NOM_CONFIG)))
    except ConfigInvalide as e:
        erreur(str(e))


# --------------------------------------------------------------------------
# lister
# --------------------------------------------------------------------------

def commande_lister(args: argparse.Namespace) -> None:
    _, lignes = lire_inventaire(args.inventaire)
    regles = charger_regles(args)
    stats = statistiques(lignes, regles)
    print(f"{stats['films']} films avec IMDb ID.\n")
    print("Studios (nombre de films) :")
    for nom, nombre in stats["studios"].most_common():
        groupe = regles.groupe_studio([nom]) or ""
        print(f"  {nombre:4d}  {nom}" + (f"   -> {groupe}" if groupe else ""))
    print(f"\nGenres et combinaisons de genres concernant au moins {args.min_films} films :")
    for regle, nombre in suggestions_genres(stats, args.min_films):
        print(f"  {nombre:4d}  {regle}")
    if regles.votes_classique:
        print(f"\nGrands classiques (≥ {regles.votes_classique} votes et note ≥ {regles.note_classique}) : {stats['classiques']} film(s).")


# --------------------------------------------------------------------------
# classer
# --------------------------------------------------------------------------

def commande_classer(args: argparse.Namespace) -> None:
    regles = charger_regles(args)
    colonnes, lignes = lire_inventaire(args.inventaire)
    ajouter_colonnes(colonnes, lignes, ["dossier_classement"])  # en mémoire ; écrit seulement avec --appliquer

    hallmark = None
    if regles.hallmark_actif:
        if not args.hallmark or not args.hallmark.is_file():
            erreur("le CSV Hallmark est nécessaire (--hallmark) : mode Hallmark, ou « films Hallmark à part ».")
        try:
            hallmark, ignorees = charger_hallmark(args.hallmark)
        except ConfigInvalide as e:
            erreur(str(e))
        print(f"{len(hallmark)} films Hallmark dans le CSV." + (f" {ignorees} ignoré(s) car « à vérifier »." if ignorees else ""))

    choix = charger_choix(args.choix or args.inventaire.with_name(NOM_CHOIX))
    try:
        plan = planifier(lignes, regles, args.racine, hallmark, choix)
    except ConfigInvalide as e:
        erreur(str(e))

    for d in plan.deplacements:
        print(f"{d.ancien.name}\n  -> {d.libelle}/")
    if plan.ignores:
        print(f"\n{len(plan.ignores)} film(s) ignoré(s) :", file=sys.stderr)
        for message in plan.ignores:
            print(f"  - {message}", file=sys.stderr)

    print("\nRésumé :")
    for dossier, nombre in sorted(Counter(d.libelle for d in plan.deplacements).items()):
        print(f"  {nombre:4d}  {dossier}")
    print(f"\n{len(plan.deplacements)} film(s) à déplacer, {plan.compteurs['deja_bien_places']} déjà bien rangé(s).")
    if plan.compteurs["hallmark"]:
        print(f"{plan.compteurs['hallmark']} film(s) Hallmark.")
    for cle, texte in RAISONS.items():
        if plan.compteurs[cle]:
            print(f"{plan.compteurs[cle]} {texte}.")
    if plan.ambigus:
        print(f"\nA TRANCHER : {len(plan.ambigus)} film(s) correspondent à plusieurs catégories et ne seront pas déplacés tant que vous n'avez pas choisi :")
        for a in plan.ambigus[:40]:
            print(f"  {a.film['nom']}  [{a.genres}]  ->  {' | '.join(a.candidats)}")
        if len(plan.ambigus) > 40:
            print(f"  ... et {len(plan.ambigus) - 40} autre(s)")
        print("Choisissez dans l'interface graphique (« Trancher les films ambigus ») ou dans choix_classement.json.")

    proteges = [args.racine]
    if args.supprimer_dossiers_vides:
        a_supprimer = supprimer_dossiers_vides(
            {d.ancien.parent for d in plan.deplacements}, proteges=proteges, limite=args.bibliotheque,
            appliquer=False, retires=[d.ancien for d in plan.deplacements],
        )
        print(f"{len(a_supprimer)} dossier(s) deviendraient vides et seraient supprimés.")
    if not args.appliquer:
        print("\nAperçu uniquement : relancez avec --appliquer pour déplacer.")
        return

    historique, sources = [], set()
    for d in plan.deplacements:
        try:
            d.nouveau.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(d.ancien), str(d.nouveau))
        except OSError as e:
            print(f"Échec : {d.ancien.name} ({e})", file=sys.stderr)
            continue
        d.film["chemin_complet"], d.film["dossier"] = str(d.nouveau), str(d.nouveau.parent)
        historique.append({"ancien_chemin": str(d.ancien), "nouveau_chemin": str(d.nouveau)})
        sources.add(d.ancien.parent)

    ecrire_csv(args.inventaire, colonnes, lignes)
    print(f"{len(historique)} film(s) déplacé(s). Inventaire mis à jour : {args.inventaire}")
    if historique:  # rien déplacé = rien à annuler : pas d'historique vide
        chemin_historique = args.historique or Path(f"historique_classement_{datetime.now():%Y%m%d_%H%M%S}.csv")
        ecrire_csv(chemin_historique, ["ancien_chemin", "nouveau_chemin"], historique)
        print(f"Historique : {chemin_historique}")
    if args.supprimer_dossiers_vides:
        supprimes = supprimer_dossiers_vides(sources, proteges=proteges, limite=args.bibliotheque)
        print(f"{len(supprimes)} dossier(s) vide(s) supprimé(s).")
        for dossier in supprimes:
            print(f"  - {dossier}")


def commande_modele(args: argparse.Namespace) -> None:
    if args.sortie.exists() and not args.ecraser:
        erreur(f"{args.sortie} existe déjà (ajoutez --ecraser pour le remplacer).")
    sauver_config(args.sortie, DEFAUTS)
    print(f"Configuration d'exemple écrite : {args.sortie}")


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(description="Range les films par studio, par genre ou à la façon Hallmark.")
    sous = parseur.add_subparsers(dest="commande", required=True)

    modele = sous.add_parser("modele", help="écrit une configuration d'exemple")
    modele.add_argument("sortie", type=Path, nargs="?", default=Path(NOM_CONFIG))
    modele.add_argument("--ecraser", action="store_true")

    for nom, aide in (("lister", "studios et genres de l'inventaire"), ("classer", "range les films")):
        commande = sous.add_parser(nom, help=aide)
        commande.add_argument("inventaire", type=Path, help="CSV complété par trouver_imdb_id.py")
        commande.add_argument("--config", type=Path, default=None, help=f"configuration (défaut : {NOM_CONFIG} à côté du CSV)")
    sous.choices["lister"].add_argument("--min-films", type=int, default=5, help="ne montre que les genres concernant au moins ce nombre de films (défaut : 5)")
    c = sous.choices["classer"]
    c.add_argument("--racine", type=Path, required=True, help="dossier de destination (créé au besoin)")
    c.add_argument("--hallmark", type=Path, default=None, help="CSV Hallmark préparé (colonne imdb_id)")
    c.add_argument("--choix", type=Path, default=None, help=f"réponses aux films ambigus (défaut : {NOM_CHOIX} à côté du CSV)")
    c.add_argument("--supprimer-dossiers-vides", action="store_true", help="supprime les dossiers d'origine devenus vides")
    c.add_argument("--bibliotheque", type=Path, default=None, help="limite du nettoyage des dossiers vides")
    c.add_argument("--appliquer", action="store_true", help="déplace réellement (sans : aperçu)")
    c.add_argument("--historique", type=Path, default=None, help="CSV d'historique (défaut : historique_classement_<date>.csv)")
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()
    {"modele": commande_modele, "lister": commande_lister, "classer": commande_classer}[args.commande](args)


if __name__ == "__main__":
    main()
