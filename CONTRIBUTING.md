# Contributing

Python 3.10+, standard library only at run time.

```bash
python -m unittest                  # tests (the interface tests need a display)
pip install ruff
ruff check . && ruff format .       # lint and format, checked by CI
```

To build the standalone application (on the system it targets, PyInstaller does not cross-compile):

```bash
pip install pyinstaller
python -m PyInstaller --noconfirm --clean packaging/FilmLibrary.spec    # result in dist/
```

## Where is what

```text
film_library/
  __main__.py     single entry point: interface or command
  core/           the logic: naming, inventory, files, IMDb datasets, classification rules and plan
  web/            Wikidata, Wikipedia, TV channel websites, polite HTTP client
  commands/       one module per command: arguments, messages, file operations
  gui/            app.py (window), panels.py and organize.py (one panel per step), dialogs.py,
                  widgets.py, progress.py, runner.py, session.py (settings), french.py
tests/
packaging/        PyInstaller configuration
```

Dependencies only go downwards (`gui` → `commands` → `web` → `core`), which the tests check. The interface
never changes films itself: it runs a command in a subprocess and shows its output, so every feature also
works from a terminal.

## Common changes

| To... | Edit |
|---|---|
| add a command | a module in `commands/` with `main(argv)`, then `commands/__init__.py` |
| add a step to the interface | a `Panel` subclass, then `STEPS` in `gui/app.py` |
| track another audio or subtitle language | `KNOWN_LANGUAGES` in `core/naming.py` |
| change the default studios or categories | `DEFAULTS` in `core/rules.py` |
| translate the interface | copy `gui/french.py`, then register it in `gui/i18n.py` |
| add a Hallmark programming code | `PROGRAMMING_CODES` in `web/wikipedia.py` |

## Rules

- Anything that moves or renames files previews by default and writes a history that `undo` understands.
- Keep tests offline, and add one for every behaviour change.
- Start each source file with the two SPDX lines found in the others. Contributions are accepted under the
  [MIT License](LICENSE).

## Release

Update `__version__` in `film_library/__init__.py` and `CHANGELOG.md`, then push a tag such as `v1.0.0`.
GitHub Actions builds the Windows and Linux executables and publishes the release.
