r"""Built-in self-test: proves that a *frozen* (PyInstaller) build can do everything the app does.

    TolStack.exe --selftest [--out C:\temp\tolstack_selftest] [--offscreen]

It writes ``selftest.log`` next to the reports and returns exit code 0 only if every step passed.
Steps: STEP write/read (OpenCascade) -> measurements -> ISO tolerance lookup + cache -> stack-up engine
-> HTML / Excel / PDF reports -> Qt main window (table, charts, unit switch).
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path


def run(out_dir: str | Path | None = None, with_gui: bool = True) -> int:
    out = Path(out_dir) if out_dir else Path(tempfile.gettempdir()) / "tolstack_selftest"
    out.mkdir(parents=True, exist_ok=True)
    os.environ["TOLSTACK_HOME"] = str(out / "appdata")          # never touch the user's real cache
    log: list[str] = []
    failed = 0

    def step(name: str, fn) -> None:
        nonlocal failed
        try:
            msg = fn()
            log.append(f"[ OK ] {name}" + (f": {msg}" if msg else ""))
        except Exception:                                        # noqa: BLE001 - report every failure
            failed += 1
            log.append(f"[FAIL] {name}\n{traceback.format_exc()}")

    ctx: dict = {}

    def t_step():
        from .geometry.step_loader import load_step
        from .sample import build_sample
        ctx["model"] = load_step(build_sample(out / "sample.step"))
        m = ctx["model"]
        assert len(m.solids) == 2 and len(m.faces) == 14, (len(m.solids), len(m.faces))
        return f"{len(m.solids)} solids, {len(m.faces)} faces, {len(m.edges)} edges"

    def t_measure():
        from .geometry.measure import clearance, face_to_face
        m = ctx["model"]
        cyl = [f.id for f in m.faces.values() if f.kind == "cylinder"]
        pitch = face_to_face(m, cyl[0], cyl[1]).value_mm
        gap = clearance(m, "S1", "S2")
        assert abs(pitch - 60.0) < 1e-6 and abs(gap - 2.5) < 1e-6, (pitch, gap)
        return f"pitch {pitch:.3f} mm, clearance {gap:.3f} mm"

    def t_tol():
        from .tolerances import TableCache, ToleranceService
        svc = ToleranceService(cache=TableCache(out / "appdata" / "cache.sqlite"))
        r = svc.resolve(25.0, "H7")
        assert abs(r.upper_mm - 0.021) < 1e-9 and abs(r.lower_mm) < 1e-12
        r2 = svc.resolve(25.0, "g6")
        assert r2.meta.cache_hit and abs(r2.upper_mm + 0.007) < 1e-9
        return f"H7 +{r.upper_mm:.3f}/{r.lower_mm:.3f}, g6 {r2.upper_mm:+.3f}/{r2.lower_mm:+.3f} (cache hit)"

    def t_engine():
        from .engine import Contributor, Direction, StackupSettings, compute_stackup
        cs = [Contributor("A", "a", 10.0, Direction.PLUS, tol_mm=0.1), Contributor("B", "b", 9.5, Direction.MINUS, tol_mm=0.1)]
        r = compute_stackup(cs, StackupSettings(lsl_mm=0.0, mc_samples=20000))
        assert abs(r.worst_case.nominal_mm - 0.5) < 1e-9 and r.monte_carlo and r.monte_carlo.yield_fraction == 1.0
        ctx["pair"] = cs
        return f"WC {r.worst_case.min_mm:.3f}..{r.worst_case.max_mm:.3f}, RSS sigma {r.rss.sigma_mm:.4f}, Cpk {r.capability.cpk:.2f}"

    def t_reports():
        from .report import export_report
        from .state import ProjectState
        st = ProjectState()
        for c in ctx["pair"]:
            st.add_contributor(c)
        made = [export_report(out / f"selftest{ext}", st) for ext in (".html", ".xlsx", ".pdf")]
        for p in made:
            assert p.stat().st_size > 2000, p
        return ", ".join(f"{p.name} {p.stat().st_size // 1024} kB" for p in made)

    def t_gui():
        from PySide6.QtWidgets import QApplication
        from .state import StackupController
        from .tolerances import TableCache, ToleranceService
        from .ui.main_window import MainWindow
        app = QApplication.instance() or QApplication(sys.argv[:1])
        ctl = StackupController(tolerances=ToleranceService(cache=TableCache(out / "appdata" / "gui_cache.sqlite")))
        win = MainWindow(ctl)
        win.confirm_on_close = False
        assert win.load_step(out / "sample.step")
        cyl = [f.id for f in ctl.step_model.faces.values() if f.kind == "cylinder"]
        win.geometry.measure_ids(cyl[0], cyl[1])
        win.geometry.add_last_to_stackup()
        win.recompute_now()
        win.unit_box.setCurrentIndex(1)
        shown = win.model.data(win.model.index(0, 4))
        assert shown == "2.3622", shown                          # 60 mm shown in inches
        win.close()
        return f"main window OK (60 mm shown as {shown} in)"

    step("STEP write/read (OpenCascade)", t_step)
    if "model" in ctx:
        step("measurements", t_measure)
    step("ISO 286 lookup + SQLite cache", t_tol)
    step("stack-up engine (WC / RSS / Cpk / Monte Carlo)", t_engine)
    if "pair" in ctx:
        step("reports HTML / Excel / PDF", t_reports)
    if with_gui and "model" in ctx:
        step("Qt main window", t_gui)

    log.append("SELFTEST OK" if not failed else f"SELFTEST FAILED ({failed} step(s))")
    text = "\n".join(log)
    (out / "selftest.log").write_text(text, encoding="utf-8")
    try:
        print(text)
    except Exception:                                            # a windowed exe has no console
        pass
    return 1 if failed else 0
