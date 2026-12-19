#!/usr/bin/env python3
"""Étape 2 : trouve l'IMDb ID de chaque film et complète sa fiche (titres, année, genres, note, studio).

Le même script traite deux sortes de CSV, reconnues à leurs colonnes :

    - l'INVENTAIRE créé par inventaire_films.py (colonne « nom ») : le titre est lu dans le nom du fichier ;
    - le CSV HALLMARK (colonne « title », éventuellement year, also_known_as, original_airdate) : seule la
      colonne title est indispensable. Votre fichier d'origine est conservé (copie « _original »).

Colonnes ajoutées au CSV :
    imdb_id, statut_imdb, imdb_id_precedent, raison, autres_candidats     (les deux sortes de CSV)
    episode, titre_fr, titre_en, annee, genres, note, votes, studio       (inventaire seulement)

La colonne statut_imdb vaut :
    - « automatique » : un seul film correspond, l'ID est considéré comme sûr ;
    - « à vérifier »  : le script hésite. imdb_id contient sa meilleure proposition (ou reste vide) ;
    - « vérifié »     : l'ID a été contrôlé ou corrigé à la main.

Contrôle manuel (dans le CSV, avec Excel par exemple) :
    - pour corriger : modifiez la colonne imdb_id (un ID ou une URL IMDb) ;
    - pour confirmer la proposition telle quelle : écrivez « ok » dans statut_imdb.
    Puis relancez la même commande : vos corrections sont prises en compte. Une recherche n'est jamais
    refaite pour un film déjà traité (pour la refaire : videz imdb_id et statut_imdb de sa ligne).

Genres, note et nombre de votes viennent des datasets IMDb (donc en local). Le studio de production
n'y est pas : il est demandé à Wikidata (Internet requis, une seule fois par film, réponses gardées dans
cache_studios.json). Pour le saisir ou le corriger à la main : fichier studios_locaux.csv (imdb_id;studio),
prioritaire. --sans-studio désactive cette recherche.

Inventaire : le script ignore le « bruit » des noms de fichiers (voir analyse_noms.py) et, si la recherche
stricte échoue, teste toutes les suites de mots du nom (recherche de secours, désactivable avec
--sans-recherche-dans-nom ; ses propositions sont toujours « à vérifier »). Un épisode de série reçoit l'ID de
la SÉRIE (« à vérifier ») et son numéro est gardé dans la colonne episode.

Datasets nécessaires : title.basics, title.akas, title.ratings (voir telecharger_imdb.py).

Exemples :
    python trouver_imdb_id.py films.csv --imdb-dir ./imdb
    python trouver_imdb_id.py hallmark.csv --imdb-dir ./imdb
"""

import argparse
import shutil
import sys
from pathlib import Path
from typing import Callable, NamedTuple

from analyse_noms import NomAnalyse, analyser_nom, ngrammes_du_nom
from commun import ajouter_colonnes, ecrire_csv, est_film_a_traiter, extraire_imdb_id, lire_csv, normaliser
from imdb_donnees import (
    TYPES_FILMS, TYPES_SERIES, charger_fiches, charger_index, chercher_dans_le_nom, chercher_film,
    decrire, etat_fichiers,
)
from studios import NOM_CACHE, NOM_LOCAUX, rechercher_studios

STATUT_AUTO = "automatique"
STATUT_A_VERIFIER = "à vérifier"
STATUT_VERIFIE = "vérifié"
# Ce que l'on peut écrire dans statut_imdb pour confirmer une proposition (comparé sans accents ni casse).
MOTS_VALIDATION = {"ok", "oui", "verifie", "valide"}

COLONNES_RECHERCHE = ["imdb_id", "statut_imdb", "imdb_id_precedent", "raison", "autres_candidats"]
COLONNES_FICHE = ["titre_fr", "titre_en", "annee", "genres", "note", "votes"]
COLONNES_NOUVELLES_FICHE = {"genres", "note", "votes"}  # ajoutées après coup : à compléter sans refaire les titres


