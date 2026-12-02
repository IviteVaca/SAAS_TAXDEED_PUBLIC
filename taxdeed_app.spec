# -*- mode: python ; coding: utf-8 -*-
import os, sys
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

block_cipher = None

# todos los submodulos de taxdeed
hiddenimports = collect_submodules('taxdeed')
hiddenimports += [
    'PIL', 'PIL.Image', 'PIL.ImageTk', 'PIL.ImageGrab',
    'requests', 'openpyxl', 'psutil', 'tkcalendar',
    'babel.numbers',
    'selenium', 'undetected_chromedriver',
    'folium',
    'sqlite3',
    'bs4', 'beautifulsoup4',
    'reportlab', 'reportlab.lib', 'reportlab.platypus', 'reportlab.graphics',
]

# datos de tkcalendar (necesita locale data de babel)
datas = collect_data_files('babel')
datas += collect_data_files('tkcalendar')
datas += collect_data_files('reportlab')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'scipy', 'pandas', 'IPython', 'notebook'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TaxDeed',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='TaxDeed',
)
