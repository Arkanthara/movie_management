#!/usr/bin/env python3
"""Étape 1 : crée l'inventaire (CSV) de tous les dossiers et fichiers d'une bibliothèque de films.

Pour chaque dossier et fichier trouvé (sous-dossiers inclus), le script écrit
une ligne dans le CSV. Pour les fichiers vidéo, il interroge ffprobe afin de
connaître les langues des pistes audio et des sous-titres intégrés.

Prérequis : ffprobe (fourni avec FFmpeg) doit être installé et accessible
dans le PATH.
    - Linux (Debian/Ubuntu) : sudo apt install ffmpeg
    - macOS                 : brew install ffmpeg
    - Windows               : winget install ffmpeg

Étapes suivantes : trouver_imdb_id.py, puis renommer_films.py.

Exemple :
    python inventaire_films.py /chemin/vers/mes_films -o films.csv
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from commun import LANGUES_CONNUES, ecrire_csv, est_dossier_corbeille, est_video

COLONNES = [
    "type", "dossier", "nom", "chemin_complet", "taille_mo",
    "langues_audio", "autres_langues_audio",
    "sous_titres", "autres_sous_titres",
]


def lire_langues(fichier: Path, type_flux: str) -> list[str]:
    """Retourne les codes de langue des pistes d'un fichier via ffprobe.

    type_flux vaut "a" pour l'audio ou "s" pour les sous-titres.
    Une piste sans étiquette de langue est renvoyée comme "und" (indéterminée).
    """
    commande = [
        "ffprobe",
        "-v", "error",
        "-select_streams", type_flux,
        "-show_entries", "stream_tags=language",
        "-of", "json",
        str(fichier),
    ]
    try:
        resultat = subprocess.run(commande, capture_output=True, text=True, check=True)
        flux = json.loads(resultat.stdout).get("streams", [])
    except (subprocess.CalledProcessError, json.JSONDecodeError) as erreur:
        print(f"Avertissement : lecture impossible de {fichier} ({erreur})", file=sys.stderr)
        return []

    return [piste.get("tags", {}).get("language", "und").lower() for piste in flux]


def classer_langues(codes: list[str]) -> tuple[str, str]:
    """Sépare les codes en (langues connues trouvées, autres langues), sous forme de texte."""
    connues = [
        nom for nom, (_, variantes) in LANGUES_CONNUES.items() if variantes & set(codes)
    ]
    codes_connus = set().union(*(variantes for _, variantes in LANGUES_CONNUES.values()))
    autres = sorted({
        "indéterminée" if code == "und" else code
        for code in codes
        if code not in codes_connus
    })
    return ", ".join(connues), ", ".join(autres)


def construire_ligne(chemin: Path) -> dict:
    """Construit la ligne CSV correspondant à un dossier ou à un fichier."""
    ligne = dict.fromkeys(COLONNES, "")
    ligne.update({
        "type": "dossier" if chemin.is_dir() else "fichier",
        "dossier": str(chemin.parent),
        "nom": chemin.name,
        "chemin_complet": str(chemin),
    })

    if chemin.is_file():
        ligne["taille_mo"] = round(chemin.stat().st_size / 1_048_576, 1)

        if est_video(chemin):
            ligne["langues_audio"], ligne["autres_langues_audio"] = classer_langues(
                lire_langues(chemin, "a")
            )
            ligne["sous_titres"], ligne["autres_sous_titres"] = classer_langues(
                lire_langues(chemin, "s")
            )

    return ligne


def lister_chemins(dossier: Path) -> tuple[list[Path], int]:
    """Tous les dossiers et fichiers sous `dossier`, corbeilles exclues (leur contenu n'est jamais listé).

    Retourne (chemins triés, nombre de dossiers de corbeille ignorés).
    """
    chemins, ignores = [], 0
    for courant, sous_dossiers, fichiers in os.walk(dossier):
        gardes = [nom for nom in sous_dossiers if not est_dossier_corbeille(nom)]
        ignores += len(sous_dossiers) - len(gardes)
        sous_dossiers[:] = gardes  # os.walk n'entre pas dans les dossiers retirés
        base = Path(courant)
        chemins += [base / nom for nom in sous_dossiers + fichiers]
    return sorted(chemins), ignores


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(
        description="Crée un CSV listant les dossiers, fichiers, langues audio et sous-titres d'une bibliothèque de films."
    )
    parseur.add_argument("dossier", type=Path, help="Dossier racine de la bibliothèque de films")
    parseur.add_argument(
        "-o", "--output", type=Path, default=Path("films.csv"),
        help="Fichier CSV de sortie (défaut : films.csv)",
    )
    parseur.add_argument(
        "--ecraser", action="store_true",
        help="Remplace le CSV de sortie s'il existe déjà (les colonnes IMDb déjà remplies seront perdues)",
    )
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()

    if not args.dossier.is_dir():
        sys.exit(f"Erreur : '{args.dossier}' n'est pas un dossier valide.")
    if shutil.which("ffprobe") is None:
        sys.exit("Erreur : ffprobe est introuvable. Installez FFmpeg (voir l'en-tête du script).")
    if args.output.exists() and not args.ecraser:
        sys.exit(
            f"Erreur : {args.output} existe déjà (il contient peut-être un travail IMDb en cours).\n"
            "Choisissez un autre nom avec -o, ou ajoutez --ecraser pour le remplacer."
        )

    chemins, corbeilles = lister_chemins(args.dossier)
    print(f"{len(chemins)} éléments trouvés, analyse en cours...")
    if corbeilles:
        print(f"Corbeille ignorée : {corbeilles} dossier(s) ($RECYCLE.BIN, .Trash...) non scanné(s).")

    lignes = []
    pas = max(1, len(chemins) // 200)  # une ligne de progression tous les ~0,5 %
    for numero, chemin in enumerate(chemins, 1):
        lignes.append(construire_ligne(chemin))
        if numero % pas == 0 or numero == len(chemins):
            print(f"PROGRES {numero}/{len(chemins)}", flush=True)  # lu par l'interface graphique

    ecrire_csv(args.output, COLONNES, lignes)
    print(f"Terminé : {args.output}")


if __name__ == "__main__":
    main()
