"""Qt table model for the stack-up contributors.

The model holds **no data of its own**: every cell reads from / writes to the
:class:`~tolstack.state.ProjectState` through the controller, so the table, the
results and the saved session can never disagree.  Values are shown in the
project's display unit (mm or inch) and converted back to mm on edit.
"""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QBrush, QColor

from ..engine import Contributor, Direction, Distribution, ToleranceMode
from ..state import StackupController
from ..tolerances import ToleranceLookupError
from ..units import fmt, to_mm

COLS = ["On", "Flag", "ID", "Dimension", "Nominal", "Dir", "Tolerance mode", "Callout", "Tol +", "Tol -", "Distribution",
        "Coef", "Nom", "Tolerance source", "% var"]
C_ON, C_FLAG, C_ID, C_LABEL, C_NOM, C_DIR, C_MODE, C_CALL, C_UP, C_LO, C_DIST, C_COEF, C_CARRY, C_SRC, C_PCT = range(len(COLS))
CHECK_COLS = (C_ON, C_FLAG, C_CARRY)
READONLY = (C_SRC, C_PCT)
MODE_LABELS = {ToleranceMode.STANDARD: "standard lookup", ToleranceMode.SYMMETRIC: "symmetric +/-",
               ToleranceMode.UNILATERAL_UPPER: "unilateral upper", ToleranceMode.UNILATERAL_LOWER: "unilateral lower",
               ToleranceMode.BILATERAL: "bilateral +/-"}
MODE_BY_LABEL = {v: k for k, v in MODE_LABELS.items()}
DIST_LABELS = [d.value for d in Distribution]
DIR_LABELS = ["+", "-"]
FLAG_BG, OFF_FG, BAD_FG = QColor("#FFF3B0"), QColor("#9A9A9A"), QColor("#B00020")


