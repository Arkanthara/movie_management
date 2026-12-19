#!/usr/bin/env python3
"""Télécharge (ou met à jour) les datasets IMDb nécessaires depuis https://datasets.imdbws.com/.

Seuls trois fichiers sont téléchargés (voir imdb_donnees.py) : title.basics, title.akas et title.ratings,
soit environ 1 Go. Ils sont enregistrés tels quels (.tsv.gz, à ne pas décompresser). IMDb les actualise
chaque jour, mais une mise à jour toutes les quelques semaines suffit.

Par défaut, seuls les fichiers absents sont téléchargés.
    --age-max N   re-télécharge aussi ceux qui ont plus de N jours
    --forcer      re-télécharge tout

Exemples :
    python telecharger_imdb.py ./imdb
    python telecharger_imdb.py ./imdb --age-max 30
"""

import argparse
import sys
from pathlib import Path

from imdb_donnees import TelechargementImpossible, telecharger


def main() -> None:
    parseur = argparse.ArgumentParser(description="Télécharge les datasets IMDb nécessaires (title.basics, title.akas, title.ratings).")
    parseur.add_argument("dossier", type=Path, help="Dossier où enregistrer les fichiers (créé au besoin)")
    parseur.add_argument("--age-max", type=float, default=None, metavar="JOURS", help="Re-télécharge les fichiers plus vieux que ce nombre de jours")
    parseur.add_argument("--forcer", action="store_true", help="Re-télécharge tous les fichiers")
    args = parseur.parse_args()
    try:
        nombre = telecharger(args.dossier, args.age_max, args.forcer)
    except TelechargementImpossible as erreur:
        sys.exit(f"Erreur : téléchargement impossible ({erreur}).\nVérifiez votre connexion Internet, ou téléchargez les fichiers à la main sur https://datasets.imdbws.com/")
    print(f"Terminé : {nombre} fichier(s) téléchargé(s) dans {args.dossier}." if nombre else "Terminé : rien à télécharger, tout est à jour.")


if __name__ == "__main__":
    main()
