"""Slice 2 tests: standard lookups, cache hit/miss, offline fallback, manual overrides."""
from __future__ import annotations

import copy

import pytest

from tolstack.tolerances import (RemoteConfig, TableCache, ToleranceLookupError, ToleranceService)
from tolstack.tolerances.builtin_data import builtin_tables
from tolstack.tolerances.sources import RemoteFetchError

UM = 1000.0


def um(result):
    return round(result.upper_mm * UM, 3), round(result.lower_mm * UM, 3)


# --------------------------------------------------------------- standard values
@pytest.mark.parametrize("nominal,callout,expected", [
    (25, "H7", (21, 0)), (25, "g6", (-7, -20)), (25, "h6", (0, -13)), (25, "f7", (-20, -41)),
    (25, "K7", (6, -15)), (25, "M7", (0, -21)), (25, "N7", (-7, -28)), (25, "P7", (-14, -35)),
    (25, "D10", (149, 65)), (25, "F8", (53, 20)), (25, "E9", (92, 40)),
    (25, "k6", (15, 2)), (25, "m6", (21, 8)), (25, "n6", (28, 15)), (25, "JS9", (26, -26)),
    (10, "H7", (15, 0)), (50, "h9", (0, -62)), (100, "H8", (54, 0)),
])
def test_iso286_values(service, nominal, callout, expected):
    assert um(service.resolve(nominal, callout)) == pytest.approx(expected)


def test_iso286_size_range_boundary(service):
    assert um(service.resolve(30, "H7")) == (21, 0)        # 30 mm is the top of 18..30
    assert um(service.resolve(30.01, "H7")) == (25, 0)     # just above falls into 30..50


def test_band_and_limits(service):
    r = service.resolve(25, "H7")
    assert r.band_mm == pytest.approx(0.021)
    assert r.max_limit_mm == pytest.approx(25.021) and r.min_limit_mm == pytest.approx(25.0)
    assert r.standard == "ISO 286-1" and r.callout == "H7"


@pytest.mark.parametrize("nominal,cls,expected_mm", [
    (50, "m", 0.3), (50, "f", 0.15), (50, "c", 0.8), (50, "v", 1.5), (10, "m", 0.2), (2, "f", 0.05), (500, "m", 0.8),
])
def test_iso2768_linear(service, nominal, cls, expected_mm):
    r = service.resolve(nominal, cls)
    assert r.upper_mm == pytest.approx(expected_mm) and r.lower_mm == pytest.approx(-expected_mm)
    assert r.standard == "ISO 2768-1"


def test_iso2768_radius_and_prefixed_forms(service):
    assert service.resolve(5, "2768-m-R").upper_mm == pytest.approx(0.5)
    assert service.resolve(2, "ISO 2768-c").upper_mm == pytest.approx(0.2)


def test_drawing_block_converts_inches_to_mm(service):
    r = service.resolve(40, "2PL")                           # +/-0.02 in
    assert r.upper_mm == pytest.approx(0.508) and r.standard == "DRAWING"


def test_user_table_overrides_builtin_drawing_block(service):
    table = builtin_tables()["drawing_general"]
    table["unit"], table["values"] = "mm", {"2PL": 0.05}
    service.set_user_table("drawing_general", table)
    r = service.resolve(40, "2PL")
    assert r.upper_mm == pytest.approx(0.05) and r.meta.stored_origin == "user"


# --------------------------------------------------------------- error handling
@pytest.mark.parametrize("nominal,callout", [
    (600, "H7"), (0, "H7"), (-5, "g6"), (25, "H20"), (25, "r6"), (25, "zz7"), (25, ""), (25, "banana"),
    (0.2, "m"), (5000, "m"), (2, "v"), (25, "5PL"),
])
def test_bad_lookups_raise(service, nominal, callout):
    with pytest.raises(ToleranceLookupError):
        service.resolve(nominal, callout)


# --------------------------------------------------------------- cache behaviour
def test_cache_miss_then_hit(service):
    first = service.resolve(25, "H7")
    assert first.meta.origin == "builtin" and first.meta.cache_hit is False
    assert (service.stats.misses, service.stats.hits) == (1, 0)
    second = service.resolve(25, "g6")
    assert second.meta.origin == "cache" and second.meta.cache_hit is True and second.meta.stored_origin == "builtin"
    assert (service.stats.misses, service.stats.hits) == (1, 1)


def test_cache_persists_between_service_instances(tmp_path):
    path = tmp_path / "c.sqlite"
    a = ToleranceService(cache=TableCache(path), remote=RemoteConfig())
    a.resolve(25, "H7")
    a.cache.close()
    b = ToleranceService(cache=TableCache(path), remote=RemoteConfig())
    r = b.resolve(25, "H7")
    assert r.meta.cache_hit and b.stats.misses == 0


