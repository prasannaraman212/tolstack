"""State, controller and session-file tests (Slice 3 / 4)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_sample_step import build_sample                                  # noqa: E402
from tolstack.engine import Contributor, Direction, Distribution, ToleranceMode  # noqa: E402
from tolstack.state import ProjectState, StackupController                  # noqa: E402
from tolstack.tolerances import RemoteConfig, ToleranceLookupError, ToleranceService  # noqa: E402
from tolstack.units import Unit                                             # noqa: E402


@pytest.fixture()
def ctl(cache):
    return StackupController(tolerances=ToleranceService(cache=cache, remote=RemoteConfig()))


@pytest.fixture()
def step_file(tmp_path):
    return build_sample(tmp_path / "part.step")


def test_add_remove_move_duplicate_and_events():
    st = ProjectState()
    events: list[str] = []
    st.subscribe(events.append)
    st.add_contributor(Contributor("", "first", 1.0))
    st.add_contributor(Contributor("", "second", 2.0))
    assert [c.id for c in st.contributors] == ["C1", "C2"]
    assert st.move_contributor("C2", -1) == 0 and [c.id for c in st.contributors] == ["C2", "C1"]
    d = st.duplicate_contributor("C1")
    assert d.id != "C1" and st.contributors[-1] is d
    st.update_contributor("C1", enabled=False, flagged=True)
    assert not st.get("C1").enabled and st.get("C1").flagged
    st.remove_contributor("C2")
    assert "C2" not in [c.id for c in st.contributors] and events.count("contributors") >= 5
    with pytest.raises(ValueError):
        st.add_contributor(Contributor("C1"))
    with pytest.raises(ValueError):
        st.update_contributor("C1", id=d.id)


def test_measure_and_add_contributor_from_step(ctl, step_file):
    ctl.load_step(step_file)
    cyls = [f.id for f in ctl.step_model.faces.values() if f.kind == "cylinder"]
    m = ctl.measure(cyls[0], cyls[1])
    c = ctl.add_from_measurement(m, "hole pitch", tol_mm=0.05)
    assert c.nominal_mm == pytest.approx(60.0) and c.step_refs == cyls and c.tol_mm == 0.05
    assert ctl.state.step_sha256 == ctl.step_model.sha256


def test_standard_lookup_and_override_flow(ctl):
    c = ctl.state.add_contributor(Contributor("", "bore", nominal_mm=25.0))
    ctl.apply_standard(c.id, "H7")
    assert (c.mode, c.callout) == (ToleranceMode.STANDARD, "H7")
    assert (c.upper_mm, c.lower_mm) == pytest.approx((0.021, 0.0)) and "ISO 286-1 H7" in c.tol_source
    ctl.override(c.id, 0.015, -0.005)
    assert c.overridden and c.callout == "H7" and c.tol_source == "manual override of H7"
    assert (c.upper_mm, c.lower_mm) == (0.015, -0.005)
    with pytest.raises(ToleranceLookupError):
        ctl.apply_standard(c.id, "nonsense")
    with pytest.raises(ToleranceLookupError):
        ctl.override(c.id, -0.1, 0.1)


def test_refresh_standard_rows_after_nominal_change(ctl):
    c = ctl.state.add_contributor(Contributor("", "bore", nominal_mm=25.0))
    ctl.apply_standard(c.id, "H7")
    ctl.state.update_contributor(c.id, nominal_mm=40.0)
    assert ctl.refresh_standard_rows() == [] and c.upper_mm == pytest.approx(0.025)
    ctl.state.update_contributor(c.id, nominal_mm=900.0)
    assert any("outside the supported" in e for e in ctl.refresh_standard_rows())


def test_session_roundtrip_with_step_relink(ctl, step_file, tmp_path):
    ctl.load_step(step_file)
    ctl.state.meta.name = "Demo"
    ctl.state.set_unit(Unit.INCH)
    ctl.state.set_settings(lsl_mm=0.1, mc_samples=20_000)
    ctl.state.add_contributor(Contributor("", "gap", 2.5, Direction.PLUS, ToleranceMode.BILATERAL, upper_mm=0.1, lower_mm=-0.05,
                                          distribution=Distribution.TRIANGULAR, flagged=True, step_refs=["S1", "S2"]))
    path = ctl.save_session(tmp_path / "proj" / "demo.tsproj")
    data = json.loads(path.read_text())
    assert data["format"] == "tolstack.session" and data["step"]["sha256"] == ctl.step_model.sha256

    ctl2 = StackupController(tolerances=ctl.tolerances)
    warnings = ctl2.open_session(path)
    st = ctl2.state
    assert st.meta.name == "Demo" and st.unit is Unit.INCH and st.settings.lsl_mm == 0.1 and st.settings.mc_samples == 20_000
    assert st.contributors == ctl.state.contributors
    assert ctl2.step_model is not None and ctl2.step_model.sha256 == ctl.step_model.sha256 and warnings == []


def test_session_warns_on_missing_or_changed_step(ctl, step_file, tmp_path):
    ctl.load_step(step_file)
    path = ctl.save_session(tmp_path / "s.tsproj")
    step_file.write_bytes(step_file.read_bytes() + b"\n")        # changes the hash, still valid STEP text
    other = StackupController(tolerances=ctl.tolerances)
    assert any("hash mismatch" in w for w in other.open_session(path))
    step_file.unlink()
    again = StackupController(tolerances=ctl.tolerances)
    assert any("not found" in w for w in again.open_session(path)) and again.step_model is None


def test_bad_session_files(tmp_path):
    p = tmp_path / "x.tsproj"
    p.write_text("{not json")
    with pytest.raises(ValueError):
        ProjectState.load(p)
    p.write_text(json.dumps({"format": "other"}))
    with pytest.raises(ValueError):
        ProjectState.load(p)
    p.write_text(json.dumps({"format": "tolstack.session", "version": 99}))
    with pytest.raises(ValueError):
        ProjectState.load(p)
