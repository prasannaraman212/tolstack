"""Slice 4 - report charts (matplotlib, no pyplot so it never fights the Qt backend)."""
from __future__ import annotations

import io

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from scipy.stats import norm

from ..engine import StackupResult, StackupSettings
from ..units import Unit, from_mm


def draw_histogram(fig: Figure, result: StackupResult, settings: StackupSettings, unit: Unit) -> bool:
    """Monte Carlo histogram with spec limits, worst-case and RSS limits. Returns False if there is no MC data."""
    mc = result.monte_carlo
    if mc is None:
        return False
    ax = fig.add_subplot(111)
    edges = np.array([from_mm(e, unit) for e in mc.hist_edges])
    counts = np.array(mc.hist_counts, dtype=float)
    widths = np.diff(edges)
    ax.bar(edges[:-1], counts / counts.sum() / widths, width=widths, align="edge", color="#6fa8dc", edgecolor="white", label="Monte Carlo")
    sd = from_mm(mc.std_mm, unit)
    if sd > 0:
        xs = np.linspace(edges[0], edges[-1], 300)
        ax.plot(xs, norm.pdf(xs, from_mm(mc.mean_mm, unit), sd), color="#274e13", lw=1.2, label="normal fit")
    ax.axvline(from_mm(mc.mean_mm, unit), color="black", lw=1, ls="-", label="MC mean")
    if settings.lsl_mm is not None:
        ax.axvline(from_mm(settings.lsl_mm, unit), color="red", lw=2, label="LSL")
    if settings.usl_mm is not None:
        ax.axvline(from_mm(settings.usl_mm, unit), color="red", lw=2, ls="--", label="USL")
    ax.axvline(from_mm(result.worst_case.min_mm, unit), color="#e69138", lw=1.2, ls="--", label="worst-case min/max")
    ax.axvline(from_mm(result.worst_case.max_mm, unit), color="#e69138", lw=1.2, ls="--")
    ax.axvline(from_mm(result.rss.min_mm, unit), color="#38761d", lw=1.2, ls=":", label="RSS min/max")
    ax.axvline(from_mm(result.rss.max_mm, unit), color="#38761d", lw=1.2, ls=":")
    ax.set_xlabel(f"Closing dimension ({unit.label})")
    ax.set_ylabel("Probability density")
    ax.set_title("Monte Carlo distribution vs. spec limits")
    ax.legend(fontsize=7, loc="upper right")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    return True


def draw_pareto(fig: Figure, result: StackupResult, max_bars: int = 15) -> bool:
    """Contributor Pareto of the RSS variance share (with cumulative line)."""
    rows = result.contributions[:max_bars]
    if not rows:
        return False
    ax = fig.add_subplot(111)
    vals = [r.variance_pct for r in rows]
    ids = [r.id for r in rows]
    ax.bar(range(len(rows)), vals, color="#3d85c6")
    ax.set_xticks(range(len(rows)))
    ax.set_xticklabels(ids, rotation=60, ha="right", fontsize=8)
    ax.set_ylabel("% of variance")
    ax.set_title("Contributors to variation (RSS variance share)")
    cum = np.cumsum(vals)
    ax2 = ax.twinx()
    ax2.plot(range(len(rows)), cum, color="#cc0000", marker="o", ms=3)
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("cumulative %")
    for i, v in enumerate(vals):
        if v >= 3:
            ax.text(i, v, f"{v:.0f}", ha="center", va="bottom", fontsize=7)
    fig.tight_layout()
    return True


def _png(draw, *args, size=(7.2, 3.8)) -> bytes | None:
    fig = Figure(figsize=size, dpi=130)
    FigureCanvasAgg(fig)
    if not draw(fig, *args):
        return None
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    return buf.getvalue()


def histogram_png(result: StackupResult, settings: StackupSettings, unit: Unit) -> bytes | None:
    return _png(draw_histogram, result, settings, unit)


def pareto_png(result: StackupResult) -> bytes | None:
    return _png(draw_pareto, result)
