"""Slice 1 - STEP loading and geometry inventory.

``load_step`` reads a ``.step`` / ``.stp`` file with OpenCascade (via the
``cadquery-ocp`` wheel) and returns a :class:`StepModel` that lists every
solid, face and edge with a stable string id such as ``S1-F3`` / ``S1-E7``.

All lengths are millimetres.  STEP files written in inches are converted by the
OpenCascade STEP reader (its default target unit is mm).
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import (GeomAbs_BSplineCurve, GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_Cone,
                         GeomAbs_Cylinder, GeomAbs_Ellipse, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere,
                         GeomAbs_Torus)
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopoDS import TopoDS_Shape

from . import occ_compat as occ

Vec3 = tuple[float, float, float]


class StepLoadError(RuntimeError):
    """Raised when a STEP file cannot be read or contains no usable geometry."""


@dataclass(frozen=True)
class BBox:
    xmin: float
    ymin: float
    zmin: float
    xmax: float
    ymax: float
    zmax: float

    @property
    def size(self) -> Vec3:
        return (self.xmax - self.xmin, self.ymax - self.ymin, self.zmax - self.zmin)

    @property
    def center(self) -> Vec3:
        return ((self.xmin + self.xmax) / 2, (self.ymin + self.ymax) / 2, (self.zmin + self.zmax) / 2)

    @property
    def diagonal(self) -> float:
        dx, dy, dz = self.size
        return math.sqrt(dx * dx + dy * dy + dz * dz)


@dataclass
class FaceInfo:
    id: str
    solid_id: str
    kind: str                       # plane / cylinder / cone / sphere / torus / bspline / other
    area_mm2: float
    bbox: BBox
    center: Vec3                    # centre of mass of the face
    origin: Vec3 | None = None      # plane origin or cylinder axis point
    normal: Vec3 | None = None      # outward plane normal
    axis: Vec3 | None = None        # cylinder/cone axis direction
    radius: float | None = None     # cylinder / sphere radius


@dataclass
class EdgeInfo:
    id: str
    solid_id: str
    kind: str                       # line / circle / ellipse / bspline / other
    length_mm: float
    bbox: BBox
    start: Vec3
    end: Vec3
    center: Vec3                    # midpoint (or circle centre)
    radius: float | None = None


@dataclass
class SolidInfo:
    id: str
    name: str
    volume_mm3: float
    bbox: BBox
    face_ids: list[str] = field(default_factory=list)
    edge_ids: list[str] = field(default_factory=list)


@dataclass
class StepModel:
    path: Path
    sha256: str
    solids: dict[str, SolidInfo] = field(default_factory=dict)
    faces: dict[str, FaceInfo] = field(default_factory=dict)
    edges: dict[str, EdgeInfo] = field(default_factory=dict)
    shapes: dict[str, TopoDS_Shape] = field(default_factory=dict, repr=False)

    # -- convenience -------------------------------------------------------
    def shape(self, ref_id: str) -> TopoDS_Shape:
        try:
            return self.shapes[ref_id]
        except KeyError as exc:
            raise KeyError(f"Unknown geometry id {ref_id!r}") from exc

    def describe(self, ref_id: str) -> str:
        if ref_id in self.faces:
            f = self.faces[ref_id]
            return f"{ref_id}: {f.kind} face, area {f.area_mm2:.3f} mm2"
        if ref_id in self.edges:
            e = self.edges[ref_id]
            return f"{ref_id}: {e.kind} edge, length {e.length_mm:.3f} mm"
        if ref_id in self.solids:
            s = self.solids[ref_id]
            return f"{ref_id}: {s.name}, volume {s.volume_mm3:.3f} mm3"
        return ref_id

    def summary(self) -> str:
        lines = [f"STEP file : {self.path.name}", f"SHA-256   : {self.sha256[:16]}...",
                 f"Solids    : {len(self.solids)}   Faces: {len(self.faces)}   Edges: {len(self.edges)}"]
        for s in self.solids.values():
            sx, sy, sz = s.bbox.size
            lines.append(f"  {s.id} {s.name}: bbox {sx:.3f} x {sy:.3f} x {sz:.3f} mm, volume {s.volume_mm3:.1f} mm3")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------
def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_step(path: str | Path) -> StepModel:
    """Load a STEP file and build the geometry inventory."""
    p = Path(path)
    if not p.is_file():
        raise StepLoadError(f"File not found: {p}")
    if p.suffix.lower() not in (".step", ".stp"):
        raise StepLoadError(f"Not a STEP file (expected .step/.stp): {p.name}")

    reader = STEPControl_Reader()
    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")  # ask OCC to deliver millimetres
    # Note: OCC reads str paths; on Windows a non-ASCII path can fail, so we pass str().
    status = reader.ReadFile(str(p))
    if status != IFSelect_RetDone:
        raise StepLoadError(f"OpenCascade could not read {p.name} (status {status}).")
    if reader.TransferRoots() == 0:
        raise StepLoadError(f"{p.name} contains no transferable shapes.")
    root = reader.OneShape()

    model = StepModel(path=p, sha256=file_sha256(p))
    solids = list(occ.iter_shapes(root, occ.TopAbs_SOLID))
    bodies: list[tuple[str, TopoDS_Shape]] = [(f"S{i}", occ.as_solid(s)) for i, s in enumerate(solids, 1)]
    if not bodies:  # sheet bodies / free faces: treat the whole shape as one body
        bodies = [("S1", root)]
    if not any(True for _ in occ.iter_shapes(root, occ.TopAbs_FACE)):
        raise StepLoadError(f"{p.name} has no faces to measure.")

    for sid, body in bodies:
        _add_body(model, sid, body)
    return model


def _add_body(model: StepModel, sid: str, body: TopoDS_Shape) -> None:
    vp = GProp_GProps()
    BRepGProp.VolumeProperties_s(body, vp)
    solid = SolidInfo(id=sid, name=f"Solid {sid[1:]}", volume_mm3=abs(vp.Mass()), bbox=BBox(*occ.tight_bbox(body)))
    model.solids[sid] = solid
    model.shapes[sid] = body

    for i, f in enumerate(occ.iter_shapes(body, occ.TopAbs_FACE), 1):
        fid = f"{sid}-F{i}"
        model.faces[fid] = _face_info(fid, sid, occ.as_face(f))
        model.shapes[fid] = f
        solid.face_ids.append(fid)
    for i, e in enumerate(occ.iter_shapes(body, occ.TopAbs_EDGE), 1):
        eid = f"{sid}-E{i}"
        model.edges[eid] = _edge_info(eid, sid, occ.as_edge(e))
        model.shapes[eid] = e
        solid.edge_ids.append(eid)


def _face_info(fid: str, sid: str, face: TopoDS_Shape) -> FaceInfo:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, props)
    c = props.CentreOfMass()
    adaptor = BRepAdaptor_Surface(face)
    gtype = adaptor.GetType()
    info = FaceInfo(id=fid, solid_id=sid, kind="other", area_mm2=abs(props.Mass()),
                    bbox=BBox(*occ.tight_bbox(face)), center=(c.X(), c.Y(), c.Z()))
    flip = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
    if gtype == GeomAbs_Plane:
        pl = adaptor.Plane()
        d, o = pl.Axis().Direction(), pl.Location()
        info.kind = "plane"
        info.origin = (o.X(), o.Y(), o.Z())
        info.normal = (flip * d.X(), flip * d.Y(), flip * d.Z())
    elif gtype == GeomAbs_Cylinder:
        cyl = adaptor.Cylinder()
        a, o = cyl.Axis().Direction(), cyl.Location()
        info.kind, info.radius = "cylinder", cyl.Radius()
        info.origin, info.axis = (o.X(), o.Y(), o.Z()), (a.X(), a.Y(), a.Z())
    elif gtype == GeomAbs_Cone:
        info.kind = "cone"
    elif gtype == GeomAbs_Sphere:
        info.kind, info.radius = "sphere", adaptor.Sphere().Radius()
    elif gtype == GeomAbs_Torus:
        info.kind = "torus"
    elif gtype == GeomAbs_BSplineSurface:
        info.kind = "bspline"
    return info


def _edge_info(eid: str, sid: str, edge: TopoDS_Shape) -> EdgeInfo:
    props = GProp_GProps()
    BRepGProp.LinearProperties_s(edge, props)
    curve = BRepAdaptor_Curve(edge)
    t0, t1 = curve.FirstParameter(), curve.LastParameter()
    p0, p1, pm = curve.Value(t0), curve.Value(t1), curve.Value((t0 + t1) / 2)
    ctype = curve.GetType()
    kind, radius, center = "other", None, (pm.X(), pm.Y(), pm.Z())
    if ctype == GeomAbs_Line:
        kind = "line"
    elif ctype == GeomAbs_Circle:
        circ = curve.Circle()
        kind, radius = "circle", circ.Radius()
        loc = circ.Location()
        center = (loc.X(), loc.Y(), loc.Z())
    elif ctype == GeomAbs_Ellipse:
        kind = "ellipse"
    elif ctype == GeomAbs_BSplineCurve:
        kind = "bspline"
    return EdgeInfo(id=eid, solid_id=sid, kind=kind, length_mm=abs(props.Mass()), bbox=BBox(*occ.tight_bbox(edge)),
                    start=(p0.X(), p0.Y(), p0.Z()), end=(p1.X(), p1.Y(), p1.Z()), center=center, radius=radius)


def edge_polyline(model: StepModel, edge_id: str, points: int = 24) -> list[Vec3]:
    """Sample an edge as a polyline (used by the 3-D preview)."""
    curve = BRepAdaptor_Curve(occ.as_edge(model.shape(edge_id)))
    t0, t1 = curve.FirstParameter(), curve.LastParameter()
    n = 2 if model.edges[edge_id].kind == "line" else points
    out: list[Vec3] = []
    for k in range(n):
        p = curve.Value(t0 + (t1 - t0) * k / (n - 1))
        out.append((p.X(), p.Y(), p.Z()))
    return out
