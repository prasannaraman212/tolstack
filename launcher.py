"""Entry script for PyInstaller (keeps the package imports absolute)."""
import multiprocessing

from tolstack.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
