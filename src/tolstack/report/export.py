"""Slice 4 - one entry point for all report formats."""
from __future__ import annotations

from pathlib import Path

from ..engine import StackupResult, compute_stackup
from ..geometry.step_loader import StepModel
from ..state.project import ProjectState
from .charts import histogram_png, pareto_png
from .data import build_report_data
from .excel_report import write_excel
from .html_report import write_html
from .pdf_report import write_pdf

FORMATS = {".html": "html", ".htm": "html", ".xlsx": "excel", ".pdf": "pdf"}


def export_report(path: str | Path, state: ProjectState, result: StackupResult | None = None,
                  step_model: StepModel | None = None) -> Path:
    """Write an HTML (.html), Excel (.xlsx) or PDF (.pdf) report chosen by the file extension.

    A Monte Carlo run is made automatically when *result* has none, so the histogram is always included.
    """
    p = Path(path)
    fmt = FORMATS.get(p.suffix.lower())
    if fmt is None:
        raise ValueError(f"unsupported report type {p.suffix!r}; use .html, .xlsx or .pdf")
    if result is None or result.monte_carlo is None:
        result = compute_stackup(state.contributors, state.settings, run_mc=True)
    data = build_report_data(state, result, step_model)
    hist = histogram_png(result, state.settings, state.unit)
    pareto = pareto_png(result)
    p.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "html":
        return write_html(p, data, hist, pareto)
    if fmt == "excel":
        return write_excel(p, data, result, hist, pareto)
    return write_pdf(p, data, hist, pareto)
