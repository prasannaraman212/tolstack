"""Geometry browser + measurement panel (left dock)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..engine import Direction
from ..geometry.measure import Measurement, MeasureError
from ..geometry.step_loader import StepModel
from ..state import StackupController
from ..units import MM_PER_INCH, Unit, fmt

MODES = [("Auto (face-aware)", "auto"), ("Minimum distance", "min"), ("Point to point", "points")]


def describe_measurement(m: Measurement, unit: Unit) -> str:
    extra = f"   (min gap {fmt(m.min_distance_mm, unit)} {unit.value})" if m.min_distance_mm is not None and m.kind != "min_distance" else ""
    ang = f"   angle {m.angle_deg:.2f} deg" if m.angle_deg else ""
    return f"{m.refs[0]} <-> {m.refs[1]}   {m.kind}: {fmt(m.value_mm, unit)} {unit.value}{extra}{ang}"


def iter_items(tree: QTreeWidget):
    """Depth-first generator over every item of a QTreeWidget."""
    def walk(item):
        yield item
        for i in range(item.childCount()):
            yield from walk(item.child(i))
    for i in range(tree.topLevelItemCount()):
        yield from walk(tree.topLevelItem(i))


class GeometryPanel(QWidget):
    selectionChanged = Signal(list)         # ids currently selected in the tree
    measurementMade = Signal(object)        # Measurement
    contributorAdded = Signal(str)          # new contributor id

    def __init__(self, controller: StackupController) -> None:
        super().__init__()
        self.ctl = controller
        self.model: StepModel | None = None
        self.last: Measurement | None = None

        self.summary = QLabel("No STEP file loaded")
        self.summary.setWordWrap(True)
        self.filter = QLineEdit(placeholderText="filter: plane, cylinder, circle, S1-F3 ...")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Item", "Type", "Size"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setUniformRowHeights(True)
        self.mode = QComboBox()
        for text, key in MODES:
            self.mode.addItem(text, key)
        self.measure_btn = QPushButton("Measure selected pair")
        self.results = QListWidget()
        self.results.setMaximumHeight(110)
        self.direction = QComboBox()
        self.direction.addItems(["+ (adds to gap)", "- (subtracts from gap)"])
        self.label_edit = QLineEdit(placeholderText="dimension name (optional)")
        self.add_btn = QPushButton("Add to stack-up")

        box = QGroupBox("Measure")
        bl = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(self.mode)
        row.addWidget(self.measure_btn)
        bl.addLayout(row)
        bl.addWidget(self.results)
        row2 = QHBoxLayout()
        row2.addWidget(self.direction)
        row2.addWidget(self.add_btn)
        bl.addWidget(self.label_edit)
        bl.addLayout(row2)
        lay = QVBoxLayout(self)
        lay.addWidget(self.summary)
        lay.addWidget(self.filter)
        lay.addWidget(self.tree, 1)
        lay.addWidget(QLabel("Ctrl-click two faces / edges / solids, then Measure."))
        lay.addWidget(box)

        self.filter.textChanged.connect(self._apply_filter)
        self.tree.itemSelectionChanged.connect(lambda: self.selectionChanged.emit(self.selected_ids()))
        self.measure_btn.clicked.connect(self.measure_selected)
        self.add_btn.clicked.connect(self.add_last_to_stackup)

    # -- population ------------------------------------------------------------
    def set_model(self, model: StepModel | None) -> None:
        self.model = model
        self.last = None
        self.results.clear()
        self.tree.clear()
        if model is None:
            self.summary.setText("No STEP file loaded")
            return
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setText(model.summary().replace("\n", "<br>").replace("  ", "&nbsp;&nbsp;"))
        for s in model.solids.values():
            top = QTreeWidgetItem([f"{s.id}  {s.name}", "solid", ""])
            top.setData(0, Qt.UserRole, s.id)
            self.tree.addTopLevelItem(top)
            fg = QTreeWidgetItem(top, [f"Faces ({len(s.face_ids)})"])
            eg = QTreeWidgetItem(top, [f"Edges ({len(s.edge_ids)})"])
            for fid in s.face_ids:
                f = model.faces[fid]
                it = QTreeWidgetItem(fg, [fid, f.kind + (f"  R{f.radius:.3f}" if f.radius else ""), ""])
                it.setData(0, Qt.UserRole, fid)
            for eid in s.edge_ids:
                e = model.edges[eid]
                it = QTreeWidgetItem(eg, [eid, e.kind + (f"  R{e.radius:.3f}" if e.radius else ""), ""])
                it.setData(0, Qt.UserRole, eid)
            top.setExpanded(True)
        self.refresh_units()
        for i in range(3):
            self.tree.resizeColumnToContents(i)

    def refresh_units(self) -> None:
        """Re-render the Size column (area / length) in the current display unit."""
        if self.model is None:
            return
        unit = self.ctl.state.unit
        k = 1.0 / (MM_PER_INCH ** 2) if unit is Unit.INCH else 1.0
        unit_txt = "in2" if unit is Unit.INCH else "mm2"
        for item in iter_items(self.tree):
            rid = item.data(0, Qt.UserRole)
            if rid in self.model.faces:
                item.setText(2, f"{self.model.faces[rid].area_mm2 * k:.3f} {unit_txt}")
            elif rid in self.model.edges:
                item.setText(2, f"{fmt(self.model.edges[rid].length_mm, unit)} {unit.value}")
            elif rid in self.model.solids:
                sx, sy, sz = self.model.solids[rid].bbox.size
                item.setText(2, f"{fmt(sx, unit)} x {fmt(sy, unit)} x {fmt(sz, unit)} {unit.value}")

    def _apply_filter(self, text: str) -> None:
        text = text.strip().lower()
        solids = self.model.solids if self.model else {}
        for item in iter_items(self.tree):
            rid = item.data(0, Qt.UserRole)
            if rid is None or rid in solids:
                continue
            item.setHidden(bool(text) and text not in f"{item.text(0)} {item.text(1)}".lower())

    # -- selection / measurement -----------------------------------------------------
    def selected_ids(self) -> list[str]:
        return [i.data(0, Qt.UserRole) for i in self.tree.selectedItems() if i.data(0, Qt.UserRole)]

    def select_ids(self, ids: list[str]) -> None:
        self.tree.blockSignals(True)
        self.tree.clearSelection()
        for item in iter_items(self.tree):
            if item.data(0, Qt.UserRole) in ids:
                item.setSelected(True)
        self.tree.blockSignals(False)
        self.selectionChanged.emit(self.selected_ids())      # one notification instead of one per item

    def measure_ids(self, a: str, b: str, mode: str | None = None) -> Measurement | None:
        try:
            m = self.ctl.measure(a, b, mode or self.mode.currentData())
        except (MeasureError, RuntimeError, KeyError) as exc:
            self.results.addItem(f"! {exc}")
            return None
        self.last = m
        self.results.addItem(describe_measurement(m, self.ctl.state.unit))
        self.results.scrollToBottom()
        self.measurementMade.emit(m)
        return m

    def measure_selected(self) -> Measurement | None:
        ids = self.selected_ids()
        if len(ids) != 2:
            self.results.addItem("! select exactly two items to measure")
            return None
        return self.measure_ids(ids[0], ids[1])

    def add_last_to_stackup(self) -> str | None:
        if self.last is None:
            self.results.addItem("! measure something first")
            return None
        direction = Direction.PLUS if self.direction.currentIndex() == 0 else Direction.MINUS
        c = self.ctl.add_from_measurement(self.last, self.label_edit.text().strip(), direction)
        self.contributorAdded.emit(c.id)
        return c.id
