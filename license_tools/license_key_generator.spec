# -*- mode: python ; coding: utf-8 -*-
import os

# Base paths
PROJECT_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON_PATH = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")

dev_cfg_path = os.path.join(SPECPATH, ".dev_config.json")
# Jangan pernah membundel .dev_config.json (berisi private key Ed25519) ke dalam EXE distribusi
datas_list = []

a = Analysis(
    ['license_key_generator.py'],
    pathex=[
        PROJECT_ROOT,
        os.path.join(PROJECT_ROOT, "desktop"),
        SPECPATH
    ],
    binaries=[],
    datas=datas_list,
    hiddenimports=[
        'desktop',
        'desktop.license_core',
        'openpyxl',
        'openpyxl.styles',
        'tkinter',
        'tkinter.ttk',
        'tkinter.messagebox',
        'tkinter.filedialog'
    ],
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
    name='TOKOKU_License_Generator',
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
    icon=ICON_PATH if os.path.exists(ICON_PATH) else None,
)
