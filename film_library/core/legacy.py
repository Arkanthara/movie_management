# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Upgrade of the CSV files written by older versions (French column names and values)."""

COLUMNS = {
    "dossier": "folder", "nom": "name", "chemin_complet": "full_path", "taille_mo": "size_mb",
    "langues_audio": "audio_languages", "autres_langues_audio": "other_audio_languages",
    "sous_titres": "subtitles", "autres_sous_titres": "other_subtitles", "statut_imdb": "imdb_status",
    "imdb_id_precedent": "previous_imdb_id", "raison": "reason", "autres_candidats": "other_candidates",
    "titre_fr": "title_fr", "titre_en": "title_en", "annee": "year", "emplacement_origine": "origin_path",
    "note": "rating", "dossier_classement": "classification_folder", "ancien_chemin": "old_path",
    "nouveau_chemin": "new_path", "depuis": "from", "vers": "to", "fichier": "file", "chemin_origine": "origin_path",
    "emplacement_actuel": "current_path", "dossier_origine": "origin_folder",
}  # fmt: skip
VALUES = {
    "imdb_status": {"automatique": "automatic", "à vérifier": "to check", "vérifié": "verified"},
    "type": {"fichier": "file", "dossier": "folder"},
    "action": {"remis": "restored", "supprimé": "deleted"},
}
LANGUAGES = {"français": "French", "anglais": "English", "allemand": "German", "indéterminée": "undetermined"}
LANGUAGE_COLUMNS = ("audio_languages", "other_audio_languages", "subtitles", "other_subtitles")
GENRES = {
    "Aventure": "Adventure", "Biographie": "Biography", "Comédie": "Comedy", "Policier": "Crime",
    "Documentaire": "Documentary", "Drame": "Drama", "Famille": "Family", "Fantastique": "Fantasy",
    "Film noir": "Film-Noir", "Jeu télévisé": "Game-Show", "Histoire": "History", "Horreur": "Horror",
    "Musique": "Music", "Comédie musicale": "Musical", "Mystère": "Mystery", "Actualités": "News",
    "Téléréalité": "Reality-TV", "Science-fiction": "Sci-Fi", "Court métrage": "Short", "Guerre": "War",
    "Adulte": "Adult", "Classique": "Classic",
}  # fmt: skip


def _translate(text: str, table: dict[str, str]) -> str:
    return ", ".join(table.get(part.strip(), part.strip()) for part in text.split(","))


def upgrade(columns: list[str], rows: list[dict]) -> tuple[list[str], list[dict]]:
    """Current English column names and values. Files that are already current come out unchanged."""
    if not (set(columns) & (COLUMNS.keys() | {"imdb_status", "type", "genres"})):
        return columns, rows
    upgraded = []
    for old_row in rows:
        row = {COLUMNS.get(column, column): value for column, value in old_row.items()}
        for column, values in VALUES.items():
            if row.get(column) in values:
                row[column] = values[row[column]]
        tables = {"genres": GENRES, **dict.fromkeys(LANGUAGE_COLUMNS, LANGUAGES)}
        for column, table in tables.items():
            if row.get(column):
                row[column] = _translate(row[column], table)
        upgraded.append(row)
    return [COLUMNS.get(column, column) for column in columns], upgraded