# --------------------------------------------------------------------------
# Les deux sortes de CSV
# --------------------------------------------------------------------------

class Source(NamedTuple):
    """Ce qui distingue l'inventaire du CSV Hallmark. Tout le reste du traitement est commun."""
    nom: str
    colonnes: list[str]                                  # colonnes à ajouter au CSV
    valide: Callable[[dict], bool]                       # la ligne est-elle un film à traiter ?
    analyser: Callable[[dict], NomAnalyse]               # ligne -> titres, années, épisode à chercher
    libelle: Callable[[dict], str]                       # comment désigner la ligne dans les messages
    secours: Callable[[dict], list[str]] | None          # suites de mots pour la recherche de secours
    avec_fiche: bool                                     # compléter titres, genres, note, studio ?


def _annee(texte: str) -> int | None:
    chiffres = (texte or "").strip()[:4]
    return int(chiffres) if chiffres.isdigit() else None


def _analyser_hallmark(ligne: dict) -> NomAnalyse:
    """Titre principal, puis titres alternatifs (also_known_as, séparés par ; ou |). Années : year et original_airdate."""
    alternatifs = [t.strip() for t in (ligne.get("also_known_as") or "").replace("|", ";").split(";")]
    titres = [t for t in [ligne["title"].strip(), *alternatifs] if t]
    annees = tuple(sorted({a for a in (_annee(ligne.get("year")), _annee(ligne.get("original_airdate"))) if a}))
    return NomAnalyse(titres, annees, "")


INVENTAIRE = Source(
    "inventaire", COLONNES_RECHERCHE + ["episode"] + COLONNES_FICHE + ["studio"], est_film_a_traiter,
    lambda ligne: analyser_nom(ligne["nom"]), lambda ligne: ligne["nom"],
    lambda ligne: ngrammes_du_nom(ligne["nom"]), True,
)
HALLMARK = Source(
    "Hallmark", COLONNES_RECHERCHE, lambda ligne: bool(ligne["title"].strip()),
    _analyser_hallmark, lambda ligne: f"{ligne['title']} ({ligne.get('year', '')})", None, False,
)


def reconnaitre_source(colonnes: list[str]) -> Source:
    if {"type", "nom", "chemin_complet"} <= set(colonnes):
        return INVENTAIRE
    if "title" in colonnes:
        return HALLMARK
    sys.exit(
        "Erreur : CSV non reconnu. Il faut soit un inventaire (créé par inventaire_films.py : colonnes type, nom, "
        "chemin_complet), soit un CSV Hallmark (au moins une colonne « title »)."
    )


# --------------------------------------------------------------------------
# Traitement
# --------------------------------------------------------------------------

def marquer_verifie(film: dict, imdb_id: str) -> None:
    film.update(imdb_id=imdb_id, imdb_id_precedent=imdb_id, statut_imdb=STATUT_VERIFIE, raison="", autres_candidats="")


def prendre_en_compte_saisies(film: dict, libelle: str) -> bool:
    """Détecte les corrections ou confirmations faites à la main dans le CSV.

    Retourne True si l'ID a changé (la fiche du film est alors à actualiser).
    """
    texte = film["imdb_id"].strip()
    imdb_id = extraire_imdb_id(texte)
    if texte and not imdb_id:
        print(f"Avertissement : IMDb ID invalide pour {libelle} : '{texte}'", file=sys.stderr)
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


