"""The built-in self-test must pass from source (the same code runs inside the frozen exe)."""
from __future__ import annotations

from tolstack.app import main
from tolstack.selftest import run


def test_selftest_passes_headless(tmp_path):
    assert run(tmp_path, with_gui=False) == 0
    log = (tmp_path / "selftest.log").read_text()
    assert "SELFTEST OK" in log and "[FAIL]" not in log
    assert {p.suffix for p in tmp_path.iterdir()} >= {".html", ".xlsx", ".pdf", ".step", ".log"}


def test_selftest_with_gui_and_cli_flags(tmp_path, capsys):
    assert main(["TolStack", "--selftest", "--offscreen", "--out", str(tmp_path)]) == 0
    assert "Qt main window" in (tmp_path / "selftest.log").read_text()
    assert main(["TolStack", "--version"]) == 0 and "TolStack" in capsys.readouterr().out
