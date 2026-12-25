"""Slice 4 - report data: one neutral structure shared by the HTML / Excel / PDF writers.

All lengths are converted to the project's display unit (mm or inch) here, so the
writers only format text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .. import __version__
from ..engine import StackupResult
from ..geometry.step_loader import StepModel
from ..state.project import ProjectState
from ..units import Unit, from_mm


def verdict(flag: bool | None) -> str:
    return "n/a" if flag is None else ("PASS" if flag else "FAIL")


@dataclass
class DimensionRow:
    id: str
    label: str
    direction: str
    nominal: float
    mode: str
    callout: str
    upper: float
    lower: float
    max_limit: float
    min_limit: float
    distribution: str
    coefficient: float
    tol_source: str
    included: bool
    flagged: bool
    var_pct: float | None
    wc_pct: float | None
    mc_pct: float | None
    notes: str = ""


@dataclass
class ReportData:
    title: str
    generated_at: str
    app_version: str
    unit: Unit
    project_name: str
    author: str
    description: str
    step_name: str
    step_sha256: str
    axis: str
    closing_label: str
    sign_convention: str
    spec: dict[str, float | None]
    settings_text: list[tuple[str, str]]
    methods: list[dict]                       # Method | mean | min | max | note | status
    capability: list[tuple[str, str]]
    mc_stats: list[tuple[str, str]]
    dimensions: list[DimensionRow]
    warnings: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)

    def f(self, value: float | None, signed: bool = False) -> str:
        """Format a value already in the display unit."""
        if value is None:
            return ""
        d = self.unit.decimals
        return f"{value:+.{d}f}" if signed else f"{value:.{d}f}"


def build_report_data(state: ProjectState, result: StackupResult, step_model: StepModel | None = None) -> ReportData:
    u, s = state.unit, state.settings
    cv = lambda v: None if v is None else from_mm(v, u)                       # noqa: E731
    wc, rs, cap, mc = result.worst_case, result.rss, result.capability, result.monte_carlo
    unit = u.label

    shares = {c.id: c for c in result.contributions}
    rows = []
    for c in state.contributors:
        up, lo = c.deviations()
        r = shares.get(c.id) if c.enabled else None
        rows.append(DimensionRow(
            c.id, c.label, "+" if int(c.direction) > 0 else "-", cv(c.nominal_mm), c.mode.value, c.callout, cv(up), cv(lo),
            cv(c.nominal_mm + up), cv(c.nominal_mm + lo), c.distribution.value, c.coefficient,
            c.tol_source + (" (carries no nominal)" if not c.carries_nominal else ""), c.enabled, c.flagged,
            None if r is None else r.variance_pct, None if r is None else r.wc_pct,
            None if r is None or r.mc_pct is None else r.mc_pct, c.notes))

    spec = {"lsl": cv(s.lsl_mm), "usl": cv(s.usl_mm)}
    methods = [
        {"method": "Worst case (arithmetic)", "mean": cv(wc.mean_mm), "min": cv(wc.min_mm), "max": cv(wc.max_mm),
         "note": f"+/- {from_mm(wc.half_range_mm, u):.{u.decimals}f} {unit}", "status": verdict(wc.passed)},
        {"method": f"RSS (k = {s.rss_k:g})", "mean": cv(rs.mean_mm), "min": cv(rs.min_mm), "max": cv(rs.max_mm),
         "note": f"sigma {from_mm(rs.sigma_mm, u):.{u.decimals + 1}f} {unit}; classic RSS +/- {from_mm(rs.classic_tol_mm, u):.{u.decimals}f} {unit}",
         "status": verdict(rs.passed)},
    ]
    if mc:
        methods.append({"method": f"Monte Carlo ({mc.samples:,} runs)", "mean": cv(mc.mean_mm), "min": cv(mc.percentiles["p0.135"]),
                        "max": cv(mc.percentiles["p99.865"]), "note": "min / max = 0.135 % / 99.865 % percentiles",
                        "status": verdict(mc.passed)})
    capability = [("Z (lower spec)", _g(cap.z_lsl)), ("Z (upper spec)", _g(cap.z_usl)), ("Cp", _g(cap.cp)), ("Cpk", _g(cap.cpk)),
                  ("Target Cpk", f"{s.target_cpk:g}"), ("DPMO (normal model)", _g(cap.dpmo, 1)), ("Capability verdict", verdict(cap.passed))]
    mc_stats = []
    if mc:
        mc_stats = [("Samples", f"{mc.samples:,}"), ("Seed", str(mc.seed)), (f"Mean ({unit})", f"{from_mm(mc.mean_mm, u):.{u.decimals + 1}f}"),
                    (f"Std dev ({unit})", f"{from_mm(mc.std_mm, u):.{u.decimals + 1}f}"),
                    (f"Min / Max ({unit})", f"{from_mm(mc.min_mm, u):.{u.decimals}f} / {from_mm(mc.max_mm, u):.{u.decimals}f}"),
                    ("In-spec yield", "n/a" if mc.yield_fraction is None else f"{100 * mc.yield_fraction:.4f} %"),
                    ("DPMO (simulated)", _g(mc.dpmo, 1)), ("Cpk (simulated)", _g(mc.cpk)), ("Verdict", verdict(mc.passed))]
    settings_text = [("Display unit", unit), ("Stack-up axis", s.axis_label), ("Normal tolerance = +/- k sigma, k", f"{s.sigma_level:g}"),
                     ("RSS limits k", f"{s.rss_k:g}"), ("Monte Carlo samples", f"{s.mc_samples:,}"), ("Monte Carlo seed", str(s.mc_seed)),
                     ("Normal samples truncated to tolerance", "yes" if s.truncate_normal else "no")]
    sign = (f"Stack-up axis {s.axis_label}. The closing dimension ({s.closing_label}) = sum of  (sign x coefficient x dimension). "
            "'+' : a larger dimension makes the closing dimension larger; '-' : a larger dimension makes it smaller.")
    assumptions = ["All contributors are independent; distributions are centred on the middle of their tolerance zone.",
                   "Normal contributors: tolerance half-range = k sigma. Uniform: sigma = half/sqrt(3). Triangular: sigma = half/sqrt(6).",
                   "Rows marked 'carries no nominal' add variation only. Disabled rows are excluded from every calculation.",
                   "Standard tolerances come from the embedded ISO 286-1 / ISO 2768-1 tables (or a cached/remote copy) - verify "
                   "critical values against the standard."]
    step_name = step_model.path.name if step_model else (state.step_path.replace("\\", "/").split("/")[-1] if state.step_path else "")
    return ReportData(
        title=f"Tolerance stack-up report - {state.meta.name}", generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        app_version=__version__, unit=u, project_name=state.meta.name, author=state.meta.author, description=state.meta.description,
        step_name=step_name or "(none)", step_sha256=(step_model.sha256 if step_model else state.step_sha256) or "(none)",
        axis=s.axis_label, closing_label=s.closing_label, sign_convention=sign, spec=spec, settings_text=settings_text, methods=methods,
        capability=capability, mc_stats=mc_stats, dimensions=rows, warnings=list(result.warnings), assumptions=assumptions)


def _g(v: float | None, digits: int = 3) -> str:
    if v is None:
        return "n/a"
    if v in (float("inf"), float("-inf")):
        return "inf" if v > 0 else "-inf"
    return f"{v:.{digits}f}"
