# Film Library Tools

A set of Python scripts, with a graphical interface, to take care of a library of film files:

1. **Inventory** the video files (audio languages and subtitles included) in a CSV.
2. Find each film's **IMDb ID**, titles, year, genres, rating and production company.
3. **Rename** files to one standard format.
4. Sort out the **duplicates**.
5. **Organize** the films into folders: by studio (Disney Channel movies are told apart from other Disney films), by genre (with priorities), as **TV movies** (Hallmark, Reel One Entertainment, Johnson Production Group...), or any combination.

Every step that touches your files has a **preview** (nothing is changed) and writes a **history** that lets you **undo** it.

File name format (selected IMDb titles, year, then audio and subtitle tags):

```text
French title - English title (year) [audio languages] [SUB subtitle languages].ext
```

In the Rename step, choose IMDb title languages in filename order and whether to include the year. For example, French + English gives `French title - English title (year)`, and French + English + German adds the German title. A title language does not depend on the video's audio tracks. If IMDb has no title in a chosen language for one film, that title is skipped. Audio and subtitle tags still come from the video.

Programs, messages and documentation are in English. The graphical interface can be switched to **French** (selector at the top right).

## Quick start

1. Install **Python 3.10+** (nothing else to `pip install`: only the standard library is used) and **FFmpeg** (`ffprobe` is used by step 1):
   Linux `sudo apt install ffmpeg` · macOS `brew install ffmpeg` · Windows `winget install ffmpeg`.
2. Start the interface: enter the `film_library` folder and double-click `Launch_GUI.bat` (Windows) or run `python3 gui.py`.
3. Fill in the three fields at the top (films folder, inventory CSV, folder for the IMDb datasets), then follow the steps from 1 to 5. In step 2, the **Download / update** button fetches the IMDb datasets (about 1 GB, once).

Keep the Python files inside `film_library` together. The inventory, IMDb datasets, and configuration files can live in the folders you choose in the interface.

## The IMDb datasets

Three of the files of <https://datasets.imdbws.com/> are needed (the other four are useless here): `title.basics` (titles, years, genres), `title.akas` (French and English titles) and `title.ratings` (rating, votes). Use the interface button, or:

```
python download_imdb.py ./imdb                  # downloads what is missing
python download_imdb.py ./imdb --max-age 30     # also downloads again what is older than 30 days
```

IMDb provides these files for personal, non-commercial use. They stay compressed (`.tsv.gz`).

## Steps (command line)

Every script has `--help`. The GUI runs exactly these commands.

### 1 · Inventory — `build_inventory.py`

```
python build_inventory.py /path/to/films -o films.csv              # create
python build_inventory.py /path/to/films -o films.csv --update     # update
python build_inventory.py --clean -o films.csv                     # keep only films in an existing CSV
```

Lists the **video files** (sub-folders included; recycle bins are ignored) with their audio and subtitle languages (via `ffprobe`). Folders and non-video files are not listed. An existing CSV is never overwritten by accident: use `--update` or `--overwrite`.

**Update** brings the CSV up to date without losing your work: deleted films are removed, new files are added (only they are analysed), a file you moved by hand (same name and size) keeps its IMDb ID, everything else is kept. If the folder is empty or missing (unplugged disk?) nothing is modified. **Clean** removes from an old CSV everything that is not a film (folders, `.nfo`/`.srt`/`.jpg` files, recycle-bin content) without scanning the disk.

### 2 · IMDb IDs — `find_imdb_ids.py`

```
python find_imdb_ids.py films.csv --imdb-dir ./imdb
```

Finds the IMDb ID of every film from its file name and fills `imdb_id`, `imdb_status`, `title_fr`, `title_en`, all IMDb title alternatives, `year`, `genres`, `rating`, `votes`, `studio`.

`imdb_status` is `automatic` (single match), `to check` (the script hesitates: its best proposal is in `imdb_id`, other candidates in `other_candidates`, the reason in `reason`) or `verified` (checked or fixed by you). **To fix a film**: edit `imdb_id` (an ID or an IMDb URL), or write `ok` in `imdb_status` to confirm the proposal, then run the command again. Only `automatic` and `verified` films are renamed or moved.

The IMDb files are streamed rather than loaded into memory. When searching IDs, the metadata from the index is reused to avoid rescanning `title.basics` and `title.ratings` to fill records. The interface keeps dataset-reading details out of the console, advances the progress bar by the amount of data scanned, and shows an approximate remaining time once there is enough progress to estimate it. `title.akas.tsv.gz` can take several minutes and may still need a second scan to collect all title alternatives. Use **Stop** in the interface to interrupt a run instead of closing the window.

