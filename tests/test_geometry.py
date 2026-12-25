"""Slice 1 tests: STEP loading and measurement against a generated sample with known dimensions."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from make_sample_step import build_sample                                   # noqa: E402
from tolstack.geometry.measure import MeasureError, clearance, face_to_face, measure, min_distance, point_to_point  # noqa: E402
from tolstack.geometry.step_loader import StepLoadError, load_step        # noqa: E402


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    return load_step(build_sample(tmp_path_factory.mktemp("step") / "sample.step"))


def test_inventory(model):
    assert len(model.solids) == 2 and len(model.faces) == 14 and len(model.edges) == 30
    plate = model.solids["S1"]
    assert plate.bbox.size == pytest.approx((100, 40, 10), abs=1e-6)
    assert plate.volume_mm3 == pytest.approx(100 * 40 * 10 - 2 * 3.14159265 * 9 * 10, rel=1e-4)
    assert len(model.sha256) == 64 and "Solids    : 2" in model.summary()


def test_hole_pitch_is_axis_to_axis_distance(model):
    cyls = [f for f in model.faces.values() if f.kind == "cylinder"]
    assert len(cyls) == 2 and all(f.radius == pytest.approx(3.0) for f in cyls)
    m = face_to_face(model, cyls[0].id, cyls[1].id)
    assert m.kind == "axis_axis" and m.value_mm == pytest.approx(60.0, abs=1e-6)
    assert m.min_distance_mm == pytest.approx(60.0 - 6.0, abs=1e-6)      # gap between the hole walls


def test_plane_to_plane_spacing_and_clearance(model):
    planes = [f for f in model.faces.values() if f.kind == "plane"]
    end_plate = next(f for f in planes if f.solid_id == "S1" and f.normal[0] > 0.99)
    face_bracket = next(f for f in planes if f.solid_id == "S2" and f.normal[0] < -0.99)
    m = face_to_face(model, end_plate.id, face_bracket.id)
    assert m.kind == "plane_plane" and m.value_mm == pytest.approx(2.5, abs=1e-6)
    assert clearance(model, "S1", "S2") == pytest.approx(2.5, abs=1e-6)
    assert min_distance(model, end_plate.id, face_bracket.id).value_mm == pytest.approx(2.5, abs=1e-6)


def test_point_to_point_and_auto_dispatch(model):
    assert point_to_point(model, (0, 0, 0), (3, 4, 0)).value_mm == pytest.approx(5.0)
    assert measure(model, "S1", "S2").kind == "min_distance"
    assert measure(model, "S1", "S2", mode="points").kind == "point_point"


def test_errors(model, tmp_path):
    with pytest.raises(MeasureError):
        point_to_point(model, "S9-F1", (0, 0, 0))
    with pytest.raises(StepLoadError):
        load_step(tmp_path / "missing.step")
    bad = tmp_path / "bad.step"
    bad.write_text("this is not a step file")
    with pytest.raises(StepLoadError):
        load_step(bad)
    txt = tmp_path / "x.txt"
    txt.write_text("x")
    with pytest.raises(StepLoadError):
        load_step(txt)
