"""Studio de production d'un film (Disney, DreamWorks...), retrouvé à partir de son IMDb ID.

Les datasets IMDb ne contiennent PAS les studios. On les demande donc à Wikidata (la base
de données qui alimente Wikipédia) : chaque film y est relié à son IMDb ID (propriété P345)
et à sa ou ses sociétés de production (P272), parfois seulement à son distributeur (P750).

Pour ne pas interroger Internet à chaque fois :
    - chaque réponse est mémorisée dans un cache local (cache_studios.json) : un film déjà
      cherché n'est jamais redemandé (même quand Wikidata ne le connaît pas) ;
    - un fichier facultatif studios_locaux.csv (colonnes imdb_id;studio) permet de saisir ou
      de corriger un studio à la main. Il est prioritaire sur Wikidata et fonctionne hors ligne.

Ce fichier n'est pas à lancer : il doit simplement rester dans le même dossier que les scripts.
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from commun import extraire_imdb_id, lire_csv

URL_SPARQL = "https://query.wikidata.org/sparql"
# Wikidata demande un User-Agent qui identifie le script.
USER_AGENT = "bibliotheque-films/1.0 (usage personnel; script Python)"
TAILLE_LOT = 50       # nombre d'IMDb ID interrogés en une seule requête
PAUSE_ENTRE_LOTS = 1.0  # secondes, par politesse envers Wikidata
MAX_ESSAIS = 3
MAX_STUDIOS = 3       # un film coproduit par plus de 3 sociétés : on garde les 3 premières
SUFFIXE_DISTRIBUTEUR = " (distrib.)"  # ajouté quand Wikidata ne donne que le distributeur

NOM_CACHE = "cache_studios.json"
NOM_LOCAUX = "studios_locaux.csv"


class ReseauIndisponible(Exception):
    """Wikidata est injoignable (pas d'Internet, site en panne, accès bloqué...)."""


# --------------------------------------------------------------------------
# Wikidata
# --------------------------------------------------------------------------

def construire_requete(ids: list[str]) -> str:
    valeurs = " ".join(f'"{i}"' for i in ids)
    return f"""
SELECT ?imdb ?role ?societeLabel WHERE {{
  VALUES ?imdb {{ {valeurs} }}
  ?film wdt:P345 ?imdb .
  {{ ?film wdt:P272 ?societe . BIND("prod" AS ?role) }}
  UNION
  {{ ?film wdt:P750 ?societe . BIND("dist" AS ?role) }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "fr,en". }}
}}"""


def _envoyer(requete: str) -> dict:
    donnees = urllib.parse.urlencode({"query": requete, "format": "json"}).encode()
    demande = urllib.request.Request(
        URL_SPARQL, data=donnees,
        headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"},
    )
    derniere_erreur = None
    for essai in range(1, MAX_ESSAIS + 1):
        try:
            with urllib.request.urlopen(demande, timeout=60) as reponse:
                return json.loads(reponse.read().decode("utf-8"))
        except urllib.error.HTTPError as erreur:
            derniere_erreur = erreur
            if erreur.code not in (429, 500, 502, 503, 504):
                break  # erreur définitive (400, 403...) : inutile de réessayer
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as erreur:
            derniere_erreur = erreur
        if essai < MAX_ESSAIS:
            time.sleep(5 * essai)
    raise ReseauIndisponible(str(derniere_erreur))


def _est_identifiant_wikidata(texte: str) -> bool:
    """Sans libellé, Wikidata renvoie l'identifiant brut (Q12345) : inutilisable comme nom."""
    return len(texte) > 1 and texte[0] == "Q" and texte[1:].isdigit()


def lire_reponse(reponse: dict) -> dict[str, dict[str, list[str]]]:
    """{imdb_id: {"prod": [sociétés], "dist": [distributeurs]}} d'après la réponse de Wikidata."""
    resultat: dict[str, dict[str, list[str]]] = {}
    for ligne in reponse.get("results", {}).get("bindings", []):
        imdb_id = ligne["imdb"]["value"]
        nom = ligne.get("societeLabel", {}).get("value", "").strip()
        if not nom or _est_identifiant_wikidata(nom):
            continue
        liste = resultat.setdefault(imdb_id, {"prod": [], "dist": []})[ligne["role"]["value"]]
        if nom not in liste:
            liste.append(nom)
    return resultat


def choisir_studio(trouve: dict[str, list[str]] | None) -> str:
    """Sociétés de production si Wikidata en connaît, sinon distributeurs (signalés comme tels)."""
    if not trouve:
        return ""
    if trouve["prod"]:
        return ", ".join(trouve["prod"][:MAX_STUDIOS])
    if trouve["dist"]:
        return ", ".join(trouve["dist"][:MAX_STUDIOS]) + SUFFIXE_DISTRIBUTEUR
    return ""


# --------------------------------------------------------------------------
# Cache et fichier local
# --------------------------------------------------------------------------

def charger_cache(chemin: Path) -> dict[str, str]:
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
        return {k: str(v) for k, v in donnees.items()} if isinstance(donnees, dict) else {}
    except (OSError, ValueError):
        return {}


def sauver_cache(chemin: Path, cache: dict[str, str]) -> None:
    temporaire = chemin.with_name(chemin.name + ".tmp")
    temporaire.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    temporaire.replace(chemin)


def charger_locaux(chemin: Path) -> dict[str, str]:
    """Lit studios_locaux.csv (imdb_id;studio). Fichier absent ou illisible : aucun studio local."""
    if not chemin.is_file():
        return {}
    colonnes, lignes = lire_csv(chemin)
    if "imdb_id" not in colonnes or "studio" not in colonnes:
        print(f"Avertissement : {chemin.name} ignoré (colonnes attendues : imdb_id;studio)", file=sys.stderr)
        return {}
    return {
        extraire_imdb_id(ligne["imdb_id"]): ligne["studio"].strip()
        for ligne in lignes if extraire_imdb_id(ligne["imdb_id"]) and ligne["studio"].strip()
    }


# --------------------------------------------------------------------------
# Point d'entrée
# --------------------------------------------------------------------------

def rechercher_studios(
    ids: set[str], fichier_cache: Path, fichier_locaux: Path, refaire_vides: bool = False
) -> dict[str, str]:
    """Retourne {imdb_id: studio} pour les IDs demandés (chaîne vide si inconnu).

    Ordre : fichier local, puis cache, puis Wikidata. refaire_vides=True redemande à Wikidata
    les films du cache pour lesquels rien n'avait été trouvé.
    Si Wikidata est injoignable, les IDs restants sont simplement absents du résultat
    (et ne sont pas mis en cache : ils seront retentés à la prochaine exécution).
    """
    locaux = charger_locaux(fichier_locaux)
    cache = charger_cache(fichier_cache)

    resultat = {i: locaux[i] for i in ids if i in locaux}
    a_interroger = sorted(
        i for i in ids
        if i not in resultat and (i not in cache or (refaire_vides and not cache[i]))
    )
    for i in ids:
        if i not in resultat and i in cache and i not in a_interroger:
            resultat[i] = cache[i]

    if a_interroger:
        print(f"Studios : {len(a_interroger)} film(s) à demander à Wikidata...")
    nb_lots = (len(a_interroger) + TAILLE_LOT - 1) // TAILLE_LOT
    for numero in range(nb_lots):
        lot = a_interroger[numero * TAILLE_LOT:(numero + 1) * TAILLE_LOT]
        try:
            trouves = lire_reponse(_envoyer(construire_requete(lot)))
        except ReseauIndisponible as erreur:
            print(
                f"Avertissement : Wikidata injoignable ({erreur}). Studios non récupérés pour "
                f"{len(a_interroger) - numero * TAILLE_LOT} film(s) ; relancez plus tard.",
                file=sys.stderr,
            )
            break
        for imdb_id in lot:
            cache[imdb_id] = resultat[imdb_id] = choisir_studio(trouves.get(imdb_id))
        sauver_cache(fichier_cache, cache)  # sauvegarde après chaque lot : rien n'est perdu si on interrompt
        print(f"Studios : {min((numero + 1) * TAILLE_LOT, len(a_interroger))}/{len(a_interroger)}")
        if numero + 1 < nb_lots:
            time.sleep(PAUSE_ENTRE_LOTS)
    return resultat
