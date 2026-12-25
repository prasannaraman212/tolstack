r"""CLI check for Slice 1: load a STEP file and print nominal measurements.

Usage (Windows, venv active):
    python scripts\demo_measure.py                       # builds and uses the bundled sample
    python scripts\demo_measure.py part.step --unit in   # your own file, inch output
    python scripts\demo_measure.py part.step S1-F3 S1-F5 # measure two faces
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tolstack.geometry.measure import measure, min_distance          # noqa: E402
from tolstack.geometry.step_loader import load_step                  # noqa: E402
from tolstack.units import Unit, fmt                                 # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", nargs="?", help="STEP file (default: build the bundled sample)")
    ap.add_argument("a", nargs="?", help="first geometry id, e.g. S1-F3")
    ap.add_argument("b", nargs="?", help="second geometry id")
    ap.add_argument("--unit", default="mm", choices=["mm", "in"])
    args = ap.parse_args()
    unit = Unit.parse(args.unit)

    if args.step:
        path = Path(args.step)
    else:
        from make_sample_step import build_sample
        path = build_sample(Path(tempfile.gettempdir()) / "tolstack_sample.step")
    model = load_step(path)
    print(model.summary(), "\n")

    if args.a and args.b:
        m = measure(model, args.a, args.b)
        print(f"{m.kind}: {fmt(m.value_mm, unit)} {unit.value}   (min gap {fmt(m.min_distance_mm, unit)} {unit.value})")
        return 0

    # Sample demo: hole pitch, plate-to-bracket gap and plate length
    cyls = [f for f in model.faces.values() if f.kind == "cylinder" and f.solid_id == "S1"]
    if len(cyls) >= 2:
        m = measure(model, cyls[0].id, cyls[1].id)
        print(f"Hole pitch (axis to axis) {cyls[0].id} <-> {cyls[1].id}: {fmt(m.value_mm, unit)} {unit.value}  (expected 60 mm)")
    if len(model.solids) >= 2:
        s1, s2 = list(model.solids)[:2]
        print(f"Clearance between {s1} and {s2}: {fmt(min_distance(model, s1, s2).value_mm, unit)} {unit.value}  (expected 2.5 mm)")
        sx = model.solids[s1].bbox.size[0]
        print(f"Plate length (bbox X): {fmt(sx, unit)} {unit.value}  (expected 100 mm)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
