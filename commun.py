"""Éléments partagés par tous les scripts (inventaire, IMDb, renommage, doublons, classement).

Ce fichier n'est pas à lancer : il doit simplement rester dans le même dossier
que les scripts.
"""

import csv
import gzip
import io
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

# Extensions considérées comme des fichiers vidéo.
EXTENSIONS_VIDEO = {
    ".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts", ".flv", ".webm",
}

# Langues suivies : nom affiché -> (code court utilisé dans les noms de fichiers,
# codes ISO 639-1 / 639-2 (B et T) possibles dans les fichiers vidéo).
# L'ordre de ce dictionnaire est l'ordre d'affichage. Pour suivre une langue de
# plus, il suffit d'ajouter une ligne ici.
LANGUES_CONNUES = {
    "français": ("fr", {"fr", "fra", "fre"}),
    "anglais": ("en", {"en", "eng"}),
    "allemand": ("de", {"de", "deu", "ger"}),
}

# Genres IMDb -> français (colonne genres de l'inventaire).
GENRES_FR = {
    "Action": "Action", "Adult": "Adulte", "Adventure": "Aventure", "Animation": "Animation",
    "Biography": "Biographie", "Comedy": "Comédie", "Crime": "Policier", "Documentary": "Documentaire",
    "Drama": "Drame", "Family": "Famille", "Fantasy": "Fantastique", "Film-Noir": "Film noir",
    "Game-Show": "Jeu télévisé", "History": "Histoire", "Horror": "Horreur", "Music": "Musique",
    "Musical": "Comédie musicale", "Mystery": "Mystère", "News": "Actualités", "Reality-TV": "Téléréalité",
    "Romance": "Romance", "Sci-Fi": "Science-fiction", "Short": "Court métrage", "Sport": "Sport",
    "Talk-Show": "Talk-show", "Thriller": "Thriller", "War": "Guerre", "Western": "Western",
}

# Un IMDb ID : "tt" suivi de 7 à 9 chiffres.
RE_IMDB_ID = re.compile(r"tt\d{7,9}", re.IGNORECASE)

# Dossiers de corbeille / système jamais scannés ni touchés (comparés en minuscules).
# Un film qui s'y trouve y reste. Couvre Windows, macOS, Linux et les NAS Synology / QNAP.
DOSSIERS_CORBEILLE = {
    "$recycle.bin", "recycler", "recycled", "system volume information",
    "#recycle", "@recycle", ".trash", ".trashes", ".recycle",
}

# Dans les noms de fichiers : [fr+en] = audio, [ST fr+de] = sous-titres.
PREFIXE_SOUS_TITRES = "ST"

# Statuts IMDb (colonne statut_imdb) dont l'ID est assez fiable pour renommer ou
# déplacer un film. Comparés sans accents ni casse : voir statut_utilisable().
STATUTS_UTILISABLES = {"automatique", "verifie"}


def est_video(chemin: Path) -> bool:
    return chemin.suffix.lower() in EXTENSIONS_VIDEO


def est_dossier_corbeille(nom: str) -> bool:
    """Vrai si ce nom de dossier est une corbeille (ex. $RECYCLE.BIN, .Trash-1000, #recycle)."""
    bas = nom.lower()
    return bas in DOSSIERS_CORBEILLE or bas.startswith(".trash-")


def dans_corbeille(chemin) -> bool:
    """Vrai si le chemin se trouve dans (ou est) un dossier de corbeille."""
    return any(est_dossier_corbeille(partie) for partie in Path(chemin).parts)


def supprimer_dossiers_vides(dossiers, proteges=(), limite=None, appliquer=True, retires=()) -> list[Path]:
    """Supprime les dossiers vides donnés, puis remonte tant que le dossier parent est lui aussi vide.

    - proteges : dossiers à ne jamais supprimer (destinations...).
    - limite   : dossier de la bibliothèque. Jamais supprimé, et on ne remonte pas au-dessus.
                 Sans limite, on ne supprime que les dossiers donnés (pas leurs parents).
    - appliquer=False : simulation (rien n'est supprimé). `retires` = fichiers qui vont être
                 déplacés, donc considérés comme déjà partis.
    Retourne la liste des dossiers supprimés (ou qui le seraient).
    """
    proteges = {Path(p).resolve() for p in proteges if p}
    limite = Path(limite).resolve() if limite else None
    absents = {Path(p) for p in retires}
    supprimes: list[Path] = []
    for dossier in sorted(set(dossiers), key=lambda d: len(d.parts), reverse=True):
        courant = dossier
        while True:
            try:
                reel = courant.resolve()
                if not courant.is_dir() or courant in absents or reel in proteges:
                    break
                if limite and (reel == limite or limite not in reel.parents):
                    break
                if any(enfant not in absents for enfant in courant.iterdir()):
                    break
                if appliquer:
                    courant.rmdir()
                else:
                    absents.add(courant)
            except OSError:
                break
            supprimes.append(courant)
            if limite is None:
                break
            courant = courant.parent
    return supprimes


