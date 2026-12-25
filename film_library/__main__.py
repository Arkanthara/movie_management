# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Single entry point of the application and of the standalone executables.

python -m film_library                       open the graphical interface
python -m film_library <command> [options]   run one tool (see --help)
"""

import os
import sys

from film_library import __version__
from film_library.commands import COMMANDS


def usage() -> str:
    lines = [
        f"usage: film-library [command] [options]    (version {__version__})",
        "",
        "Without a command: open the interface.",
    ]
    lines += ["", "Commands (add --help for their options):"]
    lines += [f"  {name:15} {module.__doc__.splitlines()[0]}" for name, module in COMMANDS.items()]
    return "\n".join(lines)


def main() -> None:
    name, *arguments = sys.argv[1:] or ["gui"]
    if name == "gui":
        from film_library.gui.app import run

        run()
        return
    # PyInstaller's windowed executable has no console streams: reconnect the pipes given by the interface.
    for stream, descriptor in (("stdout", 1), ("stderr", 2)):
        if getattr(sys, stream) is None:
            setattr(sys, stream, os.fdopen(descriptor, "w", encoding="utf-8", buffering=1, closefd=False))
    if name in ("-h", "--help"):
        print(usage())
    elif name == "--version":
        print(__version__)
    elif name in COMMANDS:
        COMMANDS[name].main(arguments)
    else:
        sys.exit(f"Unknown command: {name}\n\n{usage()}")


if __name__ == "__main__":
    main()
