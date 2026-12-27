# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Interface translations. English is the source language; a text without translation stays in English.

tr("{count} film(s)", count=3) translates, then fills the placeholders. To add a language, add a
dictionary like the one of french.py and register it in LANGUAGES and TRANSLATIONS.
"""

from film_library.gui.french import FRENCH

LANGUAGES = {"en": "English", "fr": "Français"}
TRANSLATIONS = {"fr": FRENCH}
_current = "en"


def set_language(code: str) -> None:
    global _current
    _current = code if code in LANGUAGES else "en"


def get_language() -> str:
    return _current


def tr(text: str, **values) -> str:
    """Translate `text` into the current language, then fill in the {placeholders}."""
    translated = TRANSLATIONS.get(_current, {}).get(text, text)
    return translated.format(**values) if values else translated
