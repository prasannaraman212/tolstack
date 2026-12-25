# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for TolStack.   Build:  pyinstaller --noconfirm --clean tolstack.spec
#   default            -> dist/TolStack/TolStack.exe   (one folder, fast start, recommended)
#   TOLSTACK_ONEFILE=1 -> dist/TolStack.exe            (single file, slower start: unpacks to %TEMP% each run)
import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(SPECPATH)
ONEFILE = os.environ.get("TOLSTACK_ONEFILE") == "1"

datas, binaries, hiddenimports = [], [], []
for pkg in ("OCP",):                                    # OpenCascade python bindings: one big extension + shared libs
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
# NOTE: the cadquery-ocp extension is linked against VTK shared libraries, so they are a hard runtime dependency
# (PyInstaller finds and bundles them automatically; do not exclude them).
hiddenimports += collect_submodules("tolstack")
hiddenimports += ["matplotlib.backends.backend_qtagg", "matplotlib.backends.backend_agg", "mpl_toolkits.mplot3d",
                  "scipy.special._cdflib", "scipy.stats._stats_py", "openpyxl.cell._writer", "sqlite3"]
datas += [(os.path.join(ROOT, "samples"), "samples"), (os.path.join(ROOT, "README.md"), ".")]

EXCLUDES = ["tkinter", "pytest", "IPython", "pandas", "lxml", "PIL.ImageTk", "matplotlib.tests", "scipy.tests",
            "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtQuick", "PySide6.QtQml",
            "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtDesigner", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtSensors", "PySide6.QtSerialPort",
            "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtHelp", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
            "PySide6.QtPositioning", "PySide6.QtRemoteObjects", "PySide6.QtScxml"]

a = Analysis([os.path.join(ROOT, "launcher.py")], pathex=[os.path.join(ROOT, "src")], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, excludes=EXCLUDES, noarchive=False)
pyz = PYZ(a.pure)
icon = os.path.join(ROOT, "assets", "tolstack.ico")
exe_kwargs = dict(name="TolStack", debug=False, strip=False, upx=False, console=False,
                  icon=icon if (sys.platform == "win32" and os.path.exists(icon)) else None)

if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], **exe_kwargs)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **exe_kwargs)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TolStack")
