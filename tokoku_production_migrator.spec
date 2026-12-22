# -*- mode: python ; coding: utf-8 -*-
import sys
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

project_root = os.path.abspath('.')
ICON_PATH = os.path.join(project_root, "desktop", "assets", "app_icon.ico")

datas = []
if os.path.exists(os.path.join(project_root, 'desktop', 'assets')):
    datas.append(('desktop/assets', 'desktop/assets'))
if os.path.exists(os.path.join(project_root, '.env.example')):
    datas.append(('.env.example', '.'))

hiddenimports = [
    'pymysql',
    'pymysql.cursors',
    'openpyxl',
    'openpyxl.styles',
    'openpyxl.utils',
    'sqlalchemy',
    'sqlalchemy.orm',
    'sqlalchemy.engine',
    'sqlalchemy.dialects.mysql',
    'sqlalchemy.dialects.sqlite',
    'sqlite3',
    'bcrypt',
    'pydantic',
    'dotenv',
    'tools.backup_db',
    'cryptography',
    'tkinter',
    'tkinter.ttk',
    'tkinter.messagebox',
    'tkinter.scrolledtext',
    'tkinter.filedialog',
]

hiddenimports += collect_submodules('migration_tools')
hiddenimports += collect_submodules('app')

a = Analysis(
    [os.path.join('migration_tools', 'run_production_migrator.py')],
    pathex=[project_root],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', 'tests', 'cv2', 'edge_tts'],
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
    name='Migrasi_Database_Produksi_TOKOKU',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=False,
    icon=ICON_PATH if os.path.exists(ICON_PATH) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Migrasi_Database_Produksi_TOKOKU',
)
