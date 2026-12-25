"""Optional web source for tolerance tables.

The app never needs the network: built-in tables are always available.  If you
host (or find) JSON tables that follow the schema documented in the README you
can point the app at them with environment variables::

    TOLSTACK_URL_ISO286   = https://example.org/iso286.json
    TOLSTACK_URL_ISO2768  = https://example.org/iso2768.json

Fetched tables are validated, then cached in SQLite and reused offline.
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable


class RemoteFetchError(RuntimeError):
    """Network or format problem while fetching a table."""


Fetcher = Callable[[str, float], dict[str, Any]]


def fetch_json(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """Download and parse a JSON document (stdlib only)."""
    req = urllib.request.Request(url, headers={"User-Agent": "TolStack/0.1", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:     # noqa: S310 - user-configured URL
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # urllib raises many different types
        raise RemoteFetchError(f"{url}: {exc}") from exc


@dataclass
class RemoteConfig:
    urls: dict[str, str] = field(default_factory=dict)     # table name -> URL
    timeout: float = 5.0

    @classmethod
    def from_env(cls) -> "RemoteConfig":
        urls = {name: os.environ[f"TOLSTACK_URL_{name.upper()}"]
                for name in ("iso286", "iso2768", "drawing_general") if os.environ.get(f"TOLSTACK_URL_{name.upper()}")}
        return cls(urls=urls)


_REQUIRED = {
    "iso286": ("ranges", "IT", "shaft_es", "shaft_ei"),
    "iso2768": ("linear", "radius"),
    "drawing_general": ("values",),
}


def validate_table(name: str, data: Any) -> None:
    """Raise :class:`RemoteFetchError` unless *data* looks like the expected table."""
    if not isinstance(data, dict):
        raise RemoteFetchError(f"{name}: not a JSON object")
    if data.get("schema") != f"tolstack.{name}.v1":
        raise RemoteFetchError(f"{name}: unexpected schema {data.get('schema')!r} (need 'tolstack.{name}.v1')")
    missing = [k for k in _REQUIRED[name] if k not in data]
    if missing:
        raise RemoteFetchError(f"{name}: missing keys {missing}")
