r"""End-to-end check without the GUI: STEP -> measure -> tolerances -> stack-up -> reports.

    python scripts\demo_end_to_end.py                # millimetres
    python scripts\demo_end_to_end.py --unit in      # same stack-up shown in inches
    python scripts\demo_end_to_end.py --out C:\temp  # where the HTML / Excel / PDF reports go
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_sample_step import build_sample                         # noqa: E402
from tolstack.engine import Direction                              # noqa: E402
from tolstack.report import export_report                          # noqa: E402
from tolstack.state import StackupController                       # noqa: E402
from tolstack.units import Unit, fmt                               # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--unit", default="mm", choices=["mm", "in"])
    ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "tolstack_demo"))
    args = ap.parse_args()
    unit, out = Unit.parse(args.unit), Path(args.out)

    ctl = StackupController()
    ctl.state.set_unit(unit)
    ctl.state.meta.name = "Demo: plate to bracket gap"
    model = ctl.load_step(build_sample(out / "sample.step"))
    print(model.summary(), "\n")

    # 1. nominal values measured from the STEP file
    cyl = [f.id for f in model.faces.values() if f.kind == "cylinder"]
    pitch = ctl.add_from_measurement(ctl.measure(cyl[0], cyl[1]), "hole pitch (plate)", Direction.PLUS)
    gap = ctl.add_from_measurement(ctl.measure("S1", "S2"), "clearance plate-bracket", Direction.PLUS)
    print(f"measured: pitch {fmt(pitch.nominal_mm, unit)} {unit.value}, clearance {fmt(gap.nominal_mm, unit)} {unit.value}")

    # 2. tolerances: standard lookup for one, manual symmetric for the other
    ctl.state.update_contributor(pitch.id, carries_nominal=False)       # deviation-only row
    ctl.apply_standard(pitch.id, "2768-m")                              # ISO 2768-m general tolerance
    ctl.state.update_contributor(gap.id, tol_mm=0.15)
    print(f"{pitch.id}: {pitch.tol_source}  +{pitch.upper_mm:.3f}/{pitch.lower_mm:.3f} mm")

    # 3. stack-up
    ctl.state.set_settings(lsl_mm=0.0, mc_samples=50_000)
    r = ctl.recompute(run_mc=True)
    wc, rs, mc = r.worst_case, r.rss, r.monte_carlo
    u = unit.value
    print(f"\nWorst case : {fmt(wc.min_mm, unit)} ... {fmt(wc.max_mm, unit)} {u}")
    print(f"RSS        : {fmt(rs.min_mm, unit)} ... {fmt(rs.max_mm, unit)} {u}   Cpk {r.capability.cpk:.2f}")
    print(f"Monte Carlo: mean {fmt(mc.mean_mm, unit)}  sd {fmt(mc.std_mm, unit, decimals=4)} {u}  yield {100 * mc.yield_fraction:.3f}%")
    for c in r.contributions:
        print(f"  {c.id:<4} {c.label:<26} {c.variance_pct:5.1f} % of variance")

    # 4. session + reports
    ctl.save_session(out / "demo.tsproj")
    for ext in (".html", ".xlsx", ".pdf"):
        print("wrote", export_report(out / f"demo_report{ext}", ctl.state, r, ctl.step_model))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
