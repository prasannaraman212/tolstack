"""Slice 4 - PDF report (reportlab, landscape A4)."""
from __future__ import annotations

import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .data import ReportData

NAVY = colors.HexColor("#1F3864")


def _tbl(rows, widths=None, header=True, font=8, align_right_from=1):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("FONTSIZE", (0, 0), (-1, -1), font), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BBBBBB")),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (align_right_from, 1), (-1, -1), "RIGHT")]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("ALIGN", (0, 0), (-1, 0), "CENTER")]
    t.setStyle(TableStyle(style))
    return t


def _color_status(table: Table, rows, col: int) -> None:
    for i, r in enumerate(rows):
        if i == 0:
            continue
        if r[col] == "PASS":
            table.setStyle(TableStyle([("TEXTCOLOR", (col, i), (col, i), colors.HexColor("#0B6623")), ("FONTNAME", (col, i), (col, i), "Helvetica-Bold")]))
        elif r[col] == "FAIL":
            table.setStyle(TableStyle([("TEXTCOLOR", (col, i), (col, i), colors.HexColor("#B00020")), ("FONTNAME", (col, i), (col, i), "Helvetica-Bold")]))


def write_pdf(path: str | Path, d: ReportData, hist_png: bytes | None, pareto_png: bytes | None) -> Path:
    ss = getSampleStyleSheet()
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY, spaceBefore=10, spaceAfter=4, fontSize=12)
    small = ParagraphStyle("small", parent=ss["BodyText"], fontSize=7.5, leading=9)
    cell = ParagraphStyle("cell", parent=ss["BodyText"], fontSize=6.5, leading=7.5)
    p = Path(path)
    doc = SimpleDocTemplate(str(p), pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=d.title, author=d.author or "TolStack")
    u = d.unit.label
    S: list = [Paragraph(d.title, ss["Title"])]
    if d.description:
        S.append(Paragraph(d.description, small))
    meta = [["Project", d.project_name, "Generated", d.generated_at], ["STEP file", d.step_name, "Application", f"TolStack {d.app_version}"],
            ["STEP SHA-256", Paragraph(d.step_sha256, small), "Display unit", u],
            ["LSL", d.f(d.spec["lsl"]) or "none", "USL", d.f(d.spec["usl"]) or "none"]]
    S += [_tbl(meta, [32 * mm, 105 * mm, 30 * mm, 70 * mm], header=False, font=8, align_right_from=9), Spacer(1, 4),
          Paragraph("<b>Axis / sign convention:</b> " + d.sign_convention, small)]
    if d.warnings:
        S.append(Paragraph("<font color='#B00020'><b>Warnings:</b> " + "; ".join(d.warnings) + "</font>", small))

    S.append(Paragraph(f"1. Summary ({d.closing_label}, {u})", h2))
    rows = [["Method", "Mean", "Min", "Max", "Notes", "Result"]] + [
        [m["method"], d.f(m["mean"]), d.f(m["min"]), d.f(m["max"]), Paragraph(m["note"], cell), m["status"]] for m in d.methods]
    t = _tbl(rows, [48 * mm, 24 * mm, 24 * mm, 24 * mm, 100 * mm, 20 * mm])
    _color_status(t, rows, 5)
    S.append(t)
    cap = [["Capability (RSS model)", "Value", "Monte Carlo", "Value"]]
    for i in range(max(len(d.capability), len(d.mc_stats))):
        a = d.capability[i] if i < len(d.capability) else ("", "")
        b = d.mc_stats[i] if i < len(d.mc_stats) else ("", "")
        cap.append([a[0], a[1], b[0], b[1]])
    S += [Spacer(1, 4), _tbl(cap, [60 * mm, 40 * mm, 60 * mm, 40 * mm])]

    S.append(Paragraph("2. Dimensions in the stack-up (yellow = flagged, grey = excluded)", h2))
    head = ["ID", "Dimension", "Dir", f"Nominal ({u})", "Mode / callout", "Upper", "Lower", "Max", "Min", "Dist.", "Tolerance source", "% var", "% WC", "% MC"]
    body = [head]
    for r in d.dimensions:
        pc = lambda v: "" if v is None else f"{v:.1f}"                                                  # noqa: E731
        body.append([r.id, Paragraph(r.label, cell), r.direction, d.f(r.nominal), Paragraph(f"{r.mode} {r.callout}".strip(), cell),
                     d.f(r.upper, True), d.f(r.lower, True), d.f(r.max_limit), d.f(r.min_limit), r.distribution[:4],
                     Paragraph(r.tol_source, cell), pc(r.var_pct), pc(r.wc_pct), pc(r.mc_pct)])
    t = _tbl(body, [12 * mm, 46 * mm, 8 * mm, 20 * mm, 28 * mm, 17 * mm, 17 * mm, 20 * mm, 20 * mm, 10 * mm, 42 * mm, 11 * mm, 11 * mm, 11 * mm], font=7, align_right_from=2)
    for i, r in enumerate(d.dimensions, 1):
        if r.flagged:
            t.setStyle(TableStyle([("BACKGROUND", (0, i), (-1, i), colors.HexColor("#FFF6CC"))]))
        if not r.included:
            t.setStyle(TableStyle([("BACKGROUND", (0, i), (-1, i), colors.HexColor("#EDEDED")), ("TEXTCOLOR", (0, i), (-1, i), colors.grey)]))
    S.append(t)

    S.append(PageBreak())
    S.append(Paragraph("3. Charts", h2))
    for png in (hist_png, pareto_png):
        if png:
            S.append(Image(io.BytesIO(png), width=160 * mm, height=84 * mm))
    if not hist_png:
        S.append(Paragraph("No Monte Carlo data - run the simulation before exporting to include the histogram.", small))
    S.append(Paragraph("4. Settings and assumptions", h2))
    S.append(_tbl([[k, v] for k, v in d.settings_text], [80 * mm, 60 * mm], header=False, font=8, align_right_from=9))
    for a in d.assumptions:
        S.append(Paragraph("&bull; " + a, small))
    doc.build(S)
    return p
