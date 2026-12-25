"""Settings, live results and charts (right dock)."""
from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..engine import StackupResult
from ..report.charts import draw_histogram, draw_pareto
from ..state import StackupController
from ..units import Unit, from_mm, fmt, to_mm

GOOD, BAD, NEUTRAL = "#0b6623", "#b00020", "#777777"


def badge(label: QLabel, flag: bool | None) -> None:
    text, color = {True: ("PASS", GOOD), False: ("FAIL", BAD), None: ("n/a", NEUTRAL)}[flag]
    label.setText(text)
    label.setStyleSheet(f"font-weight:bold; color:{color};")


class ResultsPanel(QWidget):
    runMcRequested = Signal()

    def __init__(self, controller: StackupController) -> None:
        super().__init__()
        self.ctl = controller
        self._loading = False

        # ---- settings widgets
        self.axis = QLineEdit()
        self.closing = QLineEdit()
        self.lsl_on, self.usl_on = QCheckBox("LSL"), QCheckBox("USL")
        self.lsl, self.usl = self._dspin(-1e6, 1e6, 0.01, 4), self._dspin(-1e6, 1e6, 0.01, 4)
        self.cpk = self._dspin(0.1, 10, 0.01, 2)
        self.sigma = self._dspin(1, 12, 0.5, 1)
        self.rss_k = self._dspin(1, 12, 0.5, 1)
        self.mc_n = QSpinBox()
        self.mc_n.setRange(1000, 5_000_000)
        self.mc_n.setSingleStep(5000)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2_147_483_647)
        self.rand_seed = QCheckBox("random")
        self.auto_mc = QCheckBox("auto-run Monte Carlo")
        self.auto_mc.setChecked(True)
        self.trunc = QCheckBox("truncate normals at tolerance")
        self.run_btn = QPushButton("Run Monte Carlo now")

        form = QFormLayout()
        form.addRow("Stack-up axis", self.axis)
        form.addRow("Closing dimension", self.closing)
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        r1.addWidget(self.lsl_on)
        r1.addWidget(self.lsl)
        r2.addWidget(self.usl_on)
        r2.addWidget(self.usl)
        self.unit_label = QLabel("mm")
        r1.addWidget(self.unit_label)
        form.addRow(r1)
        form.addRow(r2)
        form.addRow("Target Cpk", self.cpk)
        form.addRow("Normal: tol = +/- k sigma, k", self.sigma)
        form.addRow("RSS limits k", self.rss_k)
        form.addRow("Monte Carlo runs", self.mc_n)
        rs = QHBoxLayout()
        rs.addWidget(self.seed)
        rs.addWidget(self.rand_seed)
        form.addRow("Seed", rs)
        form.addRow(self.auto_mc)
        form.addRow(self.trunc)
        form.addRow(self.run_btn)
        settings_box = QGroupBox("Spec limits & settings")
        settings_box.setLayout(form)

        # ---- results labels
        self.l_nominal, self.l_wc, self.l_wc_b = QLabel("-"), QLabel("-"), QLabel()
        self.l_rss, self.l_rss_b = QLabel("-"), QLabel()
        self.l_cap, self.l_cap_b = QLabel("-"), QLabel()
        self.l_mc, self.l_mc_b = QLabel("-"), QLabel()
        self.l_shift, self.l_warn = QLabel("-"), QLabel("")
        self.l_warn.setStyleSheet(f"color:{BAD};")
        self.l_warn.setWordWrap(True)
        for lab in (self.l_wc, self.l_rss, self.l_cap, self.l_mc, self.l_shift):
            lab.setWordWrap(True)
        res = QFormLayout()
        res.addRow("Nominal gap", self.l_nominal)
        for name, a, b in (("Worst case", self.l_wc, self.l_wc_b), ("RSS", self.l_rss, self.l_rss_b),
                           ("Cp / Cpk", self.l_cap, self.l_cap_b), ("Monte Carlo", self.l_mc, self.l_mc_b)):
            row = QHBoxLayout()
            row.addWidget(a, 1)
            row.addWidget(b)
            res.addRow(name, row)
        res.addRow("Gap increase for target Cpk", self.l_shift)
        res.addRow(self.l_warn)
        result_box = QGroupBox("Live results")
        result_box.setLayout(res)

        # ---- charts
        self.hist_fig, self.par_fig = Figure(figsize=(4.6, 3.0)), Figure(figsize=(4.6, 3.0))
        self.hist_canvas, self.par_canvas = FigureCanvasQTAgg(self.hist_fig), FigureCanvasQTAgg(self.par_fig)
        tabs = QTabWidget()
        tabs.addTab(self.hist_canvas, "Distribution")
        tabs.addTab(self.par_canvas, "Contributors")

        lay = QVBoxLayout(self)
        lay.addWidget(result_box)
        lay.addWidget(tabs, 1)
        lay.addWidget(settings_box)

        for w in (self.lsl, self.usl, self.cpk, self.sigma, self.rss_k, self.mc_n, self.seed):
            w.valueChanged.connect(self._commit)
        for w in (self.lsl_on, self.usl_on, self.rand_seed, self.trunc):
            w.toggled.connect(self._commit)
        self.axis.editingFinished.connect(self._commit)
        self.closing.editingFinished.connect(self._commit)
        self.run_btn.clicked.connect(self.runMcRequested)
        self.refresh_settings()

    @staticmethod
    def _dspin(lo: float, hi: float, step: float, decimals: int) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setDecimals(decimals)
        return s

    # -- settings <-> state --------------------------------------------------------
    def refresh_settings(self) -> None:
        """Copy state -> widgets (spec limits are converted to the display unit)."""
        st, unit = self.ctl.state.settings, self.ctl.state.unit
        self._loading = True
        try:
            self.unit_label.setText(unit.value)
            for w in (self.lsl, self.usl):
                w.setDecimals(4 if unit is Unit.INCH else 3)
            self.axis.setText(st.axis_label)
            self.closing.setText(st.closing_label)
            self.lsl_on.setChecked(st.lsl_mm is not None)
            self.usl_on.setChecked(st.usl_mm is not None)
            self.lsl.setValue(from_mm(st.lsl_mm or 0.0, unit))
            self.usl.setValue(from_mm(st.usl_mm or 0.0, unit))
            self.lsl.setEnabled(st.lsl_mm is not None)
            self.usl.setEnabled(st.usl_mm is not None)
            self.cpk.setValue(st.target_cpk)
            self.sigma.setValue(st.sigma_level)
            self.rss_k.setValue(st.rss_k)
            self.mc_n.setValue(st.mc_samples)
            self.rand_seed.setChecked(st.mc_seed is None)
            self.seed.setValue(st.mc_seed or 0)
            self.seed.setEnabled(st.mc_seed is not None)
            self.trunc.setChecked(st.truncate_normal)
        finally:
            self._loading = False

    def _commit(self, *_) -> None:
        if self._loading:
            return
        unit = self.ctl.state.unit
        self.ctl.state.set_settings(
            axis_label=self.axis.text().strip() or "X", closing_label=self.closing.text().strip() or "Gap",
            lsl_mm=to_mm(self.lsl.value(), unit) if self.lsl_on.isChecked() else None,
            usl_mm=to_mm(self.usl.value(), unit) if self.usl_on.isChecked() else None,
            target_cpk=self.cpk.value(), sigma_level=self.sigma.value(), rss_k=self.rss_k.value(), mc_samples=self.mc_n.value(),
            mc_seed=None if self.rand_seed.isChecked() else self.seed.value(), truncate_normal=self.trunc.isChecked())
        self.lsl.setEnabled(self.lsl_on.isChecked())
        self.usl.setEnabled(self.usl_on.isChecked())
        self.seed.setEnabled(not self.rand_seed.isChecked())

    # -- results -----------------------------------------------------------------------
    def show_result(self, r: StackupResult) -> None:
        unit, st = self.ctl.state.unit, self.ctl.state.settings
        u = unit.value
        f = lambda v, s=False: fmt(v, unit, signed=s)                                           # noqa: E731
        wc, rs, cap, mc = r.worst_case, r.rss, r.capability, r.monte_carlo
        self.l_nominal.setText(f"{f(wc.nominal_mm)} {u}   (mean {f(wc.mean_mm)} {u})")
        self.l_wc.setText(f"{f(wc.min_mm)} ... {f(wc.max_mm)} {u}   (+/- {f(wc.half_range_mm)})")
        badge(self.l_wc_b, wc.passed)
        self.l_rss.setText(f"{f(rs.min_mm)} ... {f(rs.max_mm)} {u}   (sigma {fmt(rs.sigma_mm, unit, decimals=unit.decimals + 1)}, k={rs.k:g})")
        badge(self.l_rss_b, rs.passed)
        g = lambda v: "-" if v is None else ("inf" if v in (float("inf"), float("-inf")) else f"{v:.2f}")  # noqa: E731
        self.l_cap.setText(f"Cp {g(cap.cp)}   Cpk {g(cap.cpk)}   Z {g(cap.z_min)}   DPMO {'-' if cap.dpmo is None else f'{cap.dpmo:,.1f}'}")
        badge(self.l_cap_b, cap.passed)
        if mc:
            y = "-" if mc.yield_fraction is None else f"{100 * mc.yield_fraction:.3f}%"
            self.l_mc.setText(f"mean {f(mc.mean_mm)}  sd {fmt(mc.std_mm, unit, decimals=unit.decimals + 1)} {u}  yield {y}  DPMO "
                              f"{'-' if mc.dpmo is None else f'{mc.dpmo:,.0f}'}")
            badge(self.l_mc_b, mc.passed)
        else:
            self.l_mc.setText("not run")
            badge(self.l_mc_b, None)
        if r.recommended_shift_mm is None:
            self.l_shift.setText("-")
        elif r.recommended_shift_mm <= 0:
            self.l_shift.setText("none needed")
        else:
            self.l_shift.setText(f"{f(r.recommended_shift_mm)} {u}  (e.g. raise a coef-0.5 width by {f(r.recommended_shift_mm / 0.5)} {u})")
        self.l_warn.setText("; ".join(r.warnings))

        self.hist_fig.clear()
        if not draw_histogram(self.hist_fig, r, st, unit):
            self.hist_fig.text(0.3, 0.5, "run Monte Carlo to see the distribution")
        self.par_fig.clear()
        if not draw_pareto(self.par_fig, r):
            self.par_fig.text(0.3, 0.5, "no contributors")
        self.hist_canvas.draw_idle()
        self.par_canvas.draw_idle()
