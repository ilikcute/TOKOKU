# -*- mode: python ; coding: utf-8 -*-
import sys
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

PROJECT_ROOT = os.path.abspath(SPECPATH)
ICON_PATH = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")

# 1. Data files
datas = []
# CustomTkinter themes and assets
datas += collect_data_files('customtkinter')
# ttkbootstrap themes and assets
datas += collect_data_files('ttkbootstrap')
# Desktop assets (icons, images)
datas += [('desktop/assets', 'desktop/assets')]
# App templates & static vendor assets
if os.path.exists(os.path.join(PROJECT_ROOT, 'app', 'templates')):
    datas += [('app/templates', 'app/templates')]
if os.path.exists(os.path.join(PROJECT_ROOT, 'app', 'static')):
    datas += [('app/static', 'app/static')]
# Station config example
if os.path.exists(os.path.join(PROJECT_ROOT, 'station_config.example.json')):
    datas += [('station_config.example.json', '.')]
if os.path.exists(os.path.join(PROJECT_ROOT, '.env.example')):
    datas += [('.env.example', '.')]

# 2. Hidden imports
hiddenimports = [
    'uvicorn',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
    'uvicorn.lifespan.off',
    'fastapi',
    'starlette',
    'pydantic',
    'python_multipart',
    'multipart',
    'sqlalchemy',
    'sqlalchemy.orm',
    'sqlalchemy.dialects.mysql',
    'sqlalchemy.dialects.sqlite',
    'pymysql',
    'pymysql.cursors',
    'bcrypt',
    'jwt',
    'customtkinter',
    'ttkbootstrap',
    'PIL',
    'PIL.Image',
    'PIL.ImageTk',
    'openpyxl',
    'openpyxl.styles',
    'openpyxl.utils',
    'qrcode',
    'qrcode.image.pil',
    'tkinter',
    'tkinter.ttk',
    'tkinter.messagebox',
    'tkinter.filedialog',
    'tkinter.colorchooser',
    'winreg',
    'multiprocessing',
    'requests',
    'httpx',
    'dotenv',
    'cryptography',
    'sqlite3',
    'cv2',
    'numpy',
    'main',
]

# Dynamically add runtime tools only (exclude offline dev/wizard/tutorial modules)
_EXCLUDED_TOOLS = {
    'tools.build_all_distributions',
    'tools.encrypt_telegram_token',
    'tools.generate_routing_map',
    'tools.installer_common',
    'tools.record_tutorials',
    'tools.server_installer_wizard',
    'tools.test_printers_io',
    'tools.tutorial_pages',
    'tools.tutorial_pages_a',
    'tools.tutorial_pages_b',
    'tools.tutorial_seed',
    'tools.tutorial_studio',
}
hiddenimports += collect_submodules('desktop')
hiddenimports += collect_submodules('app')
hiddenimports += [m for m in collect_submodules('tools') if m not in _EXCLUDED_TOOLS]

a = Analysis(
    ['desktop_app.py'],
    pathex=[PROJECT_ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', 'tests', 'edge_tts'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TOKOKU_POS',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON_PATH if os.path.exists(ICON_PATH) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='TOKOKU_POS',
)
