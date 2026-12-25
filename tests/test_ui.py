"""UI workflow tests (PySide6, offscreen)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt                                              # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_sample_step import build_sample                                  # noqa: E402
from tolstack.engine import Contributor, Direction, ToleranceMode           # noqa: E402
from tolstack.state import StackupController                                # noqa: E402
from tolstack.tolerances import RemoteConfig, ToleranceService              # noqa: E402
from tolstack.ui.contributor_model import (C_CALL, C_DIR, C_FLAG, C_ID, C_LO, C_MODE, C_NOM, C_ON, C_PCT, C_SRC, C_UP)  # noqa: E402
from tolstack.ui.dialogs import ToleranceDialog                              # noqa: E402
from tolstack.ui.main_window import MainWindow                               # noqa: E402
from tolstack.units import Unit                                              # noqa: E402


@pytest.fixture()
def step_file(tmp_path):
    return build_sample(tmp_path / "part.step")


@pytest.fixture()
def win(qtbot, cache):
    ctl = StackupController(tolerances=ToleranceService(cache=cache, remote=RemoteConfig()))
    w = MainWindow(ctl)
    w.confirm_on_close = False                  # never open the "save before closing?" prompt in tests
    qtbot.addWidget(w)
    w.errors, w.infos = [], []
    w.report_error = w.errors.append            # never open modal dialogs in tests
    w.report_info = w.infos.append
    w.model.errorRaised.disconnect()
    w.model.errorRaised.connect(w.errors.append)
    return w


def cell(win, row, col):
    return win.model.index(row, col)


def text(win, row, col):
    return win.model.data(cell(win, row, col), Qt.DisplayRole)


def add(win, label="dim", nominal=10.0, direction=Direction.PLUS, tol=0.1, **kw):
    return win.state.add_contributor(Contributor("", label, nominal, direction, tol_mm=tol, **kw))


def test_startup_is_empty_and_calculates(win):
    assert win.model.rowCount() == 0 and "TolStack" in win.windowTitle()
    win.recompute_now()
    assert win.results.l_wc_b.text() in ("n/a", "PASS", "FAIL")


def test_load_step_measure_add_and_unit_switch(win, step_file):
    assert win.load_step(step_file)
    assert win.geometry.tree.topLevelItemCount() == 2
    cyl = [f.id for f in win.ctl.step_model.faces.values() if f.kind == "cylinder"]
    m = win.geometry.measure_ids(cyl[0], cyl[1])
    assert m.value_mm == pytest.approx(60.0) and "axis_axis" in win.geometry.results.item(0).text()
    win.geometry.label_edit.setText("hole pitch")
    cid = win.geometry.add_last_to_stackup()
    assert win.model.rowCount() == 1 and text(win, 0, C_NOM) == "60.000" and text(win, 0, 3) == "hole pitch"
    assert win.selected_ids() == [cid]
    win.unit_box.setCurrentIndex(1)                                      # values shown in inches, stored in mm
    assert win.state.unit is Unit.INCH and text(win, 0, C_NOM) == "2.3622"
    assert win.model.headerData(C_NOM, Qt.Horizontal, Qt.DisplayRole) == "Nominal (in)"
    assert win.state.contributors[0].nominal_mm == pytest.approx(60.0)
    assert "in2" in win.geometry.tree.topLevelItem(0).child(0).child(0).text(2)
    win.unit_box.setCurrentIndex(0)
    assert text(win, 0, C_NOM) == "60.000"


def test_selection_two_items_and_measure_button(win, step_file):
    win.load_step(step_file)
    win.geometry.select_ids(["S1", "S2"])
    m = win.geometry.measure_selected()
    assert m is not None and m.value_mm == pytest.approx(2.5)
    win.geometry.select_ids(["S1"])
    assert win.geometry.measure_selected() is None and "exactly two" in win.geometry.results.item(win.geometry.results.count() - 1).text()


def test_bad_step_reports_error(win, tmp_path):
    bad = tmp_path / "bad.step"
    bad.write_text("nope")
    assert win.load_step(bad) is False and win.errors and "Could not load" in win.errors[0]


def test_edit_cells_standard_lookup_and_override(win):
    c = add(win, "bore", nominal=25.0, tol=0.0)
    model = win.model
    assert model.setData(cell(win, 0, C_CALL), "H7")
    assert (c.mode, c.callout) == (ToleranceMode.STANDARD, "H7")
    assert text(win, 0, C_UP) == "+0.021" and text(win, 0, C_LO) == "+0.000" and "ISO 286-1 H7" in text(win, 0, C_SRC)
    assert model.setData(cell(win, 0, C_UP), "0.030")                      # editing a standard value = override
    assert c.overridden and text(win, 0, C_SRC) == "manual override of H7" and c.upper_mm == pytest.approx(0.030)
    assert model.setData(cell(win, 0, C_MODE), "symmetric +/-") and c.mode is ToleranceMode.SYMMETRIC and c.tol_mm == pytest.approx(0.015)
    assert model.setData(cell(win, 0, C_DIR), "-") and c.direction is Direction.MINUS
    assert not model.setData(cell(win, 0, C_CALL), "banana") and "cannot understand callout" in win.errors[-1]
    assert not model.setData(cell(win, 0, C_NOM), "abc") and "not a number" in win.errors[-1]
    add(win, "other")
    assert not model.setData(cell(win, 1, C_ID), "C1") and "already exists" in win.errors[-1]


def test_unit_aware_editing_inches_to_mm(win):
    c = add(win, "x", nominal=1.0, tol=0.1)
    win.state.set_unit(Unit.INCH)
    assert win.model.setData(cell(win, 0, C_NOM), "1.0")
    assert c.nominal_mm == pytest.approx(25.4)
    assert win.model.setData(cell(win, 0, C_UP), "0.01") and c.tol_mm == pytest.approx(0.254)
    assert text(win, 0, C_UP) == "+0.0100"


def test_checkboxes_flag_and_exclude_change_results(win):
    a, b = add(win, "a", 10.0, tol=0.1), add(win, "b", 9.0, Direction.MINUS, tol=0.1)
    win.recompute_now()
    both = win.ctl.result.worst_case.half_range_mm
    assert win.model.setData(cell(win, 1, C_ON), Qt.Unchecked, Qt.CheckStateRole) and not b.enabled
    win.recompute_now()
    assert win.ctl.result.worst_case.half_range_mm == pytest.approx(both / 2)
    assert win.model.setData(cell(win, 0, C_FLAG), Qt.Checked, Qt.CheckStateRole) and a.flagged
    assert win.model.data(cell(win, 0, 0), Qt.BackgroundRole) is not None
    assert text(win, 1, C_PCT) == ""                                      # excluded rows have no % contribution


def test_results_panel_pass_fail_charts_and_percentages(win):
    win.state.set_settings(lsl_mm=0.0, mc_samples=20_000)
    add(win, "gap A", 10.0, Direction.PLUS, 0.1)
    add(win, "gap B", 9.5, Direction.MINUS, 0.1)
    win.recompute_now()
    assert win.results.l_wc_b.text() == "PASS" and win.results.l_rss_b.text() == "PASS" and win.results.l_mc_b.text() == "PASS"
    assert len(win.results.hist_fig.axes) >= 1 and len(win.results.par_fig.axes) >= 1
    assert float(text(win, 0, C_PCT)) == pytest.approx(50.0, abs=0.1)
    win.state.update_contributor("C2", nominal_mm=10.3)                  # closes the gap -> interference
    win.recompute_now()
    assert win.results.l_wc_b.text() == "FAIL" and "Cpk" in win.results.l_cap.text()
    assert "mm" in win.results.l_nominal.text()


def test_settings_panel_roundtrip_with_unit_conversion(win):
    win.unit_box.setCurrentIndex(1)                                      # inches
    win.results.usl_on.setChecked(True)
    win.results.usl.setValue(1.0)
    assert win.state.settings.usl_mm == pytest.approx(25.4)
    win.results.rand_seed.setChecked(True)
    assert win.state.settings.mc_seed is None
    win.state.set_settings(lsl_mm=2.54)
    win.results.refresh_settings()
    assert win.results.lsl.value() == pytest.approx(0.1)
    win.unit_box.setCurrentIndex(0)
    assert win.results.usl.value() == pytest.approx(25.4) and win.results.unit_label.text() == "mm"


def test_reorder_duplicate_remove_buttons(win):
    for n in "abc":
        add(win, n)
    win.table.selectRow(2)
    win.move_selected(-1)
    assert [c.label for c in win.state.contributors] == ["a", "c", "b"] and win.selected_ids() == ["C3"]
    win.duplicate_selected()
    assert len(win.state.contributors) == 4
    win.table.selectRow(0)
    win.toggle_flag_selected()
    win.toggle_enabled_selected()
    assert win.state.contributors[0].flagged and not win.state.contributors[0].enabled
    win.table.selectRow(0)
    win.remove_selected()
    assert len(win.state.contributors) == 3


def test_tolerance_dialog_apply_and_override(win):
    c = add(win, "bore", nominal=25.0, tol=0.0)
    dlg = ToleranceDialog(win.ctl, c.id)
    dlg.callout.setCurrentText("g6")
    assert dlg.result is not None and "ISO 286-1 g6" in dlg.info.text()
    assert dlg.apply_standard() and (c.upper_mm, c.lower_mm) == pytest.approx((-0.007, -0.020))
    dlg.upper.setValue(-0.005)
    assert dlg.apply_override() and c.overridden and c.upper_mm == pytest.approx(-0.005)
    dlg.callout.setCurrentText("zzz")
    assert dlg.result is None and "cannot understand" in dlg.info.text()


def test_session_save_open_and_title(win, step_file, tmp_path, qtbot, cache):
    win.load_step(step_file)
    add(win, "gap", 2.5, tol=0.05, flagged=True)
    win.state.set_unit(Unit.INCH)
    win.state.meta.name = "Demo"
    path = tmp_path / "demo.tsproj"
    win.ctl.save_session(path)
    ctl2 = StackupController(tolerances=ToleranceService(cache=cache, remote=RemoteConfig()))
    w2 = MainWindow(ctl2)
    w2.confirm_on_close = False
    qtbot.addWidget(w2)
    w2.report_info = lambda m: None
    assert w2.open_session(path)
    assert w2.state.unit is Unit.INCH and w2.unit_box.currentIndex() == 1
    assert [c.label for c in w2.state.contributors] == ["gap"] and w2.state.contributors[0].flagged
    assert w2.geometry.tree.topLevelItemCount() == 2 and "Demo" in w2.windowTitle() and not w2._dirty


@pytest.mark.parametrize("ext", [".html", ".xlsx", ".pdf"])
def test_export_report_from_window(win, tmp_path, ext):
    add(win, "gap A", 10.0, Direction.PLUS, 0.1)
    add(win, "gap B", 9.7, Direction.MINUS, 0.05)
    out = win.export_report(tmp_path / f"rep{ext}")
    assert out is not None and out.is_file() and out.stat().st_size > 2000
    assert win.export_report(tmp_path / "rep.docx") is None and win.errors


def test_dirty_flag_and_title(win):
    assert not win._dirty
    add(win, "x")
    assert win._dirty and win.windowTitle().endswith("*")
