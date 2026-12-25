"""Sample STEP generator (also used by the built-in self-test of the standalone exe).

Known nominal values (mm): base plate 100 x 40 x 10; two through holes dia 6 at x = 20 and 80 (pitch 60);
bracket block 15 mm thick starting 2.5 mm beyond the plate end (clearance 2.5).
"""
from __future__ import annotations

from pathlib import Path

from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopoDS import TopoDS_Compound


def build_sample(path: Path) -> Path:
    plate = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 100, 40, 10).Shape()
    for x in (20.0, 80.0):
        hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, 20, -1), gp_Dir(0, 0, 1)), 3.0, 12).Shape()
        plate = BRepAlgoAPI_Cut(plate, hole).Shape()
    bracket = BRepPrimAPI_MakeBox(gp_Pnt(102.5, 0, 0), 15, 40, 30).Shape()

    comp, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(comp)
    builder.Add(comp, plate)
    builder.Add(comp, bracket)

    writer = STEPControl_Writer()
    writer.Transfer(comp, STEPControl_AsIs)
    path.parent.mkdir(parents=True, exist_ok=True)
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError("STEP write failed")
    return path