File names are understood even when messy: technical words (`1080p`, `BluRay`...), site noise (`... _ TF1+`), episode numbers (`S01E04`), `French title - English title (2015)` and **`French title (English title).mp4`** are all handled. A TV episode receives the ID of its series (`to check`). A direct-to-video release is searched after films and TV movies. Search uses the parsed title(s) only; it does not search arbitrary word sequences in the filename. Options: `--retry`, `--no-studio`.

**Studio.** IMDb's datasets contain no production company, so it is asked to **Wikidata** (Internet needed, once per film, answers kept in `studios_cache.json`). For TV films the network that first aired them ("Hallmark Channel", "Disney Channel") is added in front of the production companies. To enter or fix one by hand, create `local_studios.csv` (`imdb_id;studio`): it has priority. `--refresh-studios` asks Wikidata again for every film (useful to get the networks on an inventory made by an older version).

### 3 · Rename — `rename_films.py`

```
python rename_films.py films.csv            # preview
python rename_films.py films.csv --apply
```

Choose the title languages and their order in the Rename panel; the choice is saved with the GUI settings. French and English titles are taken from the inventory. Other language titles are read from IMDb's `title.akas.tsv.gz` in the configured IMDb datasets folder. Two files that would get the same name are numbered `(2)`, `(3)`... instead of overwriting each other. The subtitle tag (`SUB`) can be changed with `SUBTITLE_TAG` in `common.py`.

### 4 · Duplicates — `manage_duplicates.py`

Two films are duplicates when they share an IMDb ID (languages do not matter). `gather` moves all copies side by side into `<root>/_Duplicates/<film>/`; you delete the versions you do not want; `restore` puts the kept versions back where they came from.

```
python manage_duplicates.py gather films.csv --root /path/to/films --apply
python manage_duplicates.py restore films.csv --apply
```

### 5 · Organize — `classify.py`

```
python classify.py template classification.json         # example configuration
python classify.py list films.csv --min-films 10         # studios, genres and combinations of YOUR inventory
python classify.py run films.csv --root /path/to/films   # preview
python classify.py run films.csv --root /path/to/films --apply
python classify.py run films.csv --root /path/to/films --source /path/to/films/Classic  # only this folder
```

All settings for the whole library live in `classification.json` next to the inventory. In the interface, leave **Classify only this folder** empty to classify all films. To reclassify one folder (for example `Classic` or `TV Movies`), choose it there; only files inside it are considered, and its rules are kept separately in `classification_<folder>.json` with separate ambiguity choices. **The interface fills these files with lists and buttons (no typing of rules)**, but they are plain JSON and can be edited by hand.

#### Standard mode: by studio and/or by genre

Result: `<Studio>/<Movies or Series>/<Category>/`. The studio level and the category level are independent: use only one, or both.

* **Studios.** You define *groups* ("Disney" = Walt Disney Pictures + Pixar + Marvel...), selecting studios from the ones found in your inventory (with at least N films). You do **not** have to group everything: for the other studios (or films without a known studio) choose between *leave in place*, *by genre only* (no studio folder), or *a folder such as "Other studios"*.
* **Categories.** Each category has a name, a set of genres, a match mode (*any of* these genres, or *all of them* = a combination such as Comedy + Romance) and a **priority**. A film goes to its matching category of **strongest priority** (1 = strongest). If several categories share that priority, the film is **ambiguous**: you are asked which one to use (or the first one of your list is taken, if you prefer). By default, combinations get priority 1 and single genres priority 2, and "Animation" has priority 1, so an animated film goes to *Animation* automatically and an Action + Adventure film to *Action-Adventure* rather than *Action* or *Adventure*. Change any priority to taste.
* **Ambiguous films** are grouped by genre combination in the interface: one choice settles the whole group and is remembered (`classification_choices.json`); you can still make exceptions film by film.
* **Great classics.** Films with at least N votes **and** a rating of at least R get the genre **`Classic`** written into the `genres` column of your inventory (and it is removed from the others when you change the thresholds). Use it like any other genre, e.g. a *Classics* category with priority 1, or *Classic + Animation*.

#### Studios of origin: Disney Channel, Hallmark, Reel One...

Where a film comes from is decided from several sources, **in this order**:

