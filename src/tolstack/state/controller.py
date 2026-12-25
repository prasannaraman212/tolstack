"""Slice 3 - application controller: STEP model, measurements, tolerance lookup and live results.

No Qt here, so everything can be driven from tests or scripts.  All lengths are mm.
"""
from __future__ import annotations

from pathlib import Path

from ..engine import Contributor, Direction, StackupResult, ToleranceMode, compute_stackup
from ..geometry.measure import Measurement, measure
from ..geometry.step_loader import StepModel, load_step
from ..tolerances import ToleranceLookupError, ToleranceService
from ..tolerances.models import ToleranceResult
from .project import ProjectState


class StackupController:
    def __init__(self, state: ProjectState | None = None, tolerances: ToleranceService | None = None) -> None:
        self.state = state or ProjectState()
        self.tolerances = tolerances or ToleranceService()
        self.step_model: StepModel | None = None
        self.result: StackupResult | None = None
        self.step_warnings: list[str] = []

    # -- STEP ---------------------------------------------------------------------
    def load_step(self, path: str | Path) -> StepModel:
        model = load_step(path)
        self.step_model = model
        self.step_warnings = []
        previous = self.state.step_sha256
        if previous and previous != model.sha256:
            self.step_warnings.append("This STEP file differs from the one the session was saved with (hash mismatch) - "
                                      "re-check the measured nominals.")
        self.state.set_step(str(model.path), model.sha256)
        return model

    def measure(self, a: str, b: str, mode: str = "auto") -> Measurement:
        if self.step_model is None:
            raise RuntimeError("load a STEP file first")
        return measure(self.step_model, a, b, mode)

    def add_from_measurement(self, m: Measurement, label: str = "", direction: Direction = Direction.PLUS,
                             tol_mm: float = 0.0) -> Contributor:
        """Create a contributor whose nominal comes from a STEP measurement."""
        c = Contributor(id=self.state.next_id(), label=label or f"{m.refs[0]} to {m.refs[1]}", nominal_mm=round(m.value_mm, 6),
                        direction=direction, tol_mm=tol_mm, step_refs=list(m.refs), notes=f"measured: {m.kind}")
        return self.state.add_contributor(c)

    # -- tolerances -----------------------------------------------------------------
    def lookup(self, nominal_mm: float, callout: str) -> ToleranceResult:
        return self.tolerances.resolve(nominal_mm, callout)

    def apply_standard(self, cid: str, callout: str) -> ToleranceResult:
        """Resolve *callout* for the contributor's nominal and store the deviations (mode -> STANDARD)."""
        c = self.state.get(cid)
        result = self.tolerances.resolve(c.nominal_mm, callout)
        self._store(c, result)
        return result

    def apply_result(self, cid: str, result: ToleranceResult) -> None:
        self._store(self.state.get(cid), result)

    def override(self, cid: str, upper_mm: float, lower_mm: float, reason: str = "manual entry") -> Contributor:
        """Replace the deviations of a contributor by hand (keeps the original standard callout in the notes)."""
        c = self.state.get(cid)
        if lower_mm > upper_mm:
            raise ToleranceLookupError("lower deviation must not exceed upper deviation")
        was_standard = c.mode is ToleranceMode.STANDARD and bool(c.callout)
        c.upper_mm, c.lower_mm = upper_mm, lower_mm
        if was_standard:
            c.overridden = True
            c.tol_source = f"manual override of {c.callout}"
        else:
            c.mode, c.tol_source, c.callout = ToleranceMode.BILATERAL, "manual", ""
        self.state.emit("contributors")
        return c

    def _store(self, c: Contributor, r: ToleranceResult) -> None:
        c.mode, c.callout = ToleranceMode.STANDARD, r.callout
        c.upper_mm, c.lower_mm = r.upper_mm, r.lower_mm
        c.overridden = r.overridden
        c.tol_source = r.source_text
        self.state.emit("contributors")

    def refresh_standard_rows(self) -> list[str]:
        """Re-resolve every STANDARD row (use after a nominal changed). Returns error messages."""
        errors = []
        for c in self.state.contributors:
            if c.mode is ToleranceMode.STANDARD and c.callout and not c.overridden:
                try:
                    self._store(c, self.tolerances.resolve(c.nominal_mm, c.callout))
                except ToleranceLookupError as exc:
                    errors.append(f"{c.id}: {exc}")
        return errors

    # -- results ----------------------------------------------------------------------
    def recompute(self, run_mc: bool = True) -> StackupResult:
        self.result = compute_stackup(self.state.contributors, self.state.settings, run_mc=run_mc)
        return self.result

    # -- sessions -----------------------------------------------------------------------
    def save_session(self, path: str | Path) -> Path:
        return self.state.save(path)

    def open_session(self, path: str | Path, load_geometry: bool = True) -> list[str]:
        new_state, warnings = ProjectState.load(path)
        old = self.state
        # keep the same state object (the UI is subscribed to it) but replace its content
        old.meta, old.unit, old.settings = new_state.meta, new_state.unit, new_state.settings
        old.contributors, old.step_path, old.step_sha256 = new_state.contributors, new_state.step_path, new_state.step_sha256
        old.session_path = new_state.session_path
        self.step_model, self.result = None, None
        self.step_warnings = []
        if load_geometry and old.step_path and Path(old.step_path).is_file():
            expected = old.step_sha256
            self.load_step(old.step_path)
            if expected and expected != self.step_model.sha256:
                warnings.append("The STEP file has changed since this session was saved (hash mismatch).")
                self.step_warnings = []
            old.step_sha256 = expected or self.step_model.sha256
        old.emit("loaded")
        return warnings + self.step_warnings
