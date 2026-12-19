"""Analyse du nom d'un fichier vidéo : quel titre, quelle année, quel épisode chercher dans IMDb.

Ce fichier n'est pas à lancer : il est utilisé par trouver_imdb_id.py.

Noms reconnus : en plus des noms propres (« Inception (2010).mkv »), le « bruit » ajouté par les sites de
replay et YouTube est ignoré (« Coup de Cœur en Campagne _ TF1+.mp4 », « ... # Film complet en Français HD »).
Tout ce qui suit un séparateur « _ », « # » ou « | » entouré d'espaces est écarté. Un épisode de série
(« Le cœur a ses raisons - S01 E04 - Le choix _ TF1+.mp4 ») donne le titre de la série et le numéro d'épisode.
"""

import re
from pathlib import Path
from typing import NamedTuple

from commun import normaliser

# Recherche d'un titre à l'intérieur du nom de fichier (secours quand la recherche stricte échoue).
MAX_MOTS_NOM = 20       # seuls les 20 premiers mots du nom sont examinés (le titre est en général au début)
MAX_MOTS_TITRE = 8      # longueur maximale d'un titre cherché, en mots
MIN_LETTRES_MOT_SEUL = 4  # un titre d'un seul mot doit faire au moins 4 lettres ("Inception" oui, "It" non)
# Mots qui, seuls, ne forment pas un titre (vocabulaire des sites de replay / YouTube).
MOTS_BRUIT = {
    "film", "complet", "francais", "en", "hd", "full", "movie", "tf1", "replay", "romance",
    "vf", "vostfr", "episode", "partie", "saison",
}

# Repère le début des mentions techniques dans un nom de fichier (qualité, codec, source...).
RE_MOTS_TECHNIQUES = re.compile(
    r"\b(?:\d{3,4}p|4k|uhd|blu-?ray|brrip|bdrip|web-?rip|web-?dl|dvdrip|hdtv|hdrip|hd"
    r"|[xh] ?26[45]|hevc|xvid|remux|multi|vostfr|truefrench|subfrench"
    r"|film complet|t[ée]l[ée]film|en fran[cç]ais|full movie|tf1\+?|6play)(?!\w)",
    re.IGNORECASE,
)
# Séparateur entre le titre et le "bruit" ajouté par les sites de replay / YouTube :
# " _ TF1+", " # Film complet en Français HD", " | M6", " #romance".
# Les "_" collés aux mots (L_Apprenti_Sorcier) ne sont pas concernés.
RE_SEPARATEUR_SITE = re.compile(r"\s+[_#|]+(?:\s+|$)|\s+#\w+")
# Numéro d'épisode : "S01 E04", "S01E04", "1x04".
RE_EPISODE = re.compile(r"\bS(\d{1,2})[\s._-]*E(\d{1,3})\b|\b(\d{1,2})x(\d{2})\b", re.IGNORECASE)
RE_ANNEE = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
RE_CROCHETS = re.compile(r"\[[^\]]*\]")  # ex. [fr+en]
RE_SEPARATEUR_TITRES = re.compile(r"\s+-\s+")  # " - " entre deux titres
CARACTERES_DECORATIFS = " ()[]-"


# --------------------------------------------------------------------------
class NomAnalyse(NamedTuple):
    """Ce que l'on sait chercher pour un film : titres, années, épisode."""
    titres: list[str]            # titres à essayer, dans l'ordre
    annees: tuple[int, ...]      # années probables (vide si inconnue)
    episode: str                 # "S01E04" si le fichier est un épisode de série, sinon ""


def analyser_nom(nom_fichier: str) -> NomAnalyse:
    """Extrait les titres possibles, l'année probable et l'éventuel numéro d'épisode d'un nom de fichier.

    "Inception.2010.1080p.BluRay.x264-GRP.mkv"          -> titres ["Inception"], années (2010,)
    "Coup de Cœur en Campagne _ TF1+.mp4"               -> titres ["Coup de Cœur en Campagne"]
    "Romance par Accident # Film complet.mp4"           -> titres ["Romance par Accident"]
    "Le cœur a ses raisons - S01 E04 - Le choix _ TF1+" -> titres ["Le cœur a ses raisons"], épisode "S01E04"

    Format "titre français - titre anglais - programme TV (année) [langues]" :
    on retourne le titre complet, puis le titre français et le titre anglais
    (les deux premiers morceaux séparés par " - "). Le 3e morceau (nom du
    programme TV) est ignoré.
    """
    nom = Path(nom_fichier).stem
    # Tout ce qui suit " _ ", " # " ou " | " est du bruit de site (TF1+, "Film complet"...).
    texte = RE_SEPARATEUR_SITE.split(nom, maxsplit=1)[0].strip() or nom
    texte = re.sub(r"[._]", " ", texte)

    # Épisode de série : le titre cherché est celui qui précède le numéro d'épisode.
    episode = ""
    marque = RE_EPISODE.search(texte)
    if marque and texte[: marque.start()].strip(CARACTERES_DECORATIFS):
        saison = marque.group(1) or marque.group(3)
        numero = marque.group(2) or marque.group(4)
        episode = f"S{int(saison):02d}E{int(numero):02d}"
        texte = texte[: marque.start()]

    annee = None
    annees = list(RE_ANNEE.finditer(texte))
    # On prend la dernière année, sauf si elle constitue tout le titre (ex. "1917.mkv").
    if annees and texte[: annees[-1].start()].strip(CARACTERES_DECORATIFS):
        annee = int(annees[-1].group())
        texte = texte[: annees[-1].start()]

    mots_techniques = RE_MOTS_TECHNIQUES.search(texte)
    if mots_techniques and texte[: mots_techniques.start()].strip(CARACTERES_DECORATIFS):
        texte = texte[: mots_techniques.start()]

    titre_complet = RE_CROCHETS.sub(" ", texte).strip(CARACTERES_DECORATIFS)
    morceaux = [m.strip(CARACTERES_DECORATIFS) for m in RE_SEPARATEUR_TITRES.split(titre_complet)]

    titres = [titre_complet]
    if len(morceaux) > 1:
        titres += morceaux[:2]
    return NomAnalyse([titre for titre in titres if titre], (annee,) if annee else (), episode)


def ngrammes_du_nom(nom_fichier: str) -> list[str]:
    """Toutes les suites de mots du nom de fichier, de la plus longue à la plus courte.

    "Inception_blabla_h34..lkjf.mp4" -> ["inception blabla h34 lkjf", ..., "inception", ...]
    À longueur égale, la suite la plus proche du début passe en premier. Un titre d'un seul
    mot n'est accepté qu'en tête de nom (sinon "love" ou "home" au milieu d'un nom ferait
    trouver n'importe quoi).
    """
    mots = normaliser(Path(nom_fichier).stem).split()[:MAX_MOTS_NOM]
    suites = []
    for debut in range(len(mots)):
        for longueur in range(1, min(MAX_MOTS_TITRE, len(mots) - debut) + 1):
            suite = mots[debut:debut + longueur]
            if all(mot in MOTS_BRUIT for mot in suite):
                continue
            if longueur == 1 and (debut > 0 or len(suite[0]) < MIN_LETTRES_MOT_SEUL):
                continue
            suites.append((longueur, debut, " ".join(suite)))
    suites.sort(key=lambda suite: (-suite[0], suite[1]))
    return [texte for _, _, texte in suites]
