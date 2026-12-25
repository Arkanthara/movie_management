# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""Run one command of the application in the background and hand its output to the interface."""

import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

from film_library.gui.session import FROZEN, PACKAGE

PUMP_INTERVAL_MS = 60
MAX_LINES_PER_PUMP = 400  # keep the window responsive under a flood of output


def python_executable() -> str:
    """python.exe rather than pythonw.exe, which has no output."""
    executable = Path(sys.executable)
    console_version = executable.with_name("python.exe")
    if executable.name.lower() == "pythonw.exe" and console_version.exists():
        return str(console_version)
    return str(executable)


def command_line(arguments: list[str]) -> list[str]:
    if FROZEN:  # the executable is its own interpreter
        return [sys.executable, *arguments]
    return [python_executable(), "-u", str(PACKAGE / "__main__.py"), *arguments]


def environment() -> dict:
    path = os.pathsep.join(filter(None, [str(PACKAGE.parent), os.environ.get("PYTHONPATH")]))
    return dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONPATH=path)


class Runner:
    """One command at a time. The callbacks are called in the thread of the interface."""

    def __init__(self, root, on_line, on_exit, on_tick):
        self.root, self.on_line, self.on_exit, self.on_tick = root, on_line, on_exit, on_tick
        self.queue: queue.Queue = queue.Queue()
        self.process: subprocess.Popen | None = None
        self.interrupted = False
        self._pump()

    @property
    def busy(self) -> bool:
        return self.process is not None

    def start(self, arguments: list[str], cwd: Path) -> None:
        """Raises OSError if the process cannot be started."""
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        self.process = subprocess.Popen(
            command_line(arguments),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=str(cwd),
            env=environment(),
            **options,
        )
        self.interrupted = False
        threading.Thread(target=self._read, args=(self.process,), daemon=True).start()

    def can_stop(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def stop(self) -> None:
        """Raises OSError if the process cannot be stopped."""
        self.process.terminate()
        self.interrupted = True

    def _read(self, process: subprocess.Popen) -> None:
        try:
            for line in process.stdout:
                self.queue.put(("line", line.rstrip("\r\n")))
        except OSError as error:
            self.queue.put(("line", f"Output reader error: {error}"))
        finally:
            self.queue.put(("end", process.wait()))

    def _pump(self) -> None:
        try:
            for _ in range(MAX_LINES_PER_PUMP):
                kind, value = self.queue.get_nowait()
                if kind == "line":
                    self.on_line(value)
                else:
                    self.process = None
                    self.on_exit(value)
        except queue.Empty:
            pass
        if self.busy:
            self.on_tick()
        self.root.after(PUMP_INTERVAL_MS, self._pump)
