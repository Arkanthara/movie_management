# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The command-line tools. Each module has `main(argv)`; the first line of its docstring is its help."""

from film_library.commands import (
    download_imdb,
    duplicates,
    identify,
    inventory,
    organize,
    rename,
    tv_lists,
    tv_sites,
    undo,
)

COMMANDS = {
    "inventory": inventory,
    "download-imdb": download_imdb,
    "identify": identify,
    "rename": rename,
    "duplicates": duplicates,
    "organize": organize,
    "tv-lists": tv_lists,
    "tv-sites": tv_sites,
    "undo": undo,
}
