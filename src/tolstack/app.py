"""Application entry point:  python -m tolstack [file.step | session.tsproj]

Also the entry point of the standalone exe.  Extra switches:
  --selftest [--out DIR] [--offscreen] [--no-gui]   run the built-in self-test and exit (0 = all good)
  --version
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    ap = argparse.ArgumentParser(prog="TolStack", description="Tolerance stack-up application")
    ap.add_argument("files", nargs="*", help=".step/.stp or .tsproj files to open")
    ap.add_argument("--selftest", action="store_true", help="run the built-in self-test and exit")
    ap.add_argument("--out", help="output folder of the self-test")
    ap.add_argument("--offscreen", action="store_true", help="run Qt without a display (CI / headless self-test)")
    ap.add_argument("--no-gui", action="store_true", help="self-test without the Qt window step")
    ap.add_argument("--version", action="store_true")
    args, qt_args = ap.parse_known_args(argv[1:])

    if args.version:
        print(f"TolStack {__version__}")
        return 0
    if args.offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    if args.selftest:
        from .selftest import run
        return run(args.out, with_gui=not args.no_gui)

    from PySide6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([argv[0], *qt_args])
    app.setApplicationName("TolStack")
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    for arg in args.files:
        p = Path(arg)
        if p.suffix.lower() in (".step", ".stp"):
            win.load_step(p)
        elif p.suffix.lower() in (".tsproj", ".json"):
            win.open_session(p)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
