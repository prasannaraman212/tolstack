"""Slice 4 tests: report export and unit handling."""
from __future__ import annotations

import pytest
from openpyxl import load_workbook

from tolstack.engine import Contributor, Direction, Distribution, ToleranceMode, compute_stackup
from tolstack.report import export_report
from tolstack.report.charts import histogram_png, pareto_png
from tolstack.report.data import build_report_data
from tolstack.state import ProjectState
from tolstack.units import Unit

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture()
def state():
    st = ProjectState()
    st.meta.name, st.meta.author = "Cover fit", "QA"
    st.set_step("C:/models/cover.step", "ab" * 32)
    st.set_settings(lsl_mm=0.0, mc_samples=10_000, axis_label="X", closing_label="Gap")
    st.add_contributor(Contributor("", "Cover gap", 25.4, Direction.PLUS, ToleranceMode.STANDARD, callout="H7", upper_mm=0.021, lower_mm=0.0,
                                   tol_source="ISO 286-1 H7 (builtin)", flagged=True))
    st.add_contributor(Contributor("", "Switch width", 25.0, Direction.MINUS, ToleranceMode.SYMMETRIC, tol_mm=0.1,
                                   distribution=Distribution.UNIFORM, tol_source="manual"))
    st.add_contributor(Contributor("", "Hole float", 9.0, Direction.MINUS, ToleranceMode.BILATERAL, upper_mm=0.05, lower_mm=-0.05,
                                   carries_nominal=False, tol_source="manual override of H7", overridden=True))
    st.add_contributor(Contributor("", "Spare", 1.0, enabled=False, tol_mm=0.5))
    return st


def test_charts_are_png(state):
    r = compute_stackup(state.contributors, state.settings)
    assert histogram_png(r, state.settings, Unit.MM)[:8] == PNG and pareto_png(r)[:8] == PNG
    assert histogram_png(compute_stackup(state.contributors, state.settings, run_mc=False), state.settings, Unit.MM) is None


def test_report_data_converts_units(state):
    r = compute_stackup(state.contributors, state.settings)
    mm = build_report_data(state, r)
    state.set_unit(Unit.INCH)
    inch = build_report_data(state, r)
    assert mm.dimensions[0].nominal == pytest.approx(25.4) and inch.dimensions[0].nominal == pytest.approx(1.0)
    assert inch.dimensions[0].upper == pytest.approx(0.021 / 25.4)
    assert inch.step_name == "cover.step" and inch.unit is Unit.INCH
    assert [m["method"].split()[0] for m in inch.methods] == ["Worst", "RSS", "Monte"]


def test_html_report_content(state, tmp_path):
    html = export_report(tmp_path / "r.html", state).read_text(encoding="utf-8")
    for needle in ("Cover fit", "ab" * 32, "cover.step", "Worst case", "RSS", "Monte Carlo", "H7", "manual override of H7",
                   "data:image/png;base64", "C1", "C4", "(excluded)", "Axis / sign convention", "mm"):
        assert needle in html, needle
    assert html.count("data:image/png;base64") == 2 and ("PASS" in html or "FAIL" in html)


def test_html_report_in_inches(state, tmp_path):
    state.set_unit(Unit.INCH)
    html = export_report(tmp_path / "inch.html", state).read_text(encoding="utf-8")
    assert "Display unit</b></td><td>inch</td>" in html and "1.0000" in html          # 25.4 mm -> 1.0000 inch


def test_excel_report(state, tmp_path):
    wb = load_workbook(export_report(tmp_path / "r.xlsx", state))
    assert wb.sheetnames == ["Summary", "Dimensions", "MonteCarlo", "Pareto", "Settings"]
    dims = wb["Dimensions"]
    assert dims["A2"].value == "C1" and dims["D2"].value == pytest.approx(25.4)
    assert dims["I2"].value == "=D2+G2" and dims["J2"].value == "=D2+H2"           # live limit formulas
    assert dims["N5"].value == "no" and dims["O2"].value == "yes"                   # excluded / flagged
    assert wb["Summary"]["B3"].value == "Cover fit" and len(wb["Summary"]._images) == 2
    assert wb["MonteCarlo"]["B2"].value is not None and len(wb["MonteCarlo"]._charts) == 1


def test_excel_report_inches_header_and_values(state, tmp_path):
    state.set_unit(Unit.INCH)
    wb = load_workbook(export_report(tmp_path / "i.xlsx", state))
    assert wb["Dimensions"]["D1"].value == "Nominal (inch)" and wb["Dimensions"]["D2"].value == pytest.approx(1.0)


def test_pdf_report(state, tmp_path):
    data = export_report(tmp_path / "r.pdf", state).read_bytes()
    assert data[:5] == b"%PDF-" and len(data) > 20_000 and b"%%EOF" in data[-1024:]


def test_unsupported_extension_and_empty_state(tmp_path):
    with pytest.raises(ValueError):
        export_report(tmp_path / "r.docx", ProjectState())
    html = export_report(tmp_path / "e.html", ProjectState()).read_text(encoding="utf-8")
    assert "no enabled contributors" in html
