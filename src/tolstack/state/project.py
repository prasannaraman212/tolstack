"""Slice 3/4 - project state and session files (no Qt in here).

``ProjectState`` is the single source of truth for a stack-up: contributors,
settings, display unit and the STEP file reference.  The UI observes it through
``subscribe`` and never keeps its own copy of the data.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..engine.models import Contributor, Direction, StackupSettings
from ..units import Unit

SESSION_FORMAT = "tolstack.session"
SESSION_VERSION = 1


@dataclass
class ProjectMeta:
    name: str = "Untitled stack-up"
    author: str = ""
    description: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


Listener = Callable[[str], None]


class ProjectState:
    def __init__(self) -> None:
        self.meta = ProjectMeta()
        self.unit: Unit = Unit.MM
        self.settings = StackupSettings()
        self.contributors: list[Contributor] = []
        self.step_path: str | None = None
        self.step_sha256: str | None = None
        self.session_path: Path | None = None
        self._listeners: list[Listener] = []

    # -- observer pattern -----------------------------------------------------
    def subscribe(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def unsubscribe(self, fn: Listener) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def emit(self, event: str) -> None:
        """Events: 'contributors', 'settings', 'unit', 'step', 'meta', 'loaded'."""
        for fn in list(self._listeners):
            fn(event)

    # -- contributors ---------------------------------------------------------
    def next_id(self, prefix: str = "C") -> str:
        used = {c.id for c in self.contributors}
        n = len(self.contributors) + 1
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"

    def add_contributor(self, c: Contributor | None = None, index: int | None = None) -> Contributor:
        c = c or Contributor(self.next_id())
        if not c.id:
            c.id = self.next_id()
        if any(x.id == c.id for x in self.contributors):
            raise ValueError(f"contributor id {c.id!r} already exists")
        self.contributors.insert(len(self.contributors) if index is None else index, c)
        self.emit("contributors")
        return c

    def get(self, cid: str) -> Contributor:
        for c in self.contributors:
            if c.id == cid:
                return c
        raise KeyError(cid)

    def index_of(self, cid: str) -> int:
        return self.contributors.index(self.get(cid))

    def remove_contributor(self, cid: str) -> None:
        self.contributors.remove(self.get(cid))
        self.emit("contributors")

    def move_contributor(self, cid: str, delta: int) -> int:
        """Move a row up (-1) or down (+1); returns the new index."""
        i = self.index_of(cid)
        j = max(0, min(len(self.contributors) - 1, i + delta))
        if j != i:
            self.contributors.insert(j, self.contributors.pop(i))
            self.emit("contributors")
        return j

    def update_contributor(self, cid: str, **fields: Any) -> Contributor:
        c = self.get(cid)
        new_id = fields.get("id")
        if new_id and new_id != cid and any(x.id == new_id for x in self.contributors):
            raise ValueError(f"contributor id {new_id!r} already exists")
        for k, v in fields.items():
            if not hasattr(c, k):
                raise AttributeError(k)
            setattr(c, k, v)
        self.emit("contributors")
        return c

    def duplicate_contributor(self, cid: str) -> Contributor:
        src = self.get(cid)
        dup = Contributor.from_dict(src.to_dict())
        dup.id = self.next_id(src.id.rstrip("0123456789") or "C")
        dup.label = f"{src.label} (copy)"
        return self.add_contributor(dup, self.index_of(cid) + 1)

    def set_unit(self, unit: Unit | str) -> None:
        self.unit = Unit.parse(unit)
        self.emit("unit")

    def set_settings(self, **fields: Any) -> None:
        for k, v in fields.items():
            if not hasattr(self.settings, k):
                raise AttributeError(k)
            setattr(self.settings, k, v)
        self.emit("settings")

    def set_step(self, path: str | None, sha256: str | None) -> None:
        self.step_path, self.step_sha256 = path, sha256
        self.emit("step")

    # -- session files ----------------------------------------------------------
    def to_dict(self, session_dir: Path | None = None) -> dict[str, Any]:
        step: dict[str, Any] = {"path": self.step_path, "sha256": self.step_sha256,
                                "name": Path(self.step_path).name if self.step_path else None}
        if self.step_path and session_dir:
            try:
                step["relative_path"] = str(Path(self.step_path).resolve().relative_to(session_dir.resolve()))
            except ValueError:
                step["relative_path"] = None
        return {"format": SESSION_FORMAT, "version": SESSION_VERSION, "saved_at": datetime.now().isoformat(timespec="seconds"),
                "meta": asdict(self.meta), "unit": self.unit.value, "step": step, "settings": self.settings.to_dict(),
                "contributors": [c.to_dict() for c in self.contributors]}

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(p.parent), indent=2), encoding="utf-8")
        self.session_path = p
        return p

    @classmethod
    def load(cls, path: str | Path) -> tuple["ProjectState", list[str]]:
        """Load a session file. Returns ``(state, warnings)``; the STEP file is *not* opened here."""
        p = Path(path)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read session file {p.name}: {exc}") from exc
        if d.get("format") != SESSION_FORMAT:
            raise ValueError(f"{p.name} is not a TolStack session file")
        if int(d.get("version", 0)) > SESSION_VERSION:
            raise ValueError(f"{p.name} was written by a newer version of the app")
        warnings: list[str] = []
        st = cls()
        meta = d.get("meta", {})
        st.meta = ProjectMeta(**{k: v for k, v in meta.items() if k in ProjectMeta.__dataclass_fields__})
        st.unit = Unit.parse(d.get("unit", "mm"))
        st.settings = StackupSettings.from_dict(d.get("settings", {}))
        st.contributors = [Contributor.from_dict(x) for x in d.get("contributors", [])]
        step = d.get("step") or {}
        st.step_sha256 = step.get("sha256")
        st.step_path = _resolve_step(p.parent, step, warnings)
        if step.get("path") and st.step_path is None:
            st.step_path = step.get("path")      # keep the reference so the user can relocate it
        st.session_path = p
        return st, warnings


def _resolve_step(session_dir: Path, step: dict[str, Any], warnings: list[str]) -> str | None:
    candidates = []
    if step.get("relative_path"):
        candidates.append(session_dir / step["relative_path"])
    if step.get("path"):
        candidates.append(Path(step["path"]))
    if step.get("name"):
        candidates.append(session_dir / step["name"])
    for c in candidates:
        if c.is_file():
            return str(c)
    if step.get("name"):
        warnings.append(f"STEP file {step['name']!r} was not found - use File > Open STEP to relink it")
    return None


def direction_symbol(d: Direction | int) -> str:
    return "+" if int(d) > 0 else "-"
