# -*- mode: python ; coding: utf-8 -*-
# Build: pyinstaller desktop/ai_reporting.spec --noconfirm --clean  (run from repo root, via desktop/build.ps1)
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

REPO_ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(REPO_ROOT))  # pathex is only applied inside Analysis; collect_submodules runs before it

CLIENT_DIST = REPO_ROOT / 'client' / 'dist'
if not (CLIENT_DIST / 'index.html').is_file():
    raise SystemExit(f'Missing {CLIENT_DIST / "index.html"}: run "npm --prefix client run build" first')

server_modules = collect_submodules('server.app')
assert 'server.app.main' in server_modules, 'collect_submodules(server.app) found nothing: check REPO_ROOT on sys.path'

datas = [
    (str(CLIENT_DIST), 'client_dist'),
    *[(str(p), 'templates') for p in (REPO_ROOT / 'server' / 'storage' / 'templates').glob('*.xlsx')],
    (str(REPO_ROOT / 'server' / 'storage' / 'fixtures'), 'fixtures'),
]

hiddenimports = [
    'server.app.main',
    'dotenv',
    'uvicorn.logging',
    'uvicorn.loops.auto',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan.on',
    'pydantic_settings',
    'sqlalchemy.sql.default_comparator',
    'webview.platforms.edgechromium',
    'clr',
    'pythonnet',
    *server_modules,
]

a = Analysis(
    ['launcher.py'],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AI-Reporting-Agent',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX can corrupt the .NET DLLs pywebview/pythonnet load
    console=False,
    icon=os.path.join(SPECPATH, 'app.ico'),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='AI-Reporting-Agent',
)
