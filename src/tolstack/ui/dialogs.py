"""Standard-tolerance lookup dialog (with manual override)."""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox, QLabel, QPushButton,
                               QVBoxLayout)

from ..state import StackupController
from ..tolerances import ToleranceLookupError
from ..tolerances.models import ToleranceResult
from ..units import fmt, from_mm, to_mm

PRESETS = ["H7", "H8", "h6", "g6", "f7", "k6", "m6", "n6", "p6", "K7", "JS9", "D10", "m", "f", "c", "v", "2768-m-R", "1PL", "2PL", "3PL"]


class ToleranceDialog(QDialog):
    """Look up ISO 286 / ISO 2768 / drawing-block tolerances; optionally override and apply to a contributor."""

    def __init__(self, controller: StackupController, contributor_id: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.ctl, self.cid = controller, contributor_id
        self.result: ToleranceResult | None = None
        unit = controller.state.unit
        self.setWindowTitle("Standard tolerance lookup")
        self.nominal = QDoubleSpinBox()
        self.nominal.setRange(0.0, 1e6)
        self.nominal.setDecimals(4)
        self.callout = QComboBox()
        self.callout.setEditable(True)
        self.callout.addItems(PRESETS)
        self.info = QLabel("-")
        self.info.setWordWrap(True)
        self.upper, self.lower = QDoubleSpinBox(), QDoubleSpinBox()
        for s in (self.upper, self.lower):
            s.setRange(-1e6, 1e6)
            s.setDecimals(4)
        self.apply_btn = QPushButton("Apply standard value")
        self.override_btn = QPushButton("Apply manual override")

        form = QFormLayout()
        form.addRow(f"Nominal ({unit.value})", self.nominal)
        form.addRow("Callout", self.callout)
        form.addRow("Result", self.info)
        ov = QGroupBox("Manual override (custom drawing dimension)")
        ol = QFormLayout(ov)
        ol.addRow(f"Upper deviation ({unit.value})", self.upper)
        ol.addRow(f"Lower deviation ({unit.value})", self.lower)
        ol.addRow(self.override_btn)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.apply_btn)
        lay.addWidget(ov)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        if contributor_id:
            c = controller.state.get(contributor_id)
            self.nominal.setValue(from_mm(c.nominal_mm, unit))
            if c.callout:
                self.callout.setCurrentText(c.callout)
        self.nominal.valueChanged.connect(self.update_preview)
        self.callout.currentTextChanged.connect(self.update_preview)
        self.apply_btn.clicked.connect(self.apply_standard)
        self.override_btn.clicked.connect(self.apply_override)
        self.update_preview()

    def update_preview(self, *_) -> ToleranceResult | None:
        unit = self.ctl.state.unit
        try:
            r = self.ctl.lookup(to_mm(self.nominal.value(), unit), self.callout.currentText())
        except ToleranceLookupError as exc:
            self.result = None
            self.info.setText(f"<span style='color:#b00020'>{exc}</span>")
            return None
        self.result = r
        self.upper.setValue(from_mm(r.upper_mm, unit))
        self.lower.setValue(from_mm(r.lower_mm, unit))
        self.info.setText(f"{r.standard} {r.callout}: {fmt(r.upper_mm, unit, True)} / {fmt(r.lower_mm, unit, True)} {unit.value}; "
                          f"band {fmt(r.band_mm, unit)}; limits {fmt(r.min_limit_mm, unit)} ... {fmt(r.max_limit_mm, unit)}<br>"
                          f"<small>source: {r.meta.describe()}</small>")
        return r

    def apply_standard(self) -> bool:
        if self.result is None or not self.cid:
            return False
        self.ctl.state.update_contributor(self.cid, nominal_mm=to_mm(self.nominal.value(), self.ctl.state.unit))
        self.ctl.apply_standard(self.cid, self.callout.currentText())
        return True

    def apply_override(self) -> bool:
        if not self.cid:
            return False
        unit = self.ctl.state.unit
        try:
            self.ctl.override(self.cid, to_mm(self.upper.value(), unit), to_mm(self.lower.value(), unit))
        except ToleranceLookupError as exc:
            self.info.setText(f"<span style='color:#b00020'>{exc}</span>")
            return False
        return True
