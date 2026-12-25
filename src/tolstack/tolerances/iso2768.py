"""ISO 2768-1 general tolerances (classes f, m, c, v) and the drawing tolerance block."""
from __future__ import annotations

from typing import Any

from .models import ToleranceLookupError
from ..units import to_mm

Tables = dict[str, Any]
CLASSES = ("f", "m", "c", "v")


def general_tolerance_mm(tables: Tables, nominal_mm: float, cls: str, radius: bool = False) -> float:
    """Symmetric +/- tolerance in mm for *nominal_mm* in class *cls* (linear or radius/chamfer table)."""
    cls = cls.lower()
    if cls not in CLASSES:
        raise ToleranceLookupError(f"ISO 2768 class must be one of {CLASSES} (got {cls!r})")
    block = tables["radius" if radius else "linear"]
    if nominal_mm < block["ranges"][0][0]:
        raise ToleranceLookupError(
            f"ISO 2768 does not cover sizes below {block['ranges'][0][0]} mm - state the tolerance on the drawing")
    for i, (lo, hi) in enumerate(block["ranges"]):
        if lo <= nominal_mm <= hi if i == 0 else lo < nominal_mm <= hi:
            value = block[cls][i]
            if value is None:
                raise ToleranceLookupError(f"ISO 2768 class {cls!r} has no value for {nominal_mm} mm")
            return float(value)
    raise ToleranceLookupError(f"nominal size {nominal_mm} mm is above the ISO 2768 range ({block['ranges'][-1][1]} mm)")


def drawing_block_mm(tables: Tables, key: str) -> float:
    """Tolerance from the drawing's own block (e.g. '2PL' = +/-0.02 in) converted to mm."""
    values = tables["values"]
    if key not in values:
        raise ToleranceLookupError(f"{key} is not defined in the drawing tolerance block (have {sorted(values)})")
    return to_mm(float(values[key]), tables.get("unit", "mm"))
