"""Interface translations. English is the source language and the default; French is available in the GUI only.

Usage: tr("Some English text") returns the text in the current language. Placeholders use str.format:
tr("{count} film(s)", count=3). To add a language, add a dictionary like FRENCH and register it in
LANGUAGES / TRANSLATIONS. A text without translation is simply shown in English.
"""

LANGUAGES = {"en": "English", "fr": "Français"}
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


from i18n_fr import FRENCH  # noqa: E402  (the French dictionary lives in its own file)

TRANSLATIONS = {"fr": FRENCH}
