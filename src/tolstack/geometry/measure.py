"""Slice 1 - measurement helpers.

All inputs are ids from a :class:`~tolstack.geometry.step_loader.StepModel`
(``S1``, ``S1-F3``, ``S1-E7``) or literal ``(x, y, z)`` points.  All results are
in millimetres - convert for display with :mod:`tolstack.units`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

from .step_loader import StepModel, Vec3

_PARALLEL_TOL = 1e-6   # |n1 . n2| closer to 1 than this counts as parallel


class MeasureError(RuntimeError):
    """Raised when two references cannot be measured."""


@dataclass(frozen=True)
class Measurement:
    kind: str                       # point_point | plane_plane | axis_axis | axis_plane | min_distance
    value_mm: float                 # the primary (nominal) distance
    refs: tuple[str, str]
    p1: Vec3 | None = None
    p2: Vec3 | None = None
    min_distance_mm: float | None = None   # shortest gap between the shapes
    angle_deg: float | None = None
    note: str = ""

    def __str__(self) -> str:
        extra = f", min gap {self.min_distance_mm:.4f}" if self.min_distance_mm is not None else ""
        ang = f", angle {self.angle_deg:.3f} deg" if self.angle_deg is not None else ""
        return f"{self.kind} {self.refs[0]} <-> {self.refs[1]}: {self.value_mm:.4f} mm{extra}{ang}"


# -- helpers -----------------------------------------------------------------
def _v(t: Vec3) -> np.ndarray:
    return np.asarray(t, dtype=float)


def reference_point(model: StepModel, ref: "str | Vec3") -> Vec3:
    """A representative point: face -> centre of mass, edge -> midpoint/centre, solid -> bbox centre."""
    if not isinstance(ref, str):
        return (float(ref[0]), float(ref[1]), float(ref[2]))
    if ref in model.faces:
        return model.faces[ref].center
    if ref in model.edges:
        return model.edges[ref].center
    if ref in model.solids:
        return model.solids[ref].bbox.center
    raise MeasureError(f"Unknown reference {ref!r}")


def point_to_point(model: StepModel, a: "str | Vec3", b: "str | Vec3") -> Measurement:
    pa, pb = reference_point(model, a), reference_point(model, b)
    d = float(np.linalg.norm(_v(pa) - _v(pb)))
    return Measurement("point_point", d, (str(a), str(b)), pa, pb, note="between representative points")


def min_distance(model: StepModel, a: str, b: str) -> Measurement:
    """Minimum clearance between two shapes (faces, edges or solids). 0 means touching/overlapping."""
    try:
        sa, sb = model.shape(a), model.shape(b)
    except KeyError as exc:
        raise MeasureError(str(exc)) from exc
    algo = BRepExtrema_DistShapeShape(sa, sb)
    if not algo.IsDone() or algo.NbSolution() == 0:
        raise MeasureError(f"Could not compute the distance between {a} and {b}.")
    p1, p2 = algo.PointOnShape1(1), algo.PointOnShape2(1)
    d = float(algo.Value())
    return Measurement("min_distance", d, (a, b), (p1.X(), p1.Y(), p1.Z()), (p2.X(), p2.Y(), p2.Z()), min_distance_mm=d,
                       note="shortest distance between the two shapes")


def face_to_face(model: StepModel, a: str, b: str) -> Measurement:
    """Face-to-face distance with geometry awareness.

    * two parallel planes      -> perpendicular spacing (``plane_plane``)
    * two parallel cylinders   -> axis-to-axis spacing (``axis_axis``), e.g. hole pitch
    * cylinder + parallel plane-> axis-to-plane distance (``axis_plane``)
    * anything else            -> minimum distance
    ``min_distance_mm`` always carries the true shortest gap.
    """
    if a not in model.faces or b not in model.faces:
        raise MeasureError("face_to_face needs two face ids")
    fa, fb = model.faces[a], model.faces[b]
    gap = min_distance(model, a, b).min_distance_mm

    if fa.kind == "plane" and fb.kind == "plane":
        na, nb = _v(fa.normal), _v(fb.normal)
        dot = float(np.dot(na, nb))
        angle = math.degrees(math.acos(max(-1.0, min(1.0, abs(dot)))))
        if abs(abs(dot) - 1.0) < _PARALLEL_TOL:
            dist = abs(float(np.dot(_v(fb.origin) - _v(fa.origin), na)))
            return Measurement("plane_plane", dist, (a, b), fa.center, fb.center, gap, 0.0, "parallel planes: perpendicular spacing")
        return Measurement("min_distance", gap, (a, b), None, None, gap, angle, "planes are not parallel: minimum distance")

    if fa.kind == "cylinder" and fb.kind == "cylinder":
        da, db = _v(fa.axis), _v(fb.axis)
        if abs(abs(float(np.dot(da, db))) - 1.0) < _PARALLEL_TOL:
            diff = _v(fb.origin) - _v(fa.origin)
            perp = diff - np.dot(diff, da) * da
            return Measurement("axis_axis", float(np.linalg.norm(perp)), (a, b), fa.origin, fb.origin, gap, 0.0,
                               "parallel cylinder axes (hole/boss pitch)")

    cyl, pln = (fa, fb) if fa.kind == "cylinder" and fb.kind == "plane" else (fb, fa) if fb.kind == "cylinder" and fa.kind == "plane" else (None, None)
    if cyl is not None and abs(float(np.dot(_v(cyl.axis), _v(pln.normal)))) < _PARALLEL_TOL:
        dist = abs(float(np.dot(_v(cyl.origin) - _v(pln.origin), _v(pln.normal))))
        return Measurement("axis_plane", dist, (a, b), cyl.origin, pln.origin, gap, 90.0, "cylinder axis to parallel plane")

    return Measurement("min_distance", gap, (a, b), None, None, gap, None, "minimum distance")


def measure(model: StepModel, a: str, b: str, mode: str = "auto") -> Measurement:
    """Dispatch: ``auto`` (face/face smart, else minimum distance), ``points``, ``min``, ``face``."""
    if mode == "points":
        return point_to_point(model, a, b)
    if mode == "min":
        return min_distance(model, a, b)
    if mode == "face" or (mode == "auto" and a in model.faces and b in model.faces):
        return face_to_face(model, a, b)
    return min_distance(model, a, b)


def clearance(model: StepModel, a: str, b: str) -> float:
    """Shortest distance (mm) between two shapes - 0 when they touch or overlap."""
    return min_distance(model, a, b).value_mm