def rechercher_ids(films: list[dict], source: Source, dossier: Path, avec_secours: bool) -> None:
    """Cherche l'IMDb ID des films donnés et remplit imdb_id, statut_imdb et les colonnes d'aide au contrôle."""
    analyses = [source.analyser(film) for film in films]
    suites = [
        source.secours(film) if (avec_secours and source.secours and not analyse.episode) else []
        for film, analyse in zip(films, analyses)
    ]
    titres_recherches = (
        {normaliser(titre) for analyse in analyses for titre in analyse.titres} | {s for liste in suites for s in liste}
    )
    idx = charger_index(dossier, titres_recherches)

    for film, analyse, suite in zip(films, analyses, suites):
        etages = TYPES_SERIES if analyse.episode else TYPES_FILMS
        resultat = chercher_film(analyse.titres, analyse.annees, idx, etages)
        if not resultat.imdb_id and suite:  # secours : le titre est-il noyé dans le nom ?
            resultat = chercher_dans_le_nom(suite, analyse.annees, idx, etages)
        sur, raison = resultat.sur, resultat.raison
        if analyse.episode:  # l'ID d'une série ne désigne pas un épisode : toujours à confirmer
            sur = False
            raison = (
                f"épisode {analyse.episode} : l'ID proposé est celui de la série" if resultat.imdb_id
                else f"épisode {analyse.episode} : aucune série correspondante dans IMDb"
            )
        film.update(
            imdb_id=resultat.imdb_id or "", imdb_id_precedent=resultat.imdb_id or "",
            statut_imdb=STATUT_AUTO if sur else STATUT_A_VERIFIER, raison=raison,
            autres_candidats="" if sur else " | ".join(decrire(i, idx) for i in resultat.candidats[1:4]),
        )
        if "episode" in film:
            film["episode"] = analyse.episode


def remplir_fiches(films: list[dict], dossier: Path, titres: bool = True) -> None:
    """Remplit titre_fr, titre_en, annee, genres, note et votes d'après l'imdb_id (titres=False : sans les titres)."""
    fiches = charger_fiches(dossier, {film["imdb_id"] for film in films}, avec_titres=titres)
    for film in films:
        fiche = fiches.get(film["imdb_id"])
        if fiche is None:
            print(f"Avertissement : {film['imdb_id']} absent des datasets IMDb ({film['nom']})", file=sys.stderr)
            fiche = {"primaire": "", "annee": "", "fr": None, "en": None, "genres": "", "note": "", "votes": ""}
        film.update(genres=fiche["genres"], note=fiche["note"], votes=fiche["votes"])
        if titres:
            film.update(titre_fr=fiche["fr"] or "", titre_en=fiche["en"] or fiche["primaire"], annee=fiche["annee"])


def remplir_studios(films: list[dict], fichier_csv: Path, refaire_vides: bool = False) -> None:
    """Remplit la colonne studio des films qui ont un IMDb ID (Wikidata + cache + fichier local)."""
    ids = {extraire_imdb_id(film["imdb_id"]) for film in films} - {""}
    if not ids:
        return
    studios = rechercher_studios(ids, fichier_csv.with_name(NOM_CACHE), fichier_csv.with_name(NOM_LOCAUX), refaire_vides)
    for film in films:
        imdb_id = extraire_imdb_id(film["imdb_id"])
        if imdb_id in studios:  # absent = Wikidata injoignable : on laisse la case telle quelle
            film["studio"] = studios[imdb_id]


def parser_arguments() -> argparse.Namespace:
    parseur = argparse.ArgumentParser(description="Trouve l'IMDb ID des films d'un inventaire ou d'un CSV Hallmark et complète leur fiche.")
    parseur.add_argument("fichier", type=Path, help="Inventaire (inventaire_films.py) ou CSV Hallmark (modifié sur place)")
    parseur.add_argument("--imdb-dir", type=Path, default=Path("."), help="Dossier des fichiers title.*.tsv.gz (défaut : dossier courant)")
    parseur.add_argument("--reessayer", action="store_true", help='Relance la recherche des films restés "à vérifier" sans que vous y ayez touché')
    parseur.add_argument("--sans-recherche-dans-nom", action="store_true", help="Désactive la recherche de secours dans le nom de fichier (plus rapide)")
    parseur.add_argument("--sans-studio", action="store_true", help="Ne cherche pas le studio de production (aucun accès Internet)")
    parseur.add_argument("--refaire-studios", action="store_true", help="Redemande à Wikidata les films pour lesquels aucun studio n'avait été trouvé")
    return parseur.parse_args()


