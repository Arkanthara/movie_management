# Film Library Tools

A set of Python scripts, with a graphical interface, to take care of a library of film files:

1. **Inventory** the video files (audio languages and subtitles included) in a CSV.
2. Find each film's **IMDb ID**, titles, year, genres, rating and production company.
3. **Rename** files to one standard format.
4. Sort out the **duplicates**.
5. **Organize** the films into folders: by studio, by genre (with priorities), as **TV movies** (Hallmark, Reel One Entertainment, Johnson Production Group...), or any combination.

Every step that touches your files has a **preview** (nothing is changed) and writes a **history** that lets you **undo** it.

File name format:

```
French title - English title (year) [audio languages] [SUB subtitle languages].ext
Le Parrain - The Godfather (1972) [fr+en] [SUB fr+de].mkv
```

Programs, messages and documentation are in English. The graphical interface can be switched to **French** (selector at the top right).

## Quick start

1. Install **Python 3.10+** (nothing else to `pip install`: only the standard library is used) and **FFmpeg** (`ffprobe` is used by step 1):
   Linux `sudo apt install ffmpeg` · macOS `brew install ffmpeg` · Windows `winget install ffmpeg`.
2. Start the interface: double-click `Launch_GUI.bat` (Windows) or run `python3 gui.py`.
3. Fill in the three fields at the top (films folder, inventory CSV, folder for the IMDb datasets), then follow the steps from 1 to 5. In step 2, the **Download / update** button fetches the IMDb datasets (about 1 GB, once).

Keep all the files of this project in the same folder.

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

Finds the IMDb ID of every film from its file name and fills `imdb_id`, `imdb_status`, `title_fr`, `title_en`, `year`, `genres`, `rating`, `votes`, `studio`.

`imdb_status` is `automatic` (single match), `to check` (the script hesitates: its best proposal is in `imdb_id`, other candidates in `other_candidates`, the reason in `reason`) or `verified` (checked or fixed by you). **To fix a film**: edit `imdb_id` (an ID or an IMDb URL), or write `ok` in `imdb_status` to confirm the proposal, then run the command again. Only `automatic` and `verified` films are renamed or moved.

File names are understood even when messy: technical words (`1080p`, `BluRay`...), site noise (`... _ TF1+`), episode numbers (`S01E04`), `French title - English title (2015)` and **`French title (English title).mp4`** are all handled. A TV episode receives the ID of its series (`to check`). A direct-to-video release is searched after films and TV movies. Options: `--retry`, `--no-name-search` (skip the fallback that tries every word sequence of the name), `--no-studio`.

**Studio.** IMDb's datasets contain no production company, so it is asked to **Wikidata** (Internet needed, once per film, answers kept in `studios_cache.json`). To enter or fix one by hand, create `local_studios.csv` (`imdb_id;studio`): it has priority.

### 3 · Rename — `rename_films.py`

```
python rename_films.py films.csv            # preview
python rename_films.py films.csv --apply
```

