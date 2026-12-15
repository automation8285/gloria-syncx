# PyInstaller spec: one windowed app (no console), used for both Windows and macOS.
import sys
from pathlib import Path

root = Path(SPECPATH).parent
icon = None
if sys.platform == "win32":
    icon = str(root / "assets" / "syncx.ico")
elif sys.platform == "darwin":
    icon = str(root / "assets" / "syncx.icns")

a = Analysis([str(root / "packaging" / "launch.py")], pathex=[str(root / "src")],
             hiddenimports=["watchdog.observers"], excludes=["tkinter"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SyncX", console=False,
          icon=icon if icon and Path(icon).exists() else None)
coll = COLLECT(exe, a.binaries, a.datas, name="SyncX")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Gloria Sync Manager.app", icon=icon if icon and Path(icon).exists() else None,
                 bundle_identifier="in.gloriaworld.syncx",
                 info_plist={"CFBundleShortVersionString": "3.0.1", "NSHighResolutionCapable": True,
                             "LSMinimumSystemVersion": "11.0"})