class ContributorTableModel(QAbstractTableModel):
    errorRaised = Signal(str)

    def __init__(self, controller: StackupController) -> None:
        super().__init__()
        self.ctl = controller
        self.percent: dict[str, float] = {}
        self._ids: list[str] = []

    @property
    def state(self):
        return self.ctl.state

    # -- structure --------------------------------------------------------------
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.state.contributors)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            unit = self.state.unit.value
            return {C_NOM: f"Nominal ({unit})", C_UP: f"Tol + ({unit})", C_LO: f"Tol - ({unit})"}.get(section, COLS[section])
        if orientation == Qt.Vertical and role == Qt.DisplayRole:
            return section + 1
        return None

    def refresh(self) -> None:
        """Re-read everything. Rows are only rebuilt when the set/order of ids changed (keeps selection while editing)."""
        ids = [c.id for c in self.state.contributors]
        if ids == self._ids and ids:
            self.dataChanged.emit(self.index(0, 0), self.index(len(ids) - 1, len(COLS) - 1))
            return
        self.beginResetModel()
        self._ids = ids
        self.endResetModel()

    def set_percentages(self, rows) -> None:
        self.percent = {r.id: r.variance_pct for r in rows}
        if self.rowCount():
            self.dataChanged.emit(self.index(0, C_PCT), self.index(self.rowCount() - 1, C_PCT))

    def contributor(self, row: int) -> Contributor:
        return self.state.contributors[row]

    # -- display ----------------------------------------------------------------------
    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid():
            return None
        c, col, unit = self.contributor(index.row()), index.column(), self.state.unit
        up, lo = c.deviations()
        if role == Qt.CheckStateRole and col in CHECK_COLS:
            on = {C_ON: c.enabled, C_FLAG: c.flagged, C_CARRY: c.carries_nominal}[col]
            return Qt.Checked if on else Qt.Unchecked
        if role in (Qt.DisplayRole, Qt.EditRole) and col not in CHECK_COLS:
            if col == C_ID:
                return c.id
            if col == C_LABEL:
                return c.label
            if col == C_NOM:
                return fmt(c.nominal_mm, unit)
            if col == C_DIR:
                return c.direction.symbol
            if col == C_MODE:
                return MODE_LABELS[c.mode]
            if col == C_CALL:
                return c.callout
            if col == C_UP:
                return fmt(up, unit, signed=True)
            if col == C_LO:
                return fmt(lo, unit, signed=True)
            if col == C_DIST:
                return c.distribution.value
            if col == C_COEF:
                return f"{c.coefficient:g}"
            if col == C_SRC:
                return c.tol_source
            if col == C_PCT:
                p = self.percent.get(c.id)
                return "" if p is None or not c.enabled else f"{p:.1f}"
        if role == Qt.BackgroundRole and c.flagged:
            return QBrush(FLAG_BG)
        if role == Qt.ForegroundRole:
            if not c.enabled:
                return QBrush(OFF_FG)
            if c.validate():
                return QBrush(BAD_FG)
        if role == Qt.ToolTipRole:
            if col == C_SRC and c.overridden:
                return "A standard tolerance was replaced by a manual value"
            if col == C_CALL:
                return "Type a callout (H7, g6, JS9, m, 2768-f, 2PL ...) to look up the standard tolerance"
            if col == C_PCT:
                return "Share of the RSS variance"
            if c.validate():
                return "; ".join(c.validate())
        if role == Qt.TextAlignmentRole and col in (C_NOM, C_UP, C_LO, C_COEF, C_PCT):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def flags(self, index: QModelIndex):
        col = index.column()
        base = Qt.ItemIsSelectable | Qt.ItemIsEnabled
        if col in READONLY:
            return base
        if col in CHECK_COLS:
            return base | Qt.ItemIsUserCheckable
        c = self.contributor(index.row())
        if col == C_UP and c.mode is ToleranceMode.UNILATERAL_LOWER:
            return base
        if col == C_LO and c.mode is ToleranceMode.UNILATERAL_UPPER:
            return base
        return base | Qt.ItemIsEditable

    # -- editing ---------------------------------------------------------------------------
    def setData(self, index: QModelIndex, value, role: int = Qt.EditRole) -> bool:
        if not index.isValid():
            return False
        c, col = self.contributor(index.row()), index.column()
        try:
            if role == Qt.CheckStateRole and col in CHECK_COLS:
                on = value in (Qt.Checked, 2, True) or getattr(value, "value", None) == 2
                self.state.update_contributor(c.id, **{{C_ON: "enabled", C_FLAG: "flagged", C_CARRY: "carries_nominal"}[col]: bool(on)})
                return True
            if role != Qt.EditRole:
                return False
            self._edit(c, col, str(value).strip())
            return True
        except (ValueError, ToleranceLookupError) as exc:
            self.errorRaised.emit(str(exc))
            return False

    def _num_mm(self, text: str) -> float:
        try:
            return to_mm(float(text.replace(",", ".")), self.state.unit)
        except ValueError as exc:
            raise ValueError(f"'{text}' is not a number") from exc

    def _edit(self, c: Contributor, col: int, text: str) -> None:
        st = self.state
        if col == C_ID:
            if not text:
                raise ValueError("ID must not be empty")
            st.update_contributor(c.id, id=text)
        elif col == C_LABEL:
            st.update_contributor(c.id, label=text)
        elif col == C_NOM:
            st.update_contributor(c.id, nominal_mm=self._num_mm(text))
            errors = self.ctl.refresh_standard_rows()
            if errors:
                raise ValueError("; ".join(errors))
        elif col == C_DIR:
            st.update_contributor(c.id, direction=Direction.MINUS if text in ("-", "\u2212") else Direction.PLUS)
        elif col == C_MODE:
            self._change_mode(c, MODE_BY_LABEL.get(text) or ToleranceMode(text))
        elif col == C_CALL:
            if text:
                self.ctl.apply_standard(c.id, text)
        elif col in (C_UP, C_LO):
            self._edit_tolerance(c, col, self._num_mm(text))
        elif col == C_DIST:
            st.update_contributor(c.id, distribution=Distribution(text))
        elif col == C_COEF:
            try:
                st.update_contributor(c.id, coefficient=float(text.replace(",", ".")))
            except ValueError as exc:
                raise ValueError(f"'{text}' is not a number") from exc

    def _change_mode(self, c: Contributor, mode: ToleranceMode) -> None:
        u, l = c.deviations()
        fields: dict = {"mode": mode}
        if mode is ToleranceMode.SYMMETRIC:
            fields["tol_mm"] = (u - l) / 2.0
        elif mode in (ToleranceMode.UNILATERAL_UPPER, ToleranceMode.UNILATERAL_LOWER):
            fields["tol_mm"] = max(abs(u), abs(l))
        else:
            fields.update(upper_mm=u, lower_mm=l)
        if mode is not ToleranceMode.STANDARD:
            fields.update(tol_source="manual", overridden=False)
        self.state.update_contributor(c.id, **fields)

    def _edit_tolerance(self, c: Contributor, col: int, v: float) -> None:
        m = c.mode
        if m is ToleranceMode.SYMMETRIC:
            self.state.update_contributor(c.id, tol_mm=abs(v))
        elif m in (ToleranceMode.UNILATERAL_UPPER, ToleranceMode.UNILATERAL_LOWER):
            self.state.update_contributor(c.id, tol_mm=abs(v))
        elif m is ToleranceMode.BILATERAL:
            self.state.update_contributor(c.id, **({"upper_mm": v} if col == C_UP else {"lower_mm": v}))
        else:                                   # STANDARD -> manual override of the looked-up value
            up, lo = c.deviations()
            self.ctl.override(c.id, v if col == C_UP else up, v if col == C_LO else lo)