Two files that would get the same name are numbered `(2)`, `(3)`... instead of overwriting each other. The subtitle tag (`SUB`) can be changed with `SUBTITLE_TAG` in `common.py`.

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
```

All settings live in `classification.json` next to the inventory. **The interface fills it for you with lists and buttons (no typing of rules)**, but it is plain JSON and can be edited by hand.

#### Standard mode: by studio and/or by genre

Result: `<Studio>/<Movies or Series>/<Category>/`. The studio level and the category level are independent: use only one, or both.

* **Studios.** You define *groups* ("Disney" = Walt Disney Pictures + Pixar + Marvel...), selecting studios from the ones found in your inventory (with at least N films). You do **not** have to group everything: for the other studios (or films without a known studio) choose between *leave in place*, *by genre only* (no studio folder), or *a folder such as "Other studios"*.
* **Categories.** Each category has a name, a set of genres, a match mode (*any of* these genres, or *all of them* = a combination such as Comedy + Romance) and a **priority**. A film goes to its matching category of **strongest priority** (1 = strongest). If several categories share that priority, the film is **ambiguous**: you are asked which one to use (or the first one of your list is taken, if you prefer). By default, combinations get priority 1 and single genres priority 2, and "Animation" has priority 1, so an animated film goes to *Animation* automatically and an Action + Adventure film to *Action-Adventure* rather than *Action* or *Adventure*. Change any priority to taste.
* **Ambiguous films** are grouped by genre combination in the interface: one choice settles the whole group and is remembered (`classification_choices.json`); you can still make exceptions film by film.
* **Great classics.** Films with at least N votes **and** a rating of at least R get the genre **`Classic`** written into the `genres` column of your inventory (and it is removed from the others when you change the thresholds). Use it like any other genre, e.g. a *Classics* category with priority 1, or *Classic + Animation*.

#### TV movies

For romantic TV movies from **Hallmark**, **Reel One Entertainment**, **Johnson Production Group**... (list of productions editable). Either the **TV movies mode** (only TV movies are organized; other films stay, or go to a folder of your choice) or *keep TV movies apart* in standard mode. Layout:

```
TV Movies/Hallmark/Countdown to Christmas/Film.mkv        film found in the Hallmark list with a seasonal programming
TV Movies/Hallmark/Series/Garage Sale Mystery/Film.mkv    film of a series
TV Movies/Reel One Entertainment/Romance/Film.mkv         other productions: sorted by genre, with your categories
```

* A film is a TV movie of production *X* when its **studio** (Wikidata) matches the production, or, for Hallmark, when it is in the **Hallmark list**.
* **The Hallmark list.** `python hallmark_list.py fetch -o hallmark_movies.csv` (or the *Download from Wikipedia* button) downloads the list of Hallmark Channel original movies from Wikipedia: the article *List of Hallmark Channel Original Movies* and its period sub-pages (found through the Wikipedia API) give the title, year and a code that identifies the seasonal programming (*Countdown to Christmas*, *Summer Nights*...). Films of your inventory are matched by IMDb ID if the list has one, otherwise by title (English or French) and year. **Without a list**, Hallmark films are sorted by genre like the other productions. You can also use your own CSV (a `title` column is enough; `year`, `series`, `seasonal_programming`, `imdb_id` are used if present). Codes the script does not know are reported: add them to `PROGRAMMING_CODES` in `hallmark_list.py`.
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
| `episode`, `title_fr`, `title_en`, `year` | step 2 | `S01E04` for an episode; titles and year from IMDb. |
| `genres`, `rating`, `votes` | step 2 | IMDb genres (English, plus `Classic`), rating and number of votes. |
| `studio` | step 2 | Production company (Wikidata); `(distrib.)` marks a distributor-only answer. |
| `origin_path` | step 4 | Original location of a film being sorted as a duplicate. |
| `classification_folder` | step 5 | Folder chosen for the film. |

Inventories made by the earlier French-language version (French column names and values, genres in French) are **upgraded automatically** when read.

## Project layout

| File | Role |
|---|---|
| `build_inventory.py`, `find_imdb_ids.py`, `rename_films.py`, `manage_duplicates.py`, `classify.py`, `undo_history.py` | The steps. |
| `download_imdb.py`, `hallmark_list.py` | Download the IMDb datasets / the Hallmark list. |
| `gui.py`, `gui_dialogs.py`, `gui_widgets.py`, `i18n.py`, `i18n_fr.py` | Graphical interface; `i18n_fr.py` is the French translation. |
| `classification.py`, `imdb_data.py`, `filename_parser.py`, `studios.py`, `common.py` | Shared code (rules, IMDb reading, file names, Wikidata, utilities). |

**Adding a language** to the interface: copy `i18n_fr.py` to `i18n_xx.py`, translate the values, and register the language in `i18n.py` (`LANGUAGES` and `TRANSLATIONS`).

## Limits and troubleshooting

* **Matching quality.** A wrong IMDb ID puts a film in the wrong folder. Previews and the `to check` status exist for that: look at them.
* **Studios** come from Wikidata and are not known for every film; genres are IMDb's.
* **Hallmark list from Wikipedia.** The parser follows the current structure of the Wikipedia pages; if it ever stops working (`no movie found`), use your own CSV. Programming blocks are identified through the codes written after the titles.
* **Excel.** Close the CSV before running a step ("cannot write ... Is it open in Excel?").
* **`already exists` (step 1)**: use `--update` (keeps your work) or `--overwrite`.
* **IMDb files not found**: use the *Download* button or `download_imdb.py`.
* **`classification.json is not valid JSON`**: a comma or quote is missing; fix it or delete the file to start again.
* Recycle bins (`$RECYCLE.BIN`, `.Trash*`, `#recycle`...) are never scanned and their content is never touched.