1. **The Wikipedia lists** (`tv_lists.py`): the *Hallmark Channel Original Movies* list (with the seasonal programming of each film) and the *Disney Channel original films* list. A film found in a list is treated as having the studio "Hallmark" / "Disney Channel". This is how *High School Musical* (whose production companies are Salty Pictures and First Street Films) is told apart from the other Disney films: the studio group **Disney Channel** is more specific than **Disney**, so it wins automatically (the group with the longest matching name wins, wherever it is in your list).
2. **The channel websites** (`tv_lookup.py`), for the films that could be Hallmark or Reel One TV movies but are not in a list: **hallmarkchannel.com first** (`https://www.hallmarkchannel.com/christmas-under-wraps` answers: Hallmark), **then studiotf1america.com** (`https://www.studiotf1america.com/programming/the-boxer-and-the-butterfly/` answers: Reel One Entertainment). A film on both sites (*We Met in December*) is Hallmark. The English title makes the web address. Only films that can be such TV movies are asked: IMDb type `tvMovie`, not in a list, not an episode, and whose studio is **not a major one** (Universal, Warner Bros, Disney... the list is editable with the *Major studios* button). The result goes into the `tv_production` column. The sites and their order are `site_checks` in the configuration.
3. **The studio column** (Wikidata, including the network): *Johnson Production Group* for instance.

**Being kind to the websites (you will not get blocked).** Every request goes through one polite client (`http_polite.py`): one request every 2 seconds at most (a little random jitter), `robots.txt` read and obeyed, "429 Too many requests" answered by waiting the `Retry-After` delay and slowing down, and a clean stop after repeated refusals (a 403 stops at once). **Every answer, including "not found", is cached** (`tv_sites_cache.json`), so a film is never asked twice, at most 300 requests are sent per run, and a run that stopped continues where it stopped the next time. Wikipedia pages are cached on disk for a week and only real pages are downloaded (redirects excluded: they were the cause of "429 Too Many Requests" in a previous version).

```
python tv_lists.py fetch hallmark -o hallmark_movies.csv        # Hallmark list (title, year, seasonal programming, series)
python tv_lists.py fetch disney -o disney_channel_movies.csv    # Disney Channel list
python tv_lookup.py check films.csv --dry-run                   # which films would be looked up (no request)
python tv_lookup.py check films.csv                             # ask the channel websites
```

The lists can also be your own CSV (a `title` column is enough; `year`, `series`, `seasonal_programming`, `imdb_id` are used if present). Films are matched by IMDb ID if the list has one, otherwise by title (English or French) and year (+/- 1). Hallmark codes the script does not know are reported: add them to `PROGRAMMING_CODES` in `tv_lists.py`.

#### TV movies

For romantic TV movies from **Hallmark**, **Reel One Entertainment**, **Johnson Production Group**... (the list of productions is editable). Either the **TV movies mode** (only TV movies are organized; other films stay, or go to a folder of your choice) or *keep TV movies apart* in standard mode. Layout:

```
TV Movies/Hallmark/Countdown to Christmas/Film.mkv        film found in the Hallmark list with a seasonal programming
TV Movies/Hallmark/Series/Garage Sale Mystery/Film.mkv    film of a series
TV Movies/Reel One Entertainment/Romance/Film.mkv         other productions (and Hallmark films without a list entry): sorted by genre, with your categories
```

* The production is the first one of your list that matches (so keep **Hallmark above Reel One**).
* **Without the Hallmark list**, Hallmark films are sorted by genre like the other productions.
* **Small series.** Films of a series go to `Series/<name>/`; for the series you tick in the interface, films are sorted by seasonal programming like stand-alone films.

### Go back — `undo_history.py`

```
python undo_history.py rename_history_<date>.csv --inventory films.csv            # preview
python undo_history.py classification_history_<date>.csv --inventory films.csv --apply
```

Understands the histories of renaming, organizing, duplicates (`gather` and `restore`), and of a previous undo (an undo can be undone).

## Inventory columns

| Column | Filled by | Meaning |
|---|---|---|
| `name`, `folder`, `full_path`, `size_mb` | step 1 | The file. |
| `audio_languages`, `other_audio_languages`, `subtitles`, `other_subtitles` | step 1 | Tracked languages (French, English, German: `KNOWN_LANGUAGES` in `common.py`) and the others. |
| `imdb_id`, `imdb_status`, `previous_imdb_id`, `reason`, `other_candidates` | step 2 | The match and its control columns. |
| `episode`, `title_fr`, `title_en`, `title_aliases`, `year`, `imdb_type` | step 2 | `S01E04` for an episode; preferred titles, all IMDb title alternatives by language, year and IMDb type (`movie`, `tvMovie`, `video`...). |
| `genres`, `rating`, `votes` | step 2 | IMDb genres (English, plus `Classic`), rating and number of votes. |
| `studio` | step 2 | Network and production companies (Wikidata); `(distrib.)` marks a distributor-only answer. |
| `tv_production` | `tv_lookup.py` | `Hallmark` or `Reel One Entertainment` when a channel website knows the film. |
| `origin_path` | step 4 | Original location of a film being sorted as a duplicate. |
| `classification_folder` | step 5 | Folder chosen for the film. |

