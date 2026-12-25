"""Slice 4 - self-contained HTML report (charts embedded as base64 PNG)."""
from __future__ import annotations

import base64
from html import escape
from pathlib import Path

from .data import ReportData

CSS = """
body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222;font-size:13px}
h1{font-size:22px;margin:0 0 4px} h2{font-size:16px;border-bottom:2px solid #1f3864;padding-bottom:3px;margin-top:26px;color:#1f3864}
table{border-collapse:collapse;margin:6px 0;width:100%} th,td{border:1px solid #bbb;padding:3px 7px;text-align:right}
th{background:#1f3864;color:#fff} td.l,th.l{text-align:left} tr.off td{color:#999} tr.flag td{background:#fff6cc}
.PASS{color:#0b6623;font-weight:bold} .FAIL{color:#b00020;font-weight:bold} .na{color:#777}
.meta td{border:none;padding:1px 14px 1px 0;text-align:left} .small{font-size:11px;color:#555}
img{max-width:100%;border:1px solid #ddd;margin:6px 0} code{background:#f2f2f2;padding:1px 4px}
"""


def _status(text: str) -> str:
    cls = {"PASS": "PASS", "FAIL": "FAIL"}.get(text, "na")
    return f'<span class="{cls}">{escape(text)}</span>'


def render_html(d: ReportData, hist_png: bytes | None, pareto_png: bytes | None) -> str:
    u = d.unit.label
    meta = [("Project", d.project_name), ("Author", d.author or "-"), ("Generated", d.generated_at), ("Application", f"TolStack {d.app_version}"),
            ("STEP file", d.step_name), ("STEP SHA-256", d.step_sha256), ("Display unit", u),
            ("Spec limits", f"LSL {d.f(d.spec['lsl']) or 'none'} / USL {d.f(d.spec['usl']) or 'none'} {u}")]
    out = [f"<!doctype html><html><head><meta charset='utf-8'><title>{escape(d.title)}</title><style>{CSS}</style></head><body>",
           f"<h1>{escape(d.title)}</h1>", f"<p class='small'>{escape(d.description)}</p>" if d.description else "",
           "<table class='meta'>" + "".join(f"<tr><td><b>{escape(k)}</b></td><td>{escape(v)}</td></tr>" for k, v in meta) + "</table>",
           f"<p><b>Axis / sign convention:</b> {escape(d.sign_convention)}</p>"]
    if d.warnings:
        out.append("<p class='FAIL'>Warnings: " + escape("; ".join(d.warnings)) + "</p>")

    out.append(f"<h2>1. Summary of results (closing dimension: {escape(d.closing_label)}, {u})</h2>")
    out.append("<table><tr><th class='l'>Method</th><th>Mean</th><th>Min</th><th>Max</th><th class='l'>Notes</th><th>Result</th></tr>")
    for m in d.methods:
        out.append(f"<tr><td class='l'>{escape(m['method'])}</td><td>{d.f(m['mean'])}</td><td>{d.f(m['min'])}</td><td>{d.f(m['max'])}</td>"
                   f"<td class='l'>{escape(m['note'])}</td><td>{_status(m['status'])}</td></tr>")
    out.append("</table>")
    out.append("<table><tr><th class='l' colspan='2'>Capability (RSS model)</th>" + ("<th class='l' colspan='2'>Monte Carlo statistics</th>" if d.mc_stats else "") + "</tr>")
    for i in range(max(len(d.capability), len(d.mc_stats))):
        a = d.capability[i] if i < len(d.capability) else ("", "")
        b = d.mc_stats[i] if i < len(d.mc_stats) else None
        cell = lambda k, v: f"<td class='l'>{escape(k)}</td><td>{_status(v) if v in ('PASS', 'FAIL') else escape(v)}</td>"     # noqa: E731
        out.append("<tr>" + cell(*a) + (cell(*b) if b else ("<td></td><td></td>" if d.mc_stats else "")) + "</tr>")
    out.append("</table>")

    out.append("<h2>2. Dimensions in the stack-up</h2>")
    out.append(f"<table><tr><th class='l'>ID</th><th class='l'>Dimension</th><th>Dir</th><th>Nominal ({u})</th><th class='l'>Tol. mode</th>"
               f"<th class='l'>Callout</th><th>Upper</th><th>Lower</th><th>Max limit</th><th>Min limit</th><th class='l'>Dist.</th><th>Coef</th>"
               "<th class='l'>Tolerance source</th><th>% var (RSS)</th><th>% WC</th><th>% MC</th></tr>")
    pc = lambda v: "" if v is None else f"{v:.1f}"                                                                    # noqa: E731
    for r in d.dimensions:
        cls = " ".join(x for x, on in (("off", not r.included), ("flag", r.flagged)) if on)
        flag = " &#9873;" if r.flagged else ""
        off = "" if r.included else " (excluded)"
        out.append(f"<tr class='{cls}'><td class='l'>{escape(r.id)}{flag}</td><td class='l'>{escape(r.label)}{off}</td><td>{r.direction}</td>"
                   f"<td>{d.f(r.nominal)}</td><td class='l'>{r.mode}</td><td class='l'>{escape(r.callout)}</td><td>{d.f(r.upper, True)}</td>"
                   f"<td>{d.f(r.lower, True)}</td><td>{d.f(r.max_limit)}</td><td>{d.f(r.min_limit)}</td><td class='l'>{r.distribution}</td>"
                   f"<td>{r.coefficient:g}</td><td class='l'>{escape(r.tol_source)}</td><td>{pc(r.var_pct)}</td><td>{pc(r.wc_pct)}</td><td>{pc(r.mc_pct)}</td></tr>")
    out.append("</table><p class='small'>&#9873; = flagged / highlighted dimension. Greyed rows are excluded from the calculation.</p>")

    out.append("<h2>3. Charts</h2>")
    for png, alt in ((hist_png, "Monte Carlo histogram"), (pareto_png, "Contributor Pareto")):
        if png:
            out.append(f"<img alt='{alt}' src='data:image/png;base64,{base64.b64encode(png).decode()}'>")
    if not hist_png:
        out.append("<p class='small'>No Monte Carlo data - run the simulation before exporting to include the histogram.</p>")

    out.append("<h2>4. Settings and assumptions</h2><table class='meta'>" +
               "".join(f"<tr><td><b>{escape(k)}</b></td><td>{escape(v)}</td></tr>" for k, v in d.settings_text) + "</table><ul>" +
               "".join(f"<li>{escape(a)}</li>" for a in d.assumptions) + "</ul></body></html>")
    return "\n".join(out)


def write_html(path: str | Path, d: ReportData, hist_png: bytes | None, pareto_png: bytes | None) -> Path:
    p = Path(path)
    p.write_text(render_html(d, hist_png, pareto_png), encoding="utf-8")
    return p
