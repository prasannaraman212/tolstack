"""Unit handling.

Everything inside the application (geometry, tolerance tables, engine, saved
sessions) is stored in **millimetres**.  Units only matter at the edges: the UI
and the reports convert to / from the *display unit* chosen by the user.
"""
from __future__ import annotations

from enum import Enum

MM_PER_INCH = 25.4


class Unit(str, Enum):
    """Display unit for lengths."""

    MM = "mm"
    INCH = "in"

    @property
    def label(self) -> str:
        return "mm" if self is Unit.MM else "inch"

    @property
    def decimals(self) -> int:
        """Sensible number of decimals to display."""
        return 3 if self is Unit.MM else 4

    @classmethod
    def parse(cls, text: "str | Unit") -> "Unit":
        if isinstance(text, Unit):
            return text
        t = str(text).strip().lower()
        if t in ("mm", "millimetre", "millimeter", "millimetres", "millimeters"):
            return cls.MM
        if t in ("in", "inch", "inches", '"'):
            return cls.INCH
        raise ValueError(f"Unknown unit: {text!r}")


def to_mm(value: float, unit: "Unit | str") -> float:
    """Convert *value* given in *unit* to millimetres."""
    return value * MM_PER_INCH if Unit.parse(unit) is Unit.INCH else value


def from_mm(value_mm: float, unit: "Unit | str") -> float:
    """Convert a value in millimetres to *unit*."""
    return value_mm / MM_PER_INCH if Unit.parse(unit) is Unit.INCH else value_mm


def fmt(value_mm: float | None, unit: "Unit | str", signed: bool = False, decimals: int | None = None) -> str:
    """Format a millimetre value for display in *unit*."""
    if value_mm is None:
        return ""
    u = Unit.parse(unit)
    d = u.decimals if decimals is None else decimals
    v = from_mm(value_mm, u)
    return f"{v:+.{d}f}" if signed else f"{v:.{d}f}"
