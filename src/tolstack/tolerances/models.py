"""Result / metadata types shared by the tolerance modules."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any


class ToleranceLookupError(ValueError):
    """The callout could not be resolved (bad syntax, out of range, unsupported letter, no data)."""


@dataclass(frozen=True)
class TableMeta:
    """Where the table behind a result came from."""

    table: str                      # e.g. "iso286"
    origin: str                     # "cache" | "remote" | "builtin" | "user" | "manual override"
    cache_hit: bool = False
    stored_origin: str | None = None  # origin recorded in the cache entry when origin == "cache"
    fetched_at: float | None = None   # unix time the table was stored
    url: str | None = None
    stale: bool = False
    notes: tuple[str, ...] = ()

    def describe(self) -> str:
        bits = [self.origin]
        if self.origin == "cache" and self.stored_origin:
            bits.append(f"stored from {self.stored_origin}")
        if self.stale:
            bits.append("stale")
        return " / ".join(bits)


@dataclass(frozen=True)
class ToleranceResult:
    """A resolved tolerance for one nominal size - all values in millimetres."""

    callout: str                    # normalised, e.g. "H7", "m", "2PL"
    standard: str                   # "ISO 286-1" | "ISO 2768-1" | "DRAWING" | "MANUAL"
    nominal_mm: float
    upper_mm: float                 # upper deviation (+)
    lower_mm: float                 # lower deviation (-)
    meta: TableMeta
    overridden: bool = False
    original: dict[str, Any] | None = None   # the values before a manual override
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def band_mm(self) -> float:
        """Tolerance zone width = upper - lower."""
        return self.upper_mm - self.lower_mm

    @property
    def max_limit_mm(self) -> float:
        return self.nominal_mm + self.upper_mm

    @property
    def min_limit_mm(self) -> float:
        return self.nominal_mm + self.lower_mm

    @property
    def source_text(self) -> str:
        if self.overridden:
            return f"manual override of {self.original['callout']}" if self.original else "manual override"
        return f"{self.standard} {self.callout} ({self.meta.describe()})"

    def override(self, upper_mm: float, lower_mm: float, reason: str = "") -> "ToleranceResult":
        """Return a copy with user-supplied deviations; the original values are kept for the report."""
        if lower_mm > upper_mm:
            raise ToleranceLookupError("lower deviation must not exceed upper deviation")
        orig = self.original or {"callout": self.callout, "standard": self.standard,
                                 "upper_mm": self.upper_mm, "lower_mm": self.lower_mm, "source": self.meta.describe()}
        meta = replace(self.meta, origin="manual override")
        notes = self.notes + ((f"override: {reason}",) if reason else ())
        return replace(self, upper_mm=upper_mm, lower_mm=lower_mm, meta=meta, overridden=True, original=orig, notes=notes)


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    remote_fetches: int = 0
    remote_failures: int = 0