Inventories made by the earlier French-language version (French column names and values, genres in French) are **upgraded automatically** when read.

## Project layout

| File | Role |
|---|---|
| `build_inventory.py`, `find_imdb_ids.py`, `rename_films.py`, `manage_duplicates.py`, `classify.py`, `undo_history.py` | The steps. |
| `download_imdb.py`, `tv_lists.py`, `tv_lookup.py`, `http_polite.py` | Download the IMDb datasets / the Wikipedia lists; ask the channel websites; polite HTTP client shared by both. |
| `gui.py`, `gui_dialogs.py`, `gui_widgets.py`, `i18n.py`, `i18n_fr.py` | Graphical interface; `i18n_fr.py` is the French translation. |
| `classification.py`, `imdb_data.py`, `filename_parser.py`, `studios.py`, `common.py` | Shared code (rules, IMDb reading, file names, Wikidata, utilities). |

**Adding a language** to the interface: copy `i18n_fr.py` to `i18n_xx.py`, translate the values, and register the language in `i18n.py` (`LANGUAGES` and `TRANSLATIONS`).

## Limits and troubleshooting

* **Matching quality.** A wrong IMDb ID puts a film in the wrong folder. Previews and the `to check` status exist for that: look at them.
* **Studios** come from Wikidata and are not known for every film; genres are IMDb's.
* **Wikipedia lists.** The parser follows the current structure of the Wikipedia pages; if it ever stops working (`no movie found`), use your own CSV. Hallmark programming blocks are identified through the codes written after the titles.
* **"Wikipedia is limiting the requests"**: nothing is lost, the pages already downloaded are cached; run the command again in a few minutes.
* **Channel websites** may change their web addresses or block automated visits: the check then finds nothing (or stops on a 403) and the other sources still work. Addresses are the `site_checks` of the configuration.
* **Excel.** Close the CSV before running a step ("cannot write ... Is it open in Excel?").
* **`already exists` (step 1)**: use `--update` (keeps your work) or `--overwrite`.
* **IMDb files not found**: use the *Download* button or `download_imdb.py`.
* **`classification.json is not valid JSON`**: a comma or quote is missing; fix it or delete the file to start again.
* Recycle bins (`$RECYCLE.BIN`, `.Trash*`, `#recycle`...) are never scanned and their content is never touched.

## Standalone downloads

GitHub Actions builds a standalone GUI for 64-bit Windows and Linux when code is pushed and for every version tag (`v*`). Download the matching artifact from the Actions run, or the matching asset from the GitHub release. The Windows build is `FilmLibrary-windows-x64.exe`; the Linux build is `FilmLibrary-linux-x64` (make it executable with `chmod +x` if needed).

The standalone app does not need Python. **FFmpeg must still be installed** and `ffprobe` must be available on `PATH` for inventory audio and subtitle detection. IMDb and TV-list downloads need an Internet connection. The app stores its GUI settings in your user configuration folder; your film library, inventory, and IMDb datasets stay in the locations you choose.

For source use, enter `film_library` and run `python gui.py` (or double-click `Launch_GUI.bat` on Windows). The executable is built from the same source and retains the project license included with the release.

### Build an executable locally

Install Python 3.10 or newer and PyInstaller on the build computer. Build from the repository root so PyInstaller can find `FilmLibrary.spec`:

```bash
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean FilmLibrary.spec
```

The executable is written to `dist/`: `FilmLibrary.exe` on Windows or `FilmLibrary` on Linux. On Linux, run `chmod +x dist/FilmLibrary` if the executable bit is missing. Build on each target operating system; PyInstaller does not cross-compile Windows and Linux executables. The app still needs FFmpeg/`ffprobe` at runtime.

## Contributing and development

The code targets Python 3.10+ and uses only the standard library at runtime. Tests use Python's built-in `unittest` runner:

```bash
python -m unittest discover -s tests -v
python -m compileall -q film_library tests
```

Please add a regression test for behavior changes. Keep network-dependent tests mocked or offline so the suite is reliable. Pull requests run the test suite and build the Windows and Linux executables in GitHub Actions. A release is published by pushing a version tag, for example `v1.0.0`.

The project is distributed under the MIT License in [`LICENSE`](LICENSE). Please retain its copyright and license notice in copies and substantial portions.