def test_corrupt_cache_entry_is_rebuilt(cache, service):
    cache._db.execute("INSERT OR REPLACE INTO tables VALUES ('iso286','{not json','remote',NULL,0)")
    cache._db.commit()
    r = service.resolve(25, "H7")
    assert um(r) == (21, 0) and r.meta.origin == "builtin"


# --------------------------------------------------------------- remote fetch / offline
def _remote_table(shift_um: float = 0.0):
    t = copy.deepcopy(builtin_tables()["iso286"])
    t["IT"]["7"] = [v + shift_um for v in t["IT"]["7"]]       # a recognisably different H7
    return t


def test_remote_fetch_is_cached_and_reused(cache):
    calls = []

    def fetcher(url, timeout):
        calls.append(url)
        return _remote_table(shift_um=5)

    s = ToleranceService(cache=cache, remote=RemoteConfig({"iso286": "http://x/iso286.json"}), fetcher=fetcher)
    r1 = s.resolve(25, "H7")
    assert r1.meta.origin == "remote" and um(r1) == (26, 0)
    r2 = s.resolve(25, "H7")
    assert r2.meta.origin == "cache" and r2.meta.stored_origin == "remote"
    assert len(calls) == 1 and s.stats.remote_fetches == 1


def test_remote_failure_falls_back_to_builtin(cache):
    def fetcher(url, timeout):
        raise RemoteFetchError("no network")

    s = ToleranceService(cache=cache, remote=RemoteConfig({"iso286": "http://x"}), fetcher=fetcher)
    r = s.resolve(25, "H7")
    assert um(r) == (21, 0) and r.meta.origin == "builtin"
    assert s.stats.remote_failures == 1
    assert any("remote fetch failed" in n for n in r.meta.notes) and "fell back to built-in table" in r.meta.notes
    assert s.resolve(25, "g6").meta.cache_hit                      # builtin copy is now cached


def test_invalid_remote_table_is_rejected(cache):
    s = ToleranceService(cache=cache, remote=RemoteConfig({"iso286": "http://x"}),
                         fetcher=lambda u, t: {"schema": "wrong"})
    assert s.resolve(25, "H7").meta.origin == "builtin" and s.stats.remote_failures == 1


def test_offline_mode_never_calls_remote(cache):
    def boom(url, timeout):
        raise AssertionError("network must not be used")

    s = ToleranceService(cache=cache, remote=RemoteConfig({"iso286": "http://x"}), fetcher=boom, offline=True)
    r = s.resolve(25, "H7")
    assert um(r) == (21, 0) and any("offline mode" in n for n in r.meta.notes)


def test_stale_remote_cache_used_when_refresh_fails(cache):
    now = [1_000_000.0]
    s = ToleranceService(cache=cache, remote=RemoteConfig({"iso286": "http://x"}),
                         fetcher=lambda u, t: _remote_table(5), ttl_days=10, clock=lambda: now[0])
    assert um(s.resolve(25, "H7")) == (26, 0)
    now[0] += 11 * 86400                                           # cache entry is now stale
    s.fetcher = lambda u, t: (_ for _ in ()).throw(RemoteFetchError("offline"))
    r = s.resolve(25, "H7")
    assert um(r) == (26, 0) and r.meta.stale and any("stale" in n for n in r.meta.notes)


def test_stale_remote_cache_refreshes_when_online(cache):
    now = [1_000_000.0]
    tables = iter([_remote_table(5), _remote_table(9)])
    s = ToleranceService(cache=cache, remote=RemoteConfig({"iso286": "http://x"}),
                         fetcher=lambda u, t: next(tables), ttl_days=10, clock=lambda: now[0])
    assert um(s.resolve(25, "H7")) == (26, 0)
    now[0] += 11 * 86400
    assert um(s.resolve(25, "H7")) == (30, 0)


# --------------------------------------------------------------- manual override
def test_manual_override_replaces_values_and_keeps_provenance(service):
    base = service.resolve(25, "H7")
    r = base.override(0.015, -0.005, reason="custom drawing note")
    assert (r.upper_mm, r.lower_mm) == (0.015, -0.005) and r.band_mm == pytest.approx(0.02)
    assert r.overridden and r.meta.origin == "manual override"
    assert r.original["callout"] == "H7" and r.original["upper_mm"] == pytest.approx(0.021)
    assert "manual override of H7" in r.source_text and any("custom drawing note" in n for n in r.notes)
    assert not base.overridden                                     # original object untouched


def test_override_via_resolve_and_double_override_keeps_first_original(service):
    r = service.resolve(25, "g6", override=(-0.005, -0.02))
    assert r.overridden and (r.upper_mm, r.lower_mm) == (-0.005, -0.02)
    r2 = r.override(0.0, -0.01)
    assert r2.original["callout"] == "g6" and r2.original["upper_mm"] == pytest.approx(-0.007)


def test_override_rejects_inverted_limits(service):
    with pytest.raises(ToleranceLookupError):
        service.resolve(25, "H7").override(-0.01, 0.01)
