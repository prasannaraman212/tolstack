"""Slice 2 - tolerance lookup service.

``ToleranceService.resolve(nominal_mm, "H7")`` returns a :class:`ToleranceResult`
with upper/lower deviation, tolerance band and provenance.  Table access order:

    local cache  ->  remote JSON (if a URL is configured and we are online)
                 ->  built-in tables (always available, saved to the cache)

Every resolved result can be replaced by a manual override
(``result.override(upper, lower)`` or ``resolve(..., override=(upper, lower))``).
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

from . import iso286, iso2768
from .builtin_data import builtin_tables
from .cache import TableCache
from .models import CacheStats, TableMeta, ToleranceLookupError, ToleranceResult
from .sources import Fetcher, RemoteConfig, RemoteFetchError, fetch_json, validate_table

_ISO286_RE = re.compile(r"^(?:ISO\s*286(?:-1)?[:\-\s]*)?([A-Za-z]{1,2})\s*(\d{1,2})$")
_ISO2768_RE = re.compile(r"^(?:ISO\s*)?2768(?:-1)?[:\-\s]*([fmcv])(?:[\-\s]*(r|rad|radius))?$", re.I)
_CLASS_RE = re.compile(r"^([fmcv])$", re.I)
_DRAWING_RE = re.compile(r"^([1-9])\s*-?\s*PL$", re.I)
SECONDS_PER_DAY = 86400.0


class ToleranceService:
    def __init__(self, cache: TableCache | None = None, remote: RemoteConfig | None = None,
                 fetcher: Fetcher = fetch_json, offline: bool = False, ttl_days: float = 30.0,
                 builtin: Callable[[], dict[str, dict[str, Any]]] = builtin_tables,
                 clock: Callable[[], float] = time.time) -> None:
        self.cache = cache if cache is not None else TableCache()
        self.remote = remote if remote is not None else RemoteConfig.from_env()
        self.fetcher, self.offline, self.ttl_days = fetcher, offline, ttl_days
        self._builtin, self._clock = builtin, clock
        self.stats = CacheStats()

    # ------------------------------------------------------------------ tables
    def get_table(self, name: str) -> tuple[dict[str, Any], TableMeta]:
        """Return ``(table, meta)`` following cache -> remote -> built-in."""
        notes: list[str] = []
        rec = self.cache.get(name)
        stale = False
        if rec is not None:
            age_days = (self._clock() - rec.fetched_at) / SECONDS_PER_DAY
            stale = rec.origin == "remote" and age_days > self.ttl_days
            if not stale:
                self.stats.hits += 1
                return rec.data, TableMeta(name, "cache", True, rec.origin, rec.fetched_at, rec.url)
        self.stats.misses += 1

        url = self.remote.urls.get(name)
        if url and not self.offline:
            self.stats.remote_fetches += 1
            try:
                data = self.fetcher(url, self.remote.timeout)
                validate_table(name, data)
                now = self._clock()
                self.cache.put(name, data, "remote", url, now)
                return data, TableMeta(name, "remote", False, None, now, url, notes=tuple(notes))
            except RemoteFetchError as exc:
                self.stats.remote_failures += 1
                notes.append(f"remote fetch failed: {exc}")
        elif url and self.offline:
            notes.append("offline mode: remote source skipped")

        if rec is not None and stale:               # an old remote copy beats the built-in fallback
            notes.append("using stale cached copy (could not refresh)")
            return rec.data, TableMeta(name, "cache", True, rec.origin, rec.fetched_at, rec.url, True, tuple(notes))

        builtin = self._builtin().get(name)
        if builtin is None:
            raise ToleranceLookupError(f"no data available for table {name!r}")
        if notes:
            notes.append("fell back to built-in table")
        now = self._clock()
        self.cache.put(name, builtin, "builtin", None, now)
        return builtin, TableMeta(name, "builtin", False, None, now, None, notes=tuple(notes))

    def set_user_table(self, name: str, data: dict[str, Any]) -> None:
        """Store a user-edited table (e.g. the drawing tolerance block); it wins over remote/built-in."""
        validate_table(name, data)
        self.cache.put(name, data, "user", None, self._clock())

    def refresh(self, name: str) -> None:
        """Forget the cached copy so the next lookup re-fetches / rebuilds it."""
        self.cache.delete(name)

    def clear_cache(self) -> None:
        self.cache.clear()

    # ------------------------------------------------------------------ resolve
    def resolve(self, nominal_mm: float, callout: str,
                override: tuple[float, float] | None = None, reason: str = "") -> ToleranceResult:
        """Resolve a standard callout for *nominal_mm* (millimetres).

        Accepted callouts: ISO 286 fits (``H7``, ``g6``, ``JS9``, ``ISO286:K7``), ISO 2768
        classes (``m``, ``2768-f``, ``2768-m-R`` for radii) and drawing-block keys (``2PL``).
        ``override=(upper_mm, lower_mm)`` replaces the resolved values (provenance is kept).
        """
        text = callout.strip()
        if not text:
            raise ToleranceLookupError("empty tolerance callout")
        result = self._resolve_standard(nominal_mm, text)
        return result.override(override[0], override[1], reason) if override else result

    def _resolve_standard(self, nominal_mm: float, text: str) -> ToleranceResult:
        m2768 = _ISO2768_RE.match(text) or (_CLASS_RE.match(text) and _ISO2768_RE.match(f"2768-{text}"))
        if m2768:
            cls, rad = m2768.group(1).lower(), bool(m2768.group(2))
            tables, meta = self.get_table("iso2768")
            t = iso2768.general_tolerance_mm(tables, nominal_mm, cls, radius=rad)
            name = f"{cls}-R" if rad else cls
            return ToleranceResult(name, "ISO 2768-1", nominal_mm, t, -t, meta)
        mdraw = _DRAWING_RE.match(text)
        if mdraw:
            key = f"{mdraw.group(1)}PL"
            tables, meta = self.get_table("drawing_general")
            t = iso2768.drawing_block_mm(tables, key)
            return ToleranceResult(key, "DRAWING", nominal_mm, t, -t, meta)
        m286 = _ISO286_RE.match(text)
        if m286:
            letter, grade = m286.group(1), int(m286.group(2))
            if not 1 <= grade <= 16:
                raise ToleranceLookupError(f"IT grade must be 1..16 (got {grade})")
            tables, meta = self.get_table("iso286")
            if letter[0].isupper() or letter == "JS":
                upper_um, lower_um = iso286.hole_deviations_um(tables, nominal_mm, letter, grade)
            else:
                upper_um, lower_um = iso286.shaft_deviations_um(tables, nominal_mm, letter, grade)
            return ToleranceResult(f"{letter}{grade}", "ISO 286-1", nominal_mm, upper_um / 1000.0 + 0.0, lower_um / 1000.0 + 0.0, meta)
        raise ToleranceLookupError(
            f"cannot understand callout {text!r}; use e.g. H7, g6, JS9, m, 2768-f, 2768-m-R or 2PL")
