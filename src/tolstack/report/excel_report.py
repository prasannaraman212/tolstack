"""Slice 4 - Excel workbook report (Summary, Dimensions, Monte Carlo, Pareto, Settings)."""
from __future__ import annotations

import io
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..engine import StackupResult
from ..units import from_mm
from .data import ReportData

F = lambda **k: Font(name="Arial", size=k.pop("size", 10), **k)                          # noqa: E731
HDR = PatternFill("solid", fgColor="1F3864")
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
GREEN, RED, YELLOW, GREY = (PatternFill("solid", fgColor=c) for c in ("C6EFCE", "FFC7CE", "FFF2CC", "EDEDED"))


def _hdr(ws, row: int, labels: list[str], col: int = 1) -> None:
    for i, t in enumerate(labels):
        c = ws.cell(row=row, column=col + i, value=t)
        c.font, c.fill, c.alignment, c.border = F(bold=True, color="FFFFFF"), HDR, Alignment(horizontal="center", vertical="center", wrap_text=True), BOX


def _verdict_style(c) -> None:
    if c.value == "PASS":
        c.fill, c.font = GREEN, F(bold=True, color="006100")
    elif c.value == "FAIL":
        c.fill, c.font = RED, F(bold=True, color="9C0006")


def write_excel(path: str | Path, d: ReportData, result: StackupResult, hist_png: bytes | None, pareto_png: bytes | None) -> Path:
    wb = Workbook()
    u = d.unit.label
    nf = "0." + "0" * d.unit.decimals

    # ------------------------------------------------------------------ Summary
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = d.title
    ws["A1"].font = F(bold=True, size=14)
    meta = [("Project", d.project_name), ("Author", d.author or "-"), ("Generated", d.generated_at), ("Application", f"TolStack {d.app_version}"),
            ("STEP file", d.step_name), ("STEP SHA-256", d.step_sha256), ("Display unit", u),
            ("Stack-up axis / sign", d.sign_convention), ("LSL", d.spec["lsl"]), ("USL", d.spec["usl"])]
    for i, (k, v) in enumerate(meta, 3):
        ws.cell(row=i, column=1, value=k).font = F(bold=True)
        c = ws.cell(row=i, column=2, value=v)
        c.font = F()
        if k in ("LSL", "USL") and v is not None:
            c.number_format = nf
    r = 3 + len(meta) + 1
    ws.cell(row=r, column=1, value=f"Results ({d.closing_label}, {u})").font = F(bold=True, size=12)
    _hdr(ws, r + 1, ["Method", "Mean", "Min", "Max", "Notes", "Result"])
    for i, m in enumerate(d.methods, r + 2):
        for j, v in enumerate([m["method"], m["mean"], m["min"], m["max"], m["note"], m["status"]], 1):
            c = ws.cell(row=i, column=j, value=v)
            c.font, c.border = F(), BOX
            if j in (2, 3, 4):
                c.number_format = nf
        _verdict_style(ws.cell(row=i, column=6))
    r = r + 2 + len(d.methods) + 1
    _hdr(ws, r, ["Capability (RSS model)", "Value", "", "Monte Carlo", "Value"])
    for i in range(max(len(d.capability), len(d.mc_stats))):
        for off, rows in ((0, d.capability), (3, d.mc_stats)):
            if i < len(rows):
                ws.cell(row=r + 1 + i, column=1 + off, value=rows[i][0]).font = F()
                c = ws.cell(row=r + 1 + i, column=2 + off, value=rows[i][1])
                c.font = F()
                _verdict_style(c)
    r = r + 2 + max(len(d.capability), len(d.mc_stats))
    for img, anchor_col in ((hist_png, "A"), (pareto_png, "H")):
        if img:
            xi = XLImage(io.BytesIO(img))
            xi.width, xi.height = 560, 295
            ws.add_image(xi, f"{anchor_col}{r}")
    for col, w in zip("ABCDEF", (34, 40, 12, 28, 46, 10)):
        ws.column_dimensions[col].width = w

    # ---------------------------------------------------------------- Dimensions
    wd = wb.create_sheet("Dimensions")
    cols = ["ID", "Dimension", "Dir", f"Nominal ({u})", "Tol. mode", "Callout", f"Upper dev ({u})", f"Lower dev ({u})", f"Max limit ({u})",
            f"Min limit ({u})", "Distribution", "Coef", "Tolerance source", "Included", "Flagged", "% variance (RSS)", "% worst case", "% Monte Carlo", "Notes"]
    _hdr(wd, 1, cols)
    wd.row_dimensions[1].height = 34
    for i, x in enumerate(d.dimensions, 2):
        vals = [x.id, x.label, x.direction, x.nominal, x.mode, x.callout, x.upper, x.lower, f"=D{i}+G{i}", f"=D{i}+H{i}", x.distribution,
                x.coefficient, x.tol_source, "yes" if x.included else "no", "yes" if x.flagged else "", x.var_pct, x.wc_pct, x.mc_pct, x.notes]
        for j, v in enumerate(vals, 1):
            c = wd.cell(row=i, column=j, value=v)
            c.font, c.border = F(), BOX
            if j in (4, 7, 8, 9, 10):
                c.number_format = nf
            if j in (16, 17, 18):
                c.number_format = "0.0"
            c.fill = GREY if not x.included else (YELLOW if x.flagged else PatternFill())
    for j, w in enumerate((7, 38, 5, 13, 16, 9, 13, 13, 13, 13, 12, 7, 38, 9, 8, 14, 12, 12, 30), 1):
        wd.column_dimensions[get_column_letter(j)].width = w
    wd.freeze_panes = "C2"

    # --------------------------------------------------------------- Monte Carlo
    mc = result.monte_carlo
    wm = wb.create_sheet("MonteCarlo")
    if mc:
        _hdr(wm, 1, [f"Bin centre ({u})", "Count", "Probability"])
        for i, n in enumerate(mc.hist_counts, 2):
            centre = from_mm((mc.hist_edges[i - 2] + mc.hist_edges[i - 1]) / 2, d.unit)
            for j, v in enumerate((centre, n, f"=B{i}/SUM($B$2:$B${len(mc.hist_counts) + 1})"), 1):
                c = wm.cell(row=i, column=j, value=v)
                c.font = F()
                c.number_format = nf if j == 1 else ("0.0000" if j == 3 else "0")
        ch = BarChart()
        ch.title, ch.y_axis.title, ch.x_axis.title = "Monte Carlo histogram", "count", f"closing dimension ({u})"
        ch.add_data(Reference(wm, min_col=2, min_row=1, max_row=len(mc.hist_counts) + 1), titles_from_data=True)
        ch.set_categories(Reference(wm, min_col=1, min_row=2, max_row=len(mc.hist_counts) + 1))
        ch.height, ch.width, ch.legend = 9, 20, None
        wm.add_chart(ch, "E2")
        for i, (k, v) in enumerate(d.mc_stats, 22):
            wm.cell(row=i, column=5, value=k).font = F(bold=True)
            wm.cell(row=i, column=6, value=v).font = F()
        wm.column_dimensions["A"].width, wm.column_dimensions["E"].width = 18, 30
    else:
        wm["A1"] = "No Monte Carlo data - run the simulation before exporting."

    # -------------------------------------------------------------------- Pareto
    wp = wb.create_sheet("Pareto")
    _hdr(wp, 1, ["Rank", "ID", "Dimension", "% variance (RSS)", "% worst case", "% Monte Carlo", "Sigma (" + u + ")"])
    for i, row in enumerate(result.contributions, 2):
        vals = [i - 1, row.id, row.label, row.variance_pct, row.wc_pct, row.mc_pct, from_mm(row.sigma_mm, d.unit)]
        for j, v in enumerate(vals, 1):
            c = wp.cell(row=i, column=j, value=v)
            c.font = F()
            c.number_format = "0.0" if j in (4, 5, 6) else (("0." + "0" * (d.unit.decimals + 1)) if j == 7 else "General")
    if result.contributions:
        pc = BarChart()
        pc.title, pc.y_axis.title = "Contributors to variation", "% of variance"
        pc.add_data(Reference(wp, min_col=4, min_row=1, max_row=len(result.contributions) + 1), titles_from_data=True)
        pc.set_categories(Reference(wp, min_col=2, min_row=2, max_row=len(result.contributions) + 1))
        pc.height, pc.width, pc.legend = 9, 20, None
        wp.add_chart(pc, "I2")
    for col, w in zip("ABCDEFG", (6, 8, 38, 16, 13, 14, 12)):
        wp.column_dimensions[col].width = w

    # ------------------------------------------------------------------ Settings
    wsx = wb.create_sheet("Settings")
    wsx.column_dimensions["A"].width, wsx.column_dimensions["B"].width = 46, 40
    for i, (k, v) in enumerate(d.settings_text, 1):
        wsx.cell(row=i, column=1, value=k).font = F(bold=True)
        wsx.cell(row=i, column=2, value=v).font = F()
    for i, a in enumerate(d.assumptions, len(d.settings_text) + 2):
        wsx.cell(row=i, column=1, value=a).font = F(italic=True)
    p = Path(path)
    wb.save(p)
    return p
