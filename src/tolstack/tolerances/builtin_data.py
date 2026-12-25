"""Built-in (offline) tolerance tables.

* ISO 286-1 IT grades IT1..IT16 and the fundamental deviations d, e, f, g, h, k, m, n, p
  for nominal sizes up to 500 mm (values in micrometres).
* ISO 2768-1 general tolerances (linear and external radii / chamfers), classes f, m, c, v.
* A user-editable "drawing general tolerance" block (1PL / 2PL / 3PL decimals).

Fundamental deviations r, s, t, u ... (press fits) and the A..C / a..c clearance
zones are NOT included because their size ranges are sub-divided; supply them
through a remote or user table with the same schema (see README).

!! Verify any value you rely on for a release drawing against the standard text. !!
"""
from __future__ import annotations

import copy
from typing import Any

ISO286_RANGES = [[0, 3], [3, 6], [6, 10], [10, 18], [18, 30], [30, 50], [50, 80], [80, 120],
                 [120, 180], [180, 250], [250, 315], [315, 400], [400, 500]]

# IT grades in micrometres, one value per size range above.
ISO286_IT: dict[str, list[float]] = {
    "1": [0.8, 1, 1, 1.2, 1.5, 1.5, 2, 2.5, 3.5, 4.5, 6, 7, 8],
    "2": [1.2, 1.5, 1.5, 2, 2.5, 2.5, 3, 4, 5, 7, 8, 9, 10],
    "3": [2, 2.5, 2.5, 3, 4, 4, 5, 6, 8, 10, 12, 13, 15],
    "4": [3, 4, 4, 5, 6, 7, 8, 10, 12, 14, 16, 18, 20],
    "5": [4, 5, 6, 8, 9, 11, 13, 15, 18, 20, 23, 25, 27],
    "6": [6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40],
    "7": [10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63],
    "8": [14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97],
    "9": [25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155],
    "10": [40, 48, 58, 70, 84, 100, 120, 140, 160, 185, 210, 230, 250],
    "11": [60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400],
    "12": [100, 120, 150, 180, 210, 250, 300, 350, 400, 460, 520, 570, 630],
    "13": [140, 180, 220, 270, 330, 390, 460, 540, 630, 720, 810, 890, 970],
    "14": [250, 300, 360, 430, 520, 620, 740, 870, 1000, 1150, 1300, 1400, 1550],
    "15": [400, 480, 580, 700, 840, 1000, 1200, 1400, 1600, 1850, 2100, 2300, 2500],
    "16": [600, 750, 900, 1100, 1300, 1600, 1900, 2200, 2500, 2900, 3200, 3600, 4000],
}

# Shaft upper deviations es (micrometres) for letters d..h; lower deviation = es - IT.
ISO286_SHAFT_ES: dict[str, list[float]] = {
    "d": [-20, -30, -40, -50, -65, -80, -100, -120, -145, -170, -190, -210, -230],
    "e": [-14, -20, -25, -32, -40, -50, -60, -72, -85, -100, -110, -125, -135],
    "f": [-6, -10, -13, -16, -20, -25, -30, -36, -43, -50, -56, -62, -68],
    "g": [-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20],
    "h": [0] * 13,
}

# Shaft lower deviations ei (micrometres) for letters k..p; upper deviation = ei + IT.
# (k applies to IT4..IT7 only; for other grades ei = 0.)
ISO286_SHAFT_EI: dict[str, list[float]] = {
    "k": [0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5],
    "m": [2, 4, 6, 7, 8, 9, 11, 13, 15, 17, 20, 21, 23],
    "n": [4, 8, 10, 12, 15, 17, 20, 23, 27, 31, 34, 37, 40],
    "p": [6, 12, 15, 18, 22, 26, 32, 37, 43, 50, 56, 62, 68],
}

ISO2768_LINEAR = {
    "ranges": [[0.5, 3], [3, 6], [6, 30], [30, 120], [120, 400], [400, 1000], [1000, 2000], [2000, 4000]],
    "f": [0.05, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, None],
    "m": [0.1, 0.1, 0.2, 0.3, 0.5, 0.8, 1.2, 2.0],
    "c": [0.2, 0.3, 0.5, 0.8, 1.2, 2.0, 3.0, 4.0],
    "v": [None, 0.5, 1.0, 1.5, 2.5, 4.0, 6.0, 8.0],
}
ISO2768_RADIUS = {
    "ranges": [[0.5, 3], [3, 6], [6, 1.0e9]],
    "f": [0.2, 0.5, 1.0], "m": [0.2, 0.5, 1.0], "c": [0.4, 1.0, 2.0], "v": [0.4, 1.0, 2.0],
}

DRAWING_GENERAL = {"unit": "in", "values": {"1PL": 0.1, "2PL": 0.02, "3PL": 0.005, "4PL": 0.0005}}


def builtin_tables() -> dict[str, dict[str, Any]]:
    """Fresh copies of every built-in table, keyed by table name."""
    return copy.deepcopy({
        "iso286": {"schema": "tolstack.iso286.v1", "ranges": ISO286_RANGES, "IT": ISO286_IT,
                   "shaft_es": ISO286_SHAFT_ES, "shaft_ei": ISO286_SHAFT_EI,
                   "notes": "Embedded values for sizes up to 500 mm; verify against ISO 286-1."},
        "iso2768": {"schema": "tolstack.iso2768.v1", "linear": ISO2768_LINEAR, "radius": ISO2768_RADIUS,
                    "notes": "ISO 2768-1 general tolerances, classes f/m/c/v."},
        "drawing_general": {"schema": "tolstack.drawing_general.v1", **DRAWING_GENERAL,
                            "notes": "Edit to match the tolerance block of your drawing."},
    })
