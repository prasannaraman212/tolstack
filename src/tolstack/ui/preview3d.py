"""Light-weight 3-D wire-frame preview (matplotlib) with highlighting of the selected geometry."""
from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.art3d import Line3DCollection

from ..geometry.step_loader import StepModel, edge_polyline

MAX_EDGES = 4000


class GeometryPreview(FigureCanvasQTAgg):
    def __init__(self, parent=None) -> None:
        fig = Figure(figsize=(5, 4), dpi=100)
        super().__init__(fig)
        self.setParent(parent)
        self.ax = fig.add_subplot(111, projection="3d")
        self.model: StepModel | None = None
        self._lines: list[list[tuple]] = []
        self._selected: list[str] = []
        self._draw_empty()

    def _draw_empty(self) -> None:
        self.ax.clear()
        self.ax.text2D(0.3, 0.5, "Load a STEP file", transform=self.ax.transAxes)
        self.ax.set_axis_off()
        self.draw_idle()

    def set_model(self, model: StepModel | None) -> None:
        self.model, self._selected, self._lines = model, [], []
        if model is None:
            self._draw_empty()
            return
        for eid in list(model.edges)[:MAX_EDGES]:
            self._lines.append(edge_polyline(model, eid, 16))
        self.redraw()

    def highlight(self, ids: list[str]) -> None:
        self._selected = ids
        self.redraw()

    def redraw(self) -> None:
        ax = self.ax
        ax.clear()
        if not self._lines:
            return
        ax.add_collection3d(Line3DCollection(self._lines, colors="#5b6c7d", linewidths=0.6))
        xs = [p[0] for l in self._lines for p in l]
        ys = [p[1] for l in self._lines for p in l]
        zs = [p[2] for l in self._lines for p in l]
        m = self.model
        for rid in self._selected:
            if m and rid in m.edges:
                pts = edge_polyline(m, rid, 24)
                ax.plot([p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts], color="red", lw=2.5)
            elif m and rid in m.faces:
                b = m.faces[rid].bbox
                cx, cy, cz = m.faces[rid].center
                ax.scatter([cx], [cy], [cz], color="red", s=40)
                ax.plot([b.xmin, b.xmax], [b.ymin, b.ymax], [b.zmin, b.zmax], color="red", lw=1, ls=":")
            elif m and rid in m.solids:
                c = m.solids[rid].bbox.center
                ax.scatter([c[0]], [c[1]], [c[2]], color="orange", s=40)
        ax.set_xlim(min(xs), max(xs))
        ax.set_ylim(min(ys), max(ys))
        ax.set_zlim(min(zs), max(zs))
        try:
            ax.set_box_aspect((max(xs) - min(xs) or 1, max(ys) - min(ys) or 1, max(zs) - min(zs) or 1))
        except Exception:
            pass
        ax.set_xlabel("X")
        ax.set_ylabel("Y")
        ax.set_zlabel("Z")
        self.draw_idle()
