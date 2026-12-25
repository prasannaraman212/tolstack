from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # run Qt without a display (CI / tests)
os.environ.setdefault("MPLBACKEND", "Agg")

import pytest  # noqa: E402

from tolstack.tolerances import RemoteConfig, TableCache, ToleranceService  # noqa: E402


@pytest.fixture()
def cache(tmp_path):
    c = TableCache(tmp_path / "cache.sqlite")
    yield c
    c.close()


@pytest.fixture()
def service(cache):
    """Offline-capable service: no remote URLs configured."""
    return ToleranceService(cache=cache, remote=RemoteConfig())
