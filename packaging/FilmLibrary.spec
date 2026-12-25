# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
# Standalone executable: python -m PyInstaller --noconfirm --clean packaging/FilmLibrary.spec
import os

ROOT = os.path.join(SPECPATH, os.pardir)

a = Analysis(
    [os.path.join(ROOT, "film_library", "__main__.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, name), ".") for name in ("LICENSE", "THIRD_PARTY_NOTICES.md")],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="FilmLibrary", console=False, upx=True)
