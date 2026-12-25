"""Local SQLite cache for tolerance tables (works offline, survives restarts)."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def app_data_dir() -> Path:
    r"""``%APPDATA%\TolStack`` on Windows, ``~/.local/share/tolstack`` elsewhere.
    Override with the ``TOLSTACK_HOME`` environment variable (used by the tests)."""
    override = os.environ.get("TOLSTACK_HOME")
    if override:
        return Path(override)
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) / "TolStack"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "tolstack"


@dataclass(frozen=True)
class CachedTable:
    name: str
    data: dict[str, Any]
    origin: str            # "remote" | "builtin" | "user"
    url: str | None
    fetched_at: float


class TableCache:
    """Tiny key/value store: table name -> JSON document + provenance."""

    def __init__(self, path: str | Path | None = None) -> None:
        if path is None:
            path = app_data_dir() / "tolerance_cache.sqlite"
        self.path = Path(path) if str(path) != ":memory:" else path
        if isinstance(self.path, Path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS tables (name TEXT PRIMARY KEY, data TEXT NOT NULL, "
                         "origin TEXT NOT NULL, url TEXT, fetched_at REAL NOT NULL)")
        self._db.commit()

    def get(self, name: str) -> CachedTable | None:
        with self._lock:
            row = self._db.execute("SELECT data, origin, url, fetched_at FROM tables WHERE name=?", (name,)).fetchone()
        if row is None:
            return None
        try:
            return CachedTable(name, json.loads(row[0]), row[1], row[2], row[3])
        except json.JSONDecodeError:   # corrupt entry -> treat as a miss
            self.delete(name)
            return None

    def put(self, name: str, data: dict[str, Any], origin: str, url: str | None = None,
            fetched_at: float | None = None) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO tables(name, data, origin, url, fetched_at) VALUES (?,?,?,?,?)",
                             (name, json.dumps(data), origin, url, time.time() if fetched_at is None else fetched_at))
            self._db.commit()

    def delete(self, name: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tables WHERE name=?", (name,))
            self._db.commit()

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tables")
            self._db.commit()

    def names(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT name FROM tables ORDER BY name")]

    def close(self) -> None:
        with self._lock:
            self._db.close()
