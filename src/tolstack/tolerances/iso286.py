"""ISO 286-1 fit calculations on top of a table dictionary (see ``builtin_data``)."""
from __future__ import annotations

from typing import Any

from .models import ToleranceLookupError

Tables = dict[str, Any]


def range_index(tables: Tables, nominal_mm: float) -> int:
    """Index of the size range ``(lo, hi]`` containing *nominal_mm*."""
    if nominal_mm <= 0:
        raise ToleranceLookupError(f"nominal size must be > 0 mm (got {nominal_mm})")
    for i, (lo, hi) in enumerate(tables["ranges"]):
        if lo < nominal_mm <= hi:
            return i
    top = tables["ranges"][-1][1]
    raise ToleranceLookupError(f"nominal size {nominal_mm} mm is outside the supported ISO 286 range (0, {top}] mm")


def it_um(tables: Tables, nominal_mm: float, grade: int) -> float:
    try:
        row = tables["IT"][str(grade)]
    except KeyError as exc:
        raise ToleranceLookupError(f"IT{grade} is not available in the loaded table") from exc
    return float(row[range_index(tables, nominal_mm)])


def _shaft_letter_dev(tables: Tables, letter: str, idx: int) -> tuple[str, float]:
    if letter in tables.get("shaft_es", {}):
        return "es", float(tables["shaft_es"][letter][idx])
    if letter in tables.get("shaft_ei", {}):
        return "ei", float(tables["shaft_ei"][letter][idx])
    raise ToleranceLookupError(
        f"fundamental deviation '{letter}' is not in the loaded ISO 286 table. "
        "Built-in letters: d e f g h js k m n p (supply other letters through a remote/user table).")


def shaft_deviations_um(tables: Tables, nominal_mm: float, letter: str, grade: int) -> tuple[float, float]:
    """(upper, lower) deviations in micrometres for a shaft such as ``g6`` / ``h6``."""
    idx = range_index(tables, nominal_mm)
    it = it_um(tables, nominal_mm, grade)
    if letter == "js":
        half = (it - 1) / 2 if (7 <= grade <= 11 and int(it) % 2 == 1) else it / 2
        return (half, -half)
    kind, value = _shaft_letter_dev(tables, letter, idx)
    if kind == "es":
        return (value, value - it)
    if letter == "k" and not 4 <= grade <= 7:
        value = 0.0
    return (value + it, value)


def hole_deviations_um(tables: Tables, nominal_mm: float, letter: str, grade: int) -> tuple[float, float]:
    """(ES, EI) deviations in micrometres for a hole such as ``H7`` / ``K7``."""
    idx = range_index(tables, nominal_mm)
    it = it_um(tables, nominal_mm, grade)
    lo = letter.lower()
    if lo == "js":
        half = (it - 1) / 2 if (7 <= grade <= 11 and int(it) % 2 == 1) else it / 2
        return (half, -half)
    kind, value = _shaft_letter_dev(tables, lo, idx)
    if kind == "es":                       # A..H: EI = -es of the same-letter shaft
        ei = -value
        return (ei + it, ei)
    # K, M, N, P: ES = -ei (+ delta for the fine grades)
    delta = it - it_um(tables, nominal_mm, grade - 1) if grade >= 2 else 0.0
    if lo == "k":
        es = (-value + delta) if grade <= 8 else 0.0
    elif lo == "m":
        es = (-value + delta) if grade <= 8 else -value
    elif lo == "n":
        es = (-value + delta) if grade <= 8 else 0.0
    else:                                   # p
        es = (-value + delta) if grade <= 7 else -value
    return (es, es - it)