def main() -> None:
    args = parser_arguments()
    if not args.fichier.is_file():
        sys.exit(f"Erreur : fichier introuvable : {args.fichier}")
    manquants = [f"{nom}.tsv.gz" for nom, etat in etat_fichiers(args.imdb_dir).items() if etat is None]
    if manquants:
        sys.exit(
            f"Erreur : fichiers IMDb introuvables dans {args.imdb_dir} : {', '.join(manquants)}.\n"
            "Téléchargez-les avec telecharger_imdb.py (ou le bouton « Télécharger » de l'interface)."
        )

    colonnes, lignes = lire_csv(args.fichier)
    source = reconnaitre_source(colonnes)
    if source is HALLMARK:  # le CSV Hallmark est le fichier de l'utilisateur : on en garde une copie intacte
        copie = args.fichier.with_name(f"{args.fichier.stem}_original{args.fichier.suffix}")
        if not copie.exists():
            shutil.copy2(args.fichier, copie)
            print(f"Copie du fichier d'origine : {copie.name}")
    nouvelles = ajouter_colonnes(colonnes, lignes, source.colonnes)

    films = [ligne for ligne in lignes if source.valide(ligne)]
    print(f"{len(films)} films dans {'l’inventaire' if source is INVENTAIRE else 'le CSV Hallmark'}.")

    # 1. Corrections et confirmations faites à la main.
    a_actualiser = {id(film) for film in films if prendre_en_compte_saisies(film, source.libelle(film))}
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
        print(f"PROGRES phases={6 if source.avec_fiche else 3}", flush=True)  # lu par l'interface graphique
        rechercher_ids(a_chercher, source, args.imdb_dir, avec_secours=not args.sans_recherche_dans_nom)
        a_actualiser |= {id(film) for film in a_chercher if film["imdb_id"]}

    if source.avec_fiche:
        # 3. Fiche complète pour tout film qui a un ID mais pas (ou plus) de fiche à jour.
        a_remplir = [
            f for f in films
            if f["imdb_id"] and (id(f) in a_actualiser or not (f["titre_fr"] or f["titre_en"] or f["annee"]))
        ]
        if a_remplir:
            if not a_chercher:
                print("PROGRES phases=3", flush=True)
            remplir_fiches(a_remplir, args.imdb_dir)
        # 4. Colonnes ajoutées après coup (genres, note, votes) : on complète sans refaire les titres.
        if COLONNES_NOUVELLES_FICHE & set(nouvelles):
            deja = {id(f) for f in a_remplir}
            en_retard = [f for f in films if f["imdb_id"] and id(f) not in deja]
            if en_retard:
                remplir_fiches(en_retard, args.imdb_dir, titres=False)
        # 5. Studios de production (Wikidata). Un ID changé à la main rend l'ancien studio caduc.
        if not args.sans_studio:
            for film in films:
                if id(film) in a_actualiser:
                    film["studio"] = ""
            remplir_studios(
                [f for f in films if f["imdb_id"] and (not f["studio"] or args.refaire_studios)],
                args.fichier, refaire_vides=args.refaire_studios,
            )

    ecrire_csv(args.fichier, colonnes, lignes)

    nb_a_verifier = sum(1 for f in films if f["statut_imdb"] == STATUT_A_VERIFIER)
    print(f"\nFichier mis à jour : {args.fichier}")
    print(f"  - {len(a_chercher)} film(s) recherché(s), {nb_corriges} correction(s) manuelle(s) prise(s) en compte")
    print(f"  - {nb_a_verifier} film(s) « {STATUT_A_VERIFIER} »")
    if source.avec_fiche:
        print(f"  - {sum(1 for f in films if f['genres'])} film(s) avec genre(s)", end="")
        print("" if args.sans_studio else f", {sum(1 for f in films if f['studio'])} avec studio")
    if nb_a_verifier:
        print("Pour chacun : corrigez imdb_id, ou écrivez « ok » dans statut_imdb pour confirmer la\nproposition. Puis relancez cette même commande.")


if __name__ == "__main__":
    main()