def extraire_imdb_id(texte: str) -> str:
    """Retourne l'IMDb ID contenu dans un texte (ID seul ou URL IMDb), sinon ""."""
    trouve = RE_IMDB_ID.search(texte or "")
    return trouve.group().lower() if trouve else ""


# Lettres que la décomposition Unicode ne sait pas convertir (œ, æ, ø...) : "Cœur" doit valoir "coeur".
LIGATURES = str.maketrans({
    "œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss",
    "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D",
})


def normaliser(titre: str) -> str:
    """Minuscules, sans accents ni ponctuation : sert à comparer deux textes."""
    sans_accents = unicodedata.normalize("NFKD", titre.translate(LIGATURES)).encode("ascii", "ignore").decode()
    minuscules = sans_accents.lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", minuscules).split())


def statut_utilisable(statut: str) -> bool:
    """Vrai si le statut IMDb est "automatique" ou "vérifié" (donc pas "à vérifier")."""
    return normaliser(statut) in STATUTS_UTILISABLES


def nettoyer_nom(nom: str) -> str:
    """Retire les caractères interdits dans un nom de fichier ou de dossier.

    On évite aussi " - " et les crochets, car ils servent de séparateurs dans le
    format des noms de films (et sont relus par trouver_imdb_id.py).
    """
    nom = re.sub(r'[:"?*<>|\[\]]', "", nom)
    nom = re.sub(r"[/\\]", " ", nom)
    nom = re.sub(r"\s+-\s+", " ", nom)
    return " ".join(nom.split()).strip(". ")


def codes_langues(noms_langues: str) -> str:
    """Convertit "français, anglais" (colonne de l'inventaire) en "fr+en"."""
    codes_courts = {nom: code for nom, (code, _) in LANGUES_CONNUES.items()}
    noms = [nom.strip() for nom in noms_langues.split(",")]
    return "+".join(codes_courts[nom] for nom in noms if nom in codes_courts)


def nom_de_base(film: dict) -> str:
    """"titre fr - titre en (année) S01E04" : le nom d'un film sans langues ni extension.

    `film` est une ligne de l'inventaire (colonnes titre_fr, titre_en, annee, episode).
    """
    titres = [nettoyer_nom(titre) for titre in (film["titre_fr"], film["titre_en"]) if titre]

    # Pas de doublon "X - X" quand les deux titres sont identiques.
    if len(titres) == 2 and normaliser(titres[0]) == normaliser(titres[1]):
        titres = titres[:1]

    nom = " - ".join(titres)
    if film["annee"]:
        nom += f" ({film['annee']})"
    if film.get("episode"):  # épisode de série : évite que tous les épisodes aient le même nom
        nom += f" {film['episode']}"
    return nom


def construire_nom(film: dict, extension: str) -> str:
    """Nom standard : "titre fr - titre en (année) [langues audio] [ST sous-titres].ext"."""
    nom = nom_de_base(film)
    audio = codes_langues(film["langues_audio"])
    sous_titres = codes_langues(film["sous_titres"])
    if audio:
        nom += f" [{audio}]"
    if sous_titres:
        nom += f" [{PREFIXE_SOUS_TITRES} {sous_titres}]"
    return nom + extension


def chemin_libre(dossier: Path, nom: str, actuel: Path | None = None, reserves=()) -> Path:
    """Retourne dossier/nom, ou dossier/"nom (2)", "nom (3)"... si ce chemin est déjà pris.

    Un chemin est pris s'il figure dans `reserves` (noms déjà attribués pendant cette
    exécution) ou s'il existe déjà sans être le fichier `actuel` lui-même. C'est ce qui
    permet de renommer correctement des doublons au lieu de les ignorer : le premier
    garde le nom standard, les suivants reçoivent un numéro.
    """
    base, extension = Path(nom).stem, Path(nom).suffix
    numero = 1
    while True:
        candidat = dossier / (nom if numero == 1 else f"{base} ({numero}){extension}")
        existe_ailleurs = candidat.exists() and not (actuel is not None and candidat.samefile(actuel))
        if candidat not in reserves and not existe_ailleurs:
            return candidat
        numero += 1


