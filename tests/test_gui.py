# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""The interface builds, translates and runs a command. Skipped without tkinter or a display."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import tkinter as tk

    tk.Tk().destroy()
    AVAILABLE = True
except Exception:
    AVAILABLE = False


class Recorder(dict):
    """A translation dictionary remembering the texts asked for and not found."""

    def __init__(self, translations):
        super().__init__(translations)
        self.missing = set()

    def get(self, text, default=None):
        if text not in self:
            self.missing.add(text)
        return super().get(text, default)


@unittest.skipUnless(AVAILABLE, "needs tkinter and a display")
class GuiTests(unittest.TestCase):
    def setUp(self):
        from film_library.gui import i18n, session
        from film_library.gui.app import Application

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        settings = {"csv": str(self.folder / "films.csv"), "language": "fr"}
        (self.folder / "gui_settings.json").write_text(json.dumps(settings))
        self.translations = Recorder(i18n.TRANSLATIONS["fr"])
        for patcher in (
            patch.object(session, "DATA_FOLDER", self.folder),
            patch.dict(i18n.TRANSLATIONS, fr=self.translations),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(i18n.set_language, "en")
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.app = Application(self.root)

    def test_every_text_of_the_window_is_translated(self):
        for step in self.app.panels:
            self.app.select_step(step)
            self.root.update()
        self.assertEqual(self.translations.missing - {"Hallmark", "Disney Channel"}, set())

    def test_language_switch_rebuilds_the_window(self):
        self.app.settings.language.set("en")
        self.root.update()
        self.assertEqual(self.app.tile_captions["films"].cget("text"), "films")

    def test_runs_a_command_and_shows_its_output(self):
        self.app.run("inventory", ["--version"])
        deadline = time.time() + 30
        while self.app.runner.busy and time.time() < deadline:
            self.root.update()
            time.sleep(0.02)
        self.root.update()
        from film_library import __version__

        self.assertIn(__version__, self.app.console.text.get("1.0", "end"))
        self.assertEqual(self.app.settings.statuses["inventory"], "ok")


if __name__ == "__main__":
    unittest.main()
