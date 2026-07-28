# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH).parent
vendor = root / "packaging" / "vendor"
demo = root / "packaging" / "staging" / "demo_data"

datas = [
    (str(root / "db_schema.sql"), "."),
    (str(root / "assets" / "app.ico"), "assets"),
    (str(root / "assets" / "app-icon.png"), "assets"),
    (str(root / "scripts" / "extract_pdf_text.mjs"), "scripts"),
    (str(root / "scripts" / "ocr_images_windows.ps1"), "scripts"),
]
if demo.is_dir():
    datas.append((str(demo), "demo_data"))
if vendor.is_dir():
    datas.append((str(vendor), "tools"))

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=["tkinterweb", "ttkbootstrap", "pystray", "pystray._win32"],
    excludes=["PySide6", "PyQt5", "PyQt6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name="本地成本台账系统", console=False,
    icon=str(root / "assets" / "app.ico") if (root / "assets" / "app.ico").is_file() else None,
    version=str(root / "packaging" / "version_info.txt"),
)
coll = COLLECT(
    exe, a.binaries, a.datas, strip=False, upx=False,
    name="本地成本台账系统",
)
