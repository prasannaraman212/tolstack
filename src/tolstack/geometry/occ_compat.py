"""Small compatibility layer over the OCP (OpenCascade) Python bindings.

Different cadquery-ocp releases expose the OCCT static methods and the
``TopoDS`` cast helpers slightly differently (``TopoDS.Face_s`` vs
``TopoDS.Face``).  Everything that touches those differences lives here so the
rest of the code base stays clean.
"""
from __future__ import annotations

from typing import Iterator

from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_ShapeEnum
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Shape


def _cast(name: str, shape: TopoDS_Shape) -> TopoDS_Shape:
    fn = getattr(TopoDS, f"{name}_s", None) or getattr(TopoDS, name)
    return fn(shape)


def as_face(shape: TopoDS_Shape) -> TopoDS_Shape:
    return _cast("Face", shape)


def as_edge(shape: TopoDS_Shape) -> TopoDS_Shape:
    return _cast("Edge", shape)


def as_vertex(shape: TopoDS_Shape) -> TopoDS_Shape:
    return _cast("Vertex", shape)


def as_solid(shape: TopoDS_Shape) -> TopoDS_Shape:
    return _cast("Solid", shape)


def tight_bbox(shape: TopoDS_Shape) -> tuple[float, float, float, float, float, float]:
    """Tight axis-aligned bounding box (xmin, ymin, zmin, xmax, ymax, zmax) in mm."""
    box = Bnd_Box()
    try:
        BRepBndLib.AddOptimal_s(shape, box, False, False)
    except Exception:  # older bindings
        BRepBndLib.Add_s(shape, box)
    lo, hi = box.CornerMin(), box.CornerMax()
    return (lo.X(), lo.Y(), lo.Z(), hi.X(), hi.Y(), hi.Z())


def iter_shapes(shape: TopoDS_Shape, kind: TopAbs_ShapeEnum) -> Iterator[TopoDS_Shape]:
    """Yield every *distinct* sub-shape of type *kind* (an edge shared by two faces appears once).

    The OCP wheel does not expose ``TopTools_IndexedMapOfShape``, so shapes are
    de-duplicated with ``IsSame`` inside small buckets keyed by a rounded
    bounding box - fast enough for typical part / assembly files.
    """
    buckets: dict[tuple, list[TopoDS_Shape]] = {}
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        current = explorer.Current()
        explorer.Next()
        key = tuple(round(v, 4) for v in tight_bbox(current))
        bucket = buckets.setdefault(key, [])
        if any(current.IsSame(seen) for seen in bucket):
            continue
        bucket.append(current)
        yield current


__all__ = [
    "TopAbs_EDGE", "TopAbs_FACE", "TopAbs_SOLID", "TopAbs_VERTEX", "TopExp_Explorer",
    "as_edge", "as_face", "as_solid", "as_vertex", "iter_shapes", "tight_bbox",
]
