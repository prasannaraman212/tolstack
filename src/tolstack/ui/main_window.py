"""Main window: wires the geometry panel, stack-up table, results panel and menus to the controller."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDockWidget, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QTableView, QTabWidget, QToolBar, QVBoxLayout, QWidget)

from .. import __version__
from ..engine import Contributor
from ..geometry.step_loader import StepLoadError
from ..report import export_report
from ..state import StackupController
from ..units import Unit
from .contributor_model import (C_DIR, C_DIST, C_ID, C_LABEL, C_MODE, C_SRC, DIR_LABELS, DIST_LABELS, MODE_LABELS,
                                ContributorTableModel)
from .delegates import ComboDelegate
from .dialogs import ToleranceDialog
from .geometry_panel import GeometryPanel
from .preview3d import GeometryPreview
from .results_panel import ResultsPanel

ABOUT = f"""<b>TolStack {__version__}</b><br>Tolerance stack-up with STEP measurement, ISO 286 / ISO 2768 lookup,
worst case / RSS / Monte Carlo and report export.<br><br>All values are stored in millimetres; the toolbar unit switch only
changes how they are shown and entered.<br>Tolerance tables are embedded for offline use - verify critical values against the standards."""


class MainWindow(QMainWindow):
    confirm_on_close = True        # set False in automated tests / scripted use to skip the save prompt

    def __init__(self, controller: StackupController | None = None) -> None:
        super().__init__()
        self.ctl = controller or StackupController()
        self.state = self.ctl.state
        self._dirty = False
        self.setWindowTitle("TolStack")
        self.resize(1500, 900)

        self.model = ContributorTableModel(self.ctl)
        self.model.errorRaised.connect(self.report_error)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setItemDelegateForColumn(C_DIR, ComboDelegate(DIR_LABELS, self.table))
        self.table.setItemDelegateForColumn(C_MODE, ComboDelegate(list(MODE_LABELS.values()), self.table))
        self.table.setItemDelegateForColumn(C_DIST, ComboDelegate(DIST_LABELS, self.table))
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(C_LABEL, QHeaderView.Stretch)
        hh.setSectionResizeMode(C_SRC, QHeaderView.Stretch)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_buttons())

        self.geometry = GeometryPanel(self.ctl)
        self.preview = GeometryPreview()
        self.results = ResultsPanel(self.ctl)
        self.geometry.selectionChanged.connect(self.preview.highlight)
        self.geometry.contributorAdded.connect(self.select_contributor)
        self.results.runMcRequested.connect(self.run_monte_carlo)

        self._build_central()
        self._build_docks()
        self._build_actions()
        self.unit_box = QComboBox()
        self.unit_box.addItem("mm", Unit.MM)
        self.unit_box.addItem("inch", Unit.INCH)
        self._build_toolbar()
        self.statusBar().showMessage("Open a STEP file to start measuring, or add dimensions by hand.")

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.recompute_now)
        self.state.subscribe(self._on_state)
        self.unit_box.currentIndexChanged.connect(lambda i: self.state.set_unit(self.unit_box.itemData(i)))
        self._update_buttons()
        self.recompute_now()

    # ------------------------------------------------------------------ construction
    def _build_central(self) -> None:
        self.btn: dict[str, QPushButton] = {}
        bar = QHBoxLayout()
        for key, text in (("add", "Add dimension"), ("dup", "Duplicate"), ("remove", "Remove"), ("up", "Move up"), ("down", "Move down"),
                          ("flag", "Flag / unflag"), ("enable", "Include / exclude"), ("lookup", "Standard tolerance...")):
            b = QPushButton(text)
            self.btn[key] = b
            bar.addWidget(b)
        bar.addStretch(1)
        self.btn["add"].clicked.connect(self.add_manual)
        self.btn["dup"].clicked.connect(self.duplicate_selected)
        self.btn["remove"].clicked.connect(self.remove_selected)
        self.btn["up"].clicked.connect(lambda: self.move_selected(-1))
        self.btn["down"].clicked.connect(lambda: self.move_selected(+1))
        self.btn["flag"].clicked.connect(self.toggle_flag_selected)
        self.btn["enable"].clicked.connect(self.toggle_enabled_selected)
        self.btn["lookup"].clicked.connect(self.open_lookup)
        stack = QWidget()
        lay = QVBoxLayout(stack)
        lay.addLayout(bar)
        lay.addWidget(self.table, 1)
        lay.addWidget(QLabel("Edit cells directly. 'Dir' + means a bigger dimension opens the gap, - closes it. 'Nom' unticked = deviation-only row "
                             "(hole float, position error) that adds variation but no nominal."))
        tabs = QTabWidget()
        tabs.addTab(stack, "Stack-up")
        tabs.addTab(self.preview, "3-D preview")
        self.setCentralWidget(tabs)

    def _build_docks(self) -> None:
        left = QDockWidget("STEP geometry & measurement", self)
        left.setWidget(self.geometry)
        left.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        right = QDockWidget("Results & settings", self)
        right.setWidget(self.results)
        right.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(Qt.LeftDockWidgetArea, left)
        self.addDockWidget(Qt.RightDockWidgetArea, right)
        self.resizeDocks([left, right], [380, 520], Qt.Horizontal)

    def _action(self, text: str, slot, shortcut: str | None = None) -> QAction:
        a = QAction(text, self)
        a.triggered.connect(lambda _=False: slot())
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        return a

    def _build_actions(self) -> None:
        self.act = {
            "open_step": self._action("Open STEP...", self.open_step_dialog, "Ctrl+O"),
            "open_session": self._action("Open session...", self.open_session_dialog, "Ctrl+Shift+O"),
            "save": self._action("Save session", self.save_session, "Ctrl+S"),
            "save_as": self._action("Save session as...", self.save_session_as, "Ctrl+Shift+S"),
            "export": self._action("Export report...", self.export_dialog, "Ctrl+E"),
            "quit": self._action("Quit", self.close, "Ctrl+Q"),
            "add": self._action("Add dimension", self.add_manual, "Ctrl+N"),
            "remove": self._action("Remove selected", self.remove_selected, "Del"),
            "up": self._action("Move up", lambda: self.move_selected(-1), "Alt+Up"),
            "down": self._action("Move down", lambda: self.move_selected(1), "Alt+Down"),
            "lookup": self._action("Standard tolerance lookup...", self.open_lookup, "Ctrl+T"),
            "mc": self._action("Run Monte Carlo", self.run_monte_carlo, "F5"),
            "about": self._action("About", lambda: QMessageBox.about(self, "TolStack", ABOUT)),
        }
        m = self.menuBar()
        f = m.addMenu("&File")
        for k in ("open_step", "open_session", "save", "save_as", "export", "quit"):
            f.addAction(self.act[k])
        e = m.addMenu("&Edit")
        for k in ("add", "remove", "up", "down", "lookup"):
            e.addAction(self.act[k])
        t = m.addMenu("&Tools")
        t.addAction(self.act["mc"])
        m.addMenu("&Help").addAction(self.act["about"])

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main")
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(tb)
        for k in ("open_step", "open_session", "save", "export"):
            tb.addAction(self.act[k])
        tb.addSeparator()
        tb.addWidget(QLabel(" Units: "))
        tb.addWidget(self.unit_box)
        tb.addSeparator()
        tb.addAction(self.act["mc"])

    # ------------------------------------------------------------------ messages
    def report_error(self, message: str) -> None:
        self.statusBar().showMessage(message, 8000)
        QMessageBox.warning(self, "TolStack", message)

    def report_info(self, message: str) -> None:
        self.statusBar().showMessage(message, 8000)
        QMessageBox.information(self, "TolStack", message)

    # ------------------------------------------------------------------ state events
    def _on_state(self, event: str) -> None:
        if event == "loaded":
            self._dirty = False
            self._sync_unit_box()
            self.results.refresh_settings()
            self.geometry.set_model(self.ctl.step_model)
            self.preview.set_model(self.ctl.step_model)
            self.model.refresh()
        else:
            self._dirty = True
        if event == "contributors":
            self.model.refresh()
        elif event == "unit":
            self._sync_unit_box()
            self.model.headerDataChanged.emit(Qt.Horizontal, 0, self.model.columnCount() - 1)
            self.model.refresh()
            self.results.refresh_settings()
            self.geometry.refresh_units()
        self._update_title()
        self._timer.start()

    def _sync_unit_box(self) -> None:
        self.unit_box.blockSignals(True)
        self.unit_box.setCurrentIndex(0 if self.state.unit is Unit.MM else 1)
        self.unit_box.blockSignals(False)

    def _update_title(self) -> None:
        name = self.state.meta.name
        path = f" - {self.state.session_path.name}" if self.state.session_path else ""
        self.setWindowTitle(f"TolStack - {name}{path}{' *' if self._dirty else ''}")

    def recompute_now(self) -> None:
        """Recalculate immediately (the timer calls this 120 ms after the last change)."""
        r = self.ctl.recompute(run_mc=self.results.auto_mc.isChecked())
        self.model.set_percentages(r.contributions)
        self.results.show_result(r)

    def run_monte_carlo(self) -> None:
        r = self.ctl.recompute(run_mc=True)
        self.model.set_percentages(r.contributions)
        self.results.show_result(r)
        self.statusBar().showMessage("Monte Carlo finished", 3000)

    # ------------------------------------------------------------------ files
    def open_step_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open STEP file", "", "STEP files (*.step *.stp);;All files (*)")
        if path:
            self.load_step(path)

    def load_step(self, path: str | Path) -> bool:
        try:
            model = self.ctl.load_step(path)
        except (StepLoadError, OSError) as exc:
            self.report_error(f"Could not load the STEP file:\n{exc}")
            return False
        self.geometry.set_model(model)
        self.preview.set_model(model)
        self.statusBar().showMessage(f"Loaded {model.path.name}: {len(model.solids)} solid(s), {len(model.faces)} faces", 6000)
        for w in self.ctl.step_warnings:
            self.report_info(w)
        return True

    def open_session_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open session", "", "TolStack sessions (*.tsproj *.json);;All files (*)")
        if path:
            self.open_session(path)

    def open_session(self, path: str | Path) -> bool:
        try:
            warnings = self.ctl.open_session(path)
        except (ValueError, StepLoadError, OSError) as exc:
            self.report_error(f"Could not open the session:\n{exc}")
            return False
        self.recompute_now()
        if warnings:
            self.report_info("\n".join(warnings))
        return True

    def save_session(self) -> bool:
        if self.state.session_path is None:
            return self.save_session_as()
        self.ctl.save_session(self.state.session_path)
        self._dirty = False
        self._update_title()
        return True

    def save_session_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "Save session", f"{self.state.meta.name}.tsproj", "TolStack sessions (*.tsproj)")
        if not path:
            return False
        self.ctl.save_session(path)
        self._dirty = False
        self._update_title()
        return True

    def export_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export report", f"{self.state.meta.name}.html",
                                              "HTML report (*.html);;Excel workbook (*.xlsx);;PDF report (*.pdf)")
        if path:
            self.export_report(path)

    def export_report(self, path: str | Path) -> Path | None:
        try:
            result = self.ctl.recompute(run_mc=True)
            out = export_report(path, self.state, result, self.ctl.step_model)
        except (OSError, ValueError) as exc:
            self.report_error(f"Could not export the report:\n{exc}")
            return None
        self.statusBar().showMessage(f"Report written: {out}", 8000)
        return out

    # ------------------------------------------------------------------ table actions
    def selected_ids(self) -> list[str]:
        rows = sorted({i.row() for i in self.table.selectionModel().selectedIndexes()})
        return [self.state.contributors[r].id for r in rows if r < len(self.state.contributors)]

    def select_contributor(self, cid: str) -> None:
        row = self.state.index_of(cid)
        self.table.selectRow(row)
        self.table.scrollTo(self.model.index(row, C_ID))

    def add_manual(self) -> None:
        c = self.state.add_contributor(Contributor("", "New dimension"))
        self.select_contributor(c.id)
        self.table.edit(self.model.index(self.state.index_of(c.id), C_LABEL))

    def remove_selected(self) -> None:
        for cid in self.selected_ids():
            self.state.remove_contributor(cid)

    def duplicate_selected(self) -> None:
        last = None
        for cid in self.selected_ids():
            last = self.state.duplicate_contributor(cid)
        if last:
            self.select_contributor(last.id)

    def move_selected(self, delta: int) -> None:
        ids = self.selected_ids()
        for cid in (ids if delta < 0 else reversed(ids)):
            self.state.move_contributor(cid, delta)
        self._reselect(ids)

    def _reselect(self, ids: list[str]) -> None:
        """Restore the row selection by contributor id (rows may have moved)."""
        sel = self.table.selectionModel()
        sel.clearSelection()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for cid in ids:
            sel.select(self.model.index(self.state.index_of(cid), 0), flags)

    def toggle_flag_selected(self) -> None:
        for cid in self.selected_ids():
            self.state.update_contributor(cid, flagged=not self.state.get(cid).flagged)

    def toggle_enabled_selected(self) -> None:
        for cid in self.selected_ids():
            self.state.update_contributor(cid, enabled=not self.state.get(cid).enabled)

    def open_lookup(self) -> None:
        ids = self.selected_ids()
        dlg = ToleranceDialog(self.ctl, ids[0] if ids else None, self)
        dlg.exec()

    def _update_buttons(self) -> None:
        has = bool(self.table.selectionModel().hasSelection())
        for k in ("dup", "remove", "up", "down", "flag", "enable", "lookup"):
            self.btn[k].setEnabled(has)

    # ------------------------------------------------------------------ closing
    def closeEvent(self, event) -> None:
        if self.confirm_on_close and self._dirty and self.state.contributors:
            answer = QMessageBox.question(self, "TolStack", "Save the current session before closing?",
                                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel or (answer == QMessageBox.Save and not self.save_session()):
                event.ignore()
                return
        event.accept()
