# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['film_library/gui.py'],
    pathex=['film_library'],
    binaries=[],
    datas=[],
    hiddenimports=['build_inventory', 'find_imdb_ids', 'rename_films', 'manage_duplicates', 'classify', 'undo_history', 'download_imdb', 'tv_lists', 'tv_lookup'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='FilmLibrary',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
