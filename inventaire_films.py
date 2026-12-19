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

Mise à jour : si le CSV existe déjà, --mettre-a-jour le met à niveau sans rien perdre de votre travail :
    - les films que vous avez supprimés (ou qui ne sont plus dans le dossier) sont retirés du CSV ;
    - les nouveaux fichiers sont ajoutés (seuls eux sont analysés avec ffprobe : c'est rapide) ;
    - un fichier déplacé à la main (même nom, même taille) garde son IMDb ID et toutes ses colonnes ;
    - tout le reste (IMDb ID, corrections manuelles, studio...) est conservé tel quel.
Si le dossier est introuvable ou vide (disque débranché ?), rien n'est modifié.

Exemples :
    python inventaire_films.py /chemin/vers/mes_films -o films.csv
    python inventaire_films.py /chemin/vers/mes_films -o films.csv --mettre-a-jour
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from commun import LANGUES_CONNUES, ecrire_csv, est_dossier_corbeille, est_video, lire_csv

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
    groupe = parseur.add_mutually_exclusive_group()
    groupe.add_argument(
        "--mettre-a-jour", action="store_true",
        help="Met à jour le CSV existant : retire les fichiers disparus, ajoute les nouveaux, garde tout le reste",
    )
    groupe.add_argument(
        "--ecraser", action="store_true",
        help="Remplace le CSV de sortie s'il existe déjà (les colonnes IMDb déjà remplies seront perdues)",
    )
    return parseur.parse_args()


def _taille(valeur) -> float | None:
    """Taille en Mo arrondie (accepte le texte d'un CSV, avec virgule ou point décimal)."""
    try:
        return round(float(str(valeur).replace(",", ".")), 1)
    except ValueError:
        return None


def fusionner_avec_ancien(chemins: list[Path], ancien_csv: Path) -> tuple[list[str], list[dict], list[Path], dict]:
    """Met l'inventaire à niveau d'après l'ancien CSV.

    Retourne (colonnes, lignes, chemins de fichiers NOUVEAUX à analyser, bilan). Les lignes des nouveaux
    fichiers sont absentes : l'appelant les ajoute après analyse. Un fichier déplacé à la main (même nom,
    même taille, un seul candidat) reprend toute sa ligne d'avant, IMDb ID compris.
    """
    colonnes_anciennes, lignes_anciennes = lire_csv(ancien_csv)
    colonnes = colonnes_anciennes + [c for c in COLONNES if c not in colonnes_anciennes]
    anciennes = {ligne["chemin_complet"]: ligne for ligne in lignes_anciennes}
    presents = {str(chemin) for chemin in chemins}
    disparus = {c: l for c, l in anciennes.items() if c not in presents}

    par_signature = defaultdict(list)  # (nom, taille) -> chemins disparus
    for chemin, ligne in disparus.items():
        if ligne["type"] == "fichier":
            par_signature[(ligne["nom"], _taille(ligne["taille_mo"]))].append(chemin)

    gardees, nouveaux, deplaces = {}, [], 0
    for chemin in chemins:
        ancienne = anciennes.get(str(chemin))
        if ancienne is not None:
            gardees[str(chemin)] = {**dict.fromkeys(colonnes, ""), **ancienne, "dossier": str(chemin.parent)}
            continue
        signature = (chemin.name, _taille(chemin.stat().st_size / 1_048_576)) if chemin.is_file() else None
        candidats = par_signature.get(signature, []) if signature else []
        if len(candidats) == 1:  # un seul fichier disparu lui ressemble : c'est le même, déplacé
            ligne = disparus.pop(candidats.pop())
            gardees[str(chemin)] = {**dict.fromkeys(colonnes, ""), **ligne, "chemin_complet": str(chemin), "dossier": str(chemin.parent)}
            deplaces += 1
        else:
            nouveaux.append(chemin)
    bilan = {
        "retires": [l for l in disparus.values() if l["type"] == "fichier"],
        "deplaces": deplaces,
        "inchanges": len(gardees) - deplaces,
    }
    return colonnes, gardees, nouveaux, bilan


def main() -> None:
    args = parser_arguments()

    if not args.dossier.is_dir():
        sys.exit(f"Erreur : '{args.dossier}' n'est pas un dossier valide.")
    existe = args.output.exists()
    if existe and not (args.ecraser or args.mettre_a_jour):
        sys.exit(
            f"Erreur : {args.output} existe déjà (il contient peut-être un travail IMDb en cours).\n"
            "Ajoutez --mettre-a-jour pour le mettre à niveau en gardant votre travail, "
            "ou --ecraser pour le recréer de zéro."
        )

    chemins, corbeilles = lister_chemins(args.dossier)
    if args.mettre_a_jour and existe and not chemins:
        sys.exit(f"Erreur : aucun fichier trouvé dans '{args.dossier}' (disque débranché ?). Rien n'a été modifié.")
    print(f"{len(chemins)} éléments trouvés, analyse en cours...")
    if corbeilles:
        print(f"Corbeille ignorée : {corbeilles} dossier(s) ($RECYCLE.BIN, .Trash...) non scanné(s).")

    mise_a_jour = args.mettre_a_jour and existe
    gardees, a_analyser, bilan = {}, chemins, None
    colonnes = COLONNES
    if mise_a_jour:
        colonnes, gardees, a_analyser, bilan = fusionner_avec_ancien(chemins, args.output)
        print(f"{len(gardees)} déjà connus, {len(a_analyser)} nouveau(x) à analyser.")
    if any(c.is_file() and est_video(c) for c in a_analyser) and shutil.which("ffprobe") is None:
        sys.exit("Erreur : ffprobe est introuvable. Installez FFmpeg (voir l'en-tête du script).")

    nouvelles = {}
    pas = max(1, len(a_analyser) // 200)  # une ligne de progression tous les ~0,5 %
    for numero, chemin in enumerate(a_analyser, 1):
        nouvelles[str(chemin)] = {**dict.fromkeys(colonnes, ""), **construire_ligne(chemin)}
        if numero % pas == 0 or numero == len(a_analyser):
            print(f"PROGRES {numero}/{len(a_analyser)}", flush=True)  # lu par l'interface graphique

    # Même ordre que l'exploration du dossier, anciennes et nouvelles lignes mélangées.
    lignes = [gardees.get(str(c)) or nouvelles[str(c)] for c in chemins]
    ecrire_csv(args.output, colonnes, lignes)

    if bilan:
        print(f"\nInventaire mis à jour : {args.output}")
        print(f"  - {len(nouvelles)} élément(s) ajouté(s), {bilan['deplaces']} fichier(s) déplacé(s) retrouvé(s), {bilan['inchanges']} inchangé(s)")
        print(f"  - {len(bilan['retires'])} fichier(s) retiré(s) de l'inventaire (supprimés ou introuvables)")
        for ligne in bilan["retires"][:30]:
            print(f"      - {ligne['nom']}")
        if len(bilan["retires"]) > 30:
            print(f"      ... et {len(bilan['retires']) - 30} autre(s)")
    else:
        print(f"Terminé : {args.output}")


if __name__ == "__main__":
    main()
