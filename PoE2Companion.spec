# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

webview_datas, webview_binaries, webview_hiddenimports = collect_all("webview")
pythonnet_datas, pythonnet_binaries, pythonnet_hiddenimports = collect_all("pythonnet")
clr_datas, clr_binaries, clr_hiddenimports = collect_all("clr_loader")

datas = [
    ("build_seed_data", "seed_data"),
    ("poe2_companion/app_icon.ico", "."),
] + webview_datas + pythonnet_datas + clr_datas

binaries = webview_binaries + pythonnet_binaries + clr_binaries

hiddenimports = [
    "poe2_companion.webview_capture",
    "poe2_companion.tooltip_ocr_watcher",
    "poe2_companion.crafting_engine",
    "poe2_companion.ui_crafting_tab",
    "poe2_companion.session_tracker",
    "poe2_companion.loot_filter_gen",
    "poe2_companion.phase_progress",
    "poe2_companion.uniques_db",
    "poe2_companion.ui_build_paperdoll",
    "poe2_companion.ui_character_hub",
    "poe2_companion.sound_fx",
    "poe2_companion.economy_cache",
    "poe2_companion.es_en_translator",
    "poe2_companion.update_checker",
    "poe2_companion.ui_dashboard_tab",
    "poe2_companion.ui_market_tab",
    "poe2_companion.ui_builds_tab",
    "poe2_companion.ui_settings_tab",
    "bottle",
    "proxy_tools",
    "psutil",
] + webview_hiddenimports + pythonnet_hiddenimports + clr_hiddenimports

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "unittest", "test", "pytest", "matplotlib", "scipy", "pandas",
        "numpy", "PIL", "Pillow", "networkx", "yaml",
        "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
        "PySide6.QtWebEngineCore", "PySide6.QtMultimedia",
        "PySide6.QtSql", "PySide6.QtPdf", "PySide6.Qt3DCore",
    ],
    noarchive=False,
    optimize=0,
)

# Excluir DLLs pesadas que PoE 2 Companion no utiliza (software GL + QtNetwork)
_EXCLUDED_BINS = {"opengl32sw.dll", "qt6network.dll", "qtnetwork.pyd"}
a.binaries = [
    entry for entry in a.binaries
    if entry[0].replace("\\", "/").rsplit("/", 1)[-1].lower() not in _EXCLUDED_BINS
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PoE2Companion",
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
    icon="poe2_companion/app_icon.ico",
    version="version_info.txt",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="PoE2Companion",
)
