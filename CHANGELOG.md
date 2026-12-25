# Changelog

This project follows [Semantic Versioning](https://semver.org/).

## [1.0.0]

### Changed

- The nine scripts are now one application with commands. Options are unchanged:

  | Before | Now (`python -m film_library` or `film-library`, then) |
  |---|---|
  | `python gui.py` | nothing (or `gui`) |
  | `build_inventory.py` | `inventory` |
  | `download_imdb.py` | `download-imdb` |
  | `find_imdb_ids.py` | `identify` |
  | `rename_films.py` | `rename` |
  | `manage_duplicates.py` | `duplicates` |
  | `classify.py` | `organize` |
  | `tv_lists.py` | `tv-lists` |
  | `tv_lookup.py` | `tv-sites` |
  | `undo_history.py` | `undo` |

- The code is a package split into `core`, `web`, `commands` and `gui` layers.
- `Launch_GUI.bat` is at the root of the repository.

### Added

- "About" window (version, license, data sources), `--version`, installation with `pip`.
- License headers, third-party notices, linting and a wider test suite.

### Fixed

- The order chosen for the title languages is kept after a restart.
- A history chosen with "Other file…" from the inventory folder is listed and selected.
- The mouse wheel scrolls the step panels on Linux and macOS.
- Buttons stay disabled while the second Wikipedia list downloads.
- No error when a folder is chosen for classification while the inventory field is empty.
- Two different titles in non-Latin scripts are no longer merged in a file name.
- A film matching two entries of a TV list now always gets the same one.
- Two French translations that were missing.
