# Film Library

[![Test and build](https://github.com/Arkanthara/movie_management/actions/workflows/ci.yml/badge.svg)](https://github.com/Arkanthara/movie_management/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Take care of a collection of film files, from a graphical interface (English or French) or a terminal.

![The application](docs/screenshot.png)

1. **Inventory** the video files, with their audio languages and subtitles, in a CSV.
2. **Identify** each film on IMDb: titles, year, genres, rating, production company.
3. **Rename** to one format: `French title - English title (year) [fr+en] [SUB fr].mkv`.
4. Sort out the **duplicates**.
5. **Organize** into folders by studio, genre or TV movie production (Hallmark, Reel One...).

Every step that touches your files can be **previewed**, and writes a history that lets you **undo** it.

## Install

**Standalone application (Windows, Linux).** Download it from the
[releases](https://github.com/Arkanthara/movie_management/releases); Python is not needed.

**From the sources.** With [Python](https://www.python.org/downloads/) 3.10 or newer (no other package needed):

```bash
git clone https://github.com/Arkanthara/movie_management.git
cd movie_management
python -m film_library          # Windows: you can double-click Launch_GUI.bat
```

`pip install .` also provides the `film-library` command.

**In both cases, install FFmpeg** (the inventory uses `ffprobe`): `sudo apt install ffmpeg` on Linux,
`brew install ffmpeg` on macOS, `winget install ffmpeg` on Windows.

## Use

Fill in the three fields at the top (films folder, inventory CSV, IMDb datasets folder), then follow the steps
from 1 to 5. In step 2, **Download / update** fetches the IMDb datasets (about 1 GB, once).

The same from a terminal:

```bash
python -m film_library download-imdb ./imdb
python -m film_library inventory /path/to/films -o films.csv
python -m film_library identify films.csv --imdb-dir ./imdb
python -m film_library rename films.csv            # preview; add --apply to rename
```

## Documentation

- [User guide](docs/user-guide.md): every step and option, inventory columns, troubleshooting.
- [Contributing](CONTRIBUTING.md): code layout, tests, releases.
- [Changelog](CHANGELOG.md)

## License

[MIT](LICENSE), Copyright (c) 2026 Michel Jean Joseph Donnet.

The licenses of reused and bundled components, and the terms of the data the application downloads (the IMDb
datasets are for **personal, non-commercial use**), are in the [third-party notices](THIRD_PARTY_NOTICES.md).