def trouver_doublons(lignes: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """Groupes de films qui ont le même IMDb ID (et le même numéro d'épisode pour les séries).

    Seuls les films à l'ID fiable (statut "automatique" ou "vérifié") comptent, et ceux
    déjà en cours de tri par gerer_doublons.py sont ignorés. Retourne
    {(imdb_id, épisode): [lignes de l'inventaire]} pour les groupes de 2 films ou plus.
    Les langues et les sous-titres ne comptent pas : [fr] et [fr+en] sont des doublons.
    """
    groupes = defaultdict(list)
    for film in lignes:
        if film["type"] != "fichier" or not est_video(Path(film["nom"])):
            continue
        if film.get("emplacement_origine") or not statut_utilisable(film["statut_imdb"]):
            continue
        if dans_corbeille(film["chemin_complet"]):
            continue
        imdb_id = extraire_imdb_id(film["imdb_id"])
        if imdb_id:
            groupes[(imdb_id, film.get("episode", ""))].append(film)
    return {cle: films for cle, films in groupes.items() if len(films) >= 2}


def ajouter_colonnes(colonnes: list[str], lignes: list[dict], noms: list[str]) -> list[str]:
    """Ajoute (vides) les colonnes manquantes à un CSV lu en mémoire. Retourne celles qui viennent d'être créées."""
    nouvelles = [nom for nom in noms if nom not in colonnes]
    for nom in nouvelles:
        colonnes.append(nom)
        for ligne in lignes:
            ligne[nom] = ""
    return nouvelles


def est_film_a_traiter(ligne: dict) -> bool:
    """Ligne d'inventaire qui est un fichier vidéo hors corbeille (les seules que les étapes traitent)."""
    return (
        ligne.get("type") == "fichier" and est_video(Path(ligne.get("nom", "")))
        and not dans_corbeille(ligne.get("chemin_complet", ""))
    )


def lire_tsv(chemin: Path):
    """Parcourt un fichier .tsv.gz d'IMDb ligne par ligne (sans tout charger en mémoire)."""
    with gzip.open(chemin, "rt", encoding="utf-8", newline="") as fichier:
        # QUOTE_NONE : les titres IMDb contiennent des guillemets qui ne sont pas du CSV.
        yield from csv.DictReader(fichier, delimiter="\t", quoting=csv.QUOTE_NONE)


def lire_csv(chemin: Path) -> tuple[list[str], list[dict]]:
    """Lit un CSV d'inventaire, même s'il a été ré-enregistré par Excel.

    Gère l'encodage (UTF-8 ou Windows) et le séparateur (";" ou ",").
    Retourne (liste des colonnes, liste de lignes sous forme de dict).
    """
    try:
        texte = chemin.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        texte = chemin.read_text(encoding="cp1252")

    separateur = ";" if ";" in texte.split("\n", 1)[0] else ","
    lecteur = csv.DictReader(io.StringIO(texte, newline=""), delimiter=separateur)
    colonnes = list(lecteur.fieldnames or [])
    lignes = [{colonne: ligne.get(colonne) or "" for colonne in colonnes} for ligne in lecteur]
    return colonnes, lignes


def ecrire_csv(chemin: Path, colonnes: list[str], lignes: list[dict]) -> None:
    """Écrit un CSV lisible directement dans Excel en version française.

    UTF-8 avec BOM + séparateur ";". L'écriture passe par un fichier temporaire
    pour ne jamais laisser un CSV à moitié écrit.
    """
    temporaire = chemin.with_name(chemin.name + ".tmp")
    with open(temporaire, "w", newline="", encoding="utf-8-sig") as sortie:
        ecrivain = csv.DictWriter(sortie, fieldnames=colonnes, delimiter=";", extrasaction="ignore")
        ecrivain.writeheader()
        ecrivain.writerows(lignes)
    try:
        temporaire.replace(chemin)
    except PermissionError:
        temporaire.unlink(missing_ok=True)
        sys.exit(f"Erreur : impossible d'écrire {chemin}. Est-il ouvert dans Excel ? Fermez-le et relancez.")
