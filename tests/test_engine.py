"""Slice 3 tests: stack-up engine."""
from __future__ import annotations

import math

import pytest

from tolstack.engine import (Contributor, Direction, Distribution, StackupSettings, ToleranceMode, compute_stackup, sigma_of)


def sym(i, nominal, tol, direction=Direction.PLUS, **kw):
    return Contributor(i, i, nominal, direction, ToleranceMode.SYMMETRIC, tol_mm=tol, **kw)


@pytest.fixture()
def settings():
    return StackupSettings(lsl_mm=0.0, usl_mm=None, mc_samples=50_000, mc_seed=1)


def test_worst_case_and_rss_known_values(settings):
    cs = [sym("A", 10, 0.1), sym("B", 20, 0.2, Direction.MINUS), sym("C", 5, 0.3)]
    r = compute_stackup(cs, settings, run_mc=False)
    assert r.worst_case.nominal_mm == pytest.approx(10 - 20 + 5)
    assert r.worst_case.half_range_mm == pytest.approx(0.6)
    assert (r.worst_case.min_mm, r.worst_case.max_mm) == pytest.approx((-5.6, -4.4))
    assert r.rss.classic_tol_mm == pytest.approx(math.sqrt(0.01 + 0.04 + 0.09))
    # normal, sigma_level 3, rss_k 3  ->  RSS limits equal the classic RSS tolerance
    assert r.rss.k * r.rss.sigma_mm == pytest.approx(r.rss.classic_tol_mm)


def test_asymmetric_tolerance_shifts_the_mean(settings):
    c = Contributor("X", "x", 10.0, Direction.PLUS, ToleranceMode.BILATERAL, upper_mm=0.2, lower_mm=0.0)
    r = compute_stackup([c], settings, run_mc=False)
    assert r.worst_case.mean_mm == pytest.approx(10.1) and r.worst_case.half_range_mm == pytest.approx(0.1)
    assert r.rss.mean_mm == pytest.approx(10.1)           # shift applied *before* RSS
    m = Contributor("Y", "y", 10.0, Direction.MINUS, ToleranceMode.BILATERAL, upper_mm=0.2, lower_mm=0.0)
    assert compute_stackup([m], settings, run_mc=False).worst_case.mean_mm == pytest.approx(-10.1)


def test_unilateral_modes():
    up = Contributor("U", "u", 5, mode=ToleranceMode.UNILATERAL_UPPER, tol_mm=0.4)
    lo = Contributor("L", "l", 5, mode=ToleranceMode.UNILATERAL_LOWER, tol_mm=0.4)
    assert up.deviations() == (0.4, 0.0) and lo.deviations() == (0.0, -0.4)
    assert up.zone_mid_mm == pytest.approx(0.2) and lo.zone_mid_mm == pytest.approx(-0.2)


def test_distribution_sigmas(settings):
    n = sym("n", 1, 0.3)
    u = sym("u", 1, 0.3, distribution=Distribution.UNIFORM)
    t = sym("t", 1, 0.3, distribution=Distribution.TRIANGULAR)
    assert sigma_of(n, settings) == pytest.approx(0.1)
    assert sigma_of(u, settings) == pytest.approx(0.3 / math.sqrt(3))
    assert sigma_of(t, settings) == pytest.approx(0.3 / math.sqrt(6))
    assert sigma_of(n, StackupSettings(sigma_level=6)) == pytest.approx(0.05)


def test_coefficient_carries_nominal_and_enabled(settings):
    half = sym("H", 10, 0.2, coefficient=0.5)
    dev = sym("D", 99, 0.1, carries_nominal=False)
    off = sym("O", 50, 5.0, enabled=False)
    r = compute_stackup([half, dev, off], settings, run_mc=False)
    assert r.n_enabled == 2
    assert r.worst_case.nominal_mm == pytest.approx(5.0)               # 0.5*10 ; D carries no nominal
    assert r.worst_case.half_range_mm == pytest.approx(0.5 * 0.2 + 0.1)


def test_capability_and_pass_fail():
    s = StackupSettings(lsl_mm=0.0, usl_mm=2.0, target_cpk=1.33)
    r = compute_stackup([sym("A", 1.0, 0.03)], s, run_mc=False)           # sigma 0.01, mean 1.0
    assert r.capability.cpk == pytest.approx(1.0 / (3 * 0.01))
    assert r.capability.cp == pytest.approx(2.0 / (6 * 0.01))
    assert r.capability.passed and r.worst_case.passed and r.rss.passed
    bad = compute_stackup([sym("A", 0.02, 0.03)], StackupSettings(lsl_mm=0.0), run_mc=False)   # WC min = -0.01
    assert bad.worst_case.passed is False and bad.capability.passed is False


def test_no_spec_limits_gives_no_verdict():
    r = compute_stackup([sym("A", 1, 0.1)], StackupSettings(lsl_mm=None, usl_mm=None), run_mc=True)
    assert r.worst_case.passed is None and r.capability.cpk is None and r.monte_carlo.yield_fraction is None


def test_contribution_percentages(settings):
    r = compute_stackup([sym("big", 10, 0.3), sym("small", 5, 0.1)], settings, run_mc=True)
    assert sum(c.variance_pct for c in r.contributions) == pytest.approx(100.0)
    assert sum(c.wc_pct for c in r.contributions) == pytest.approx(100.0)
    assert r.contributions[0].id == "big" and r.contributions[0].variance_pct == pytest.approx(90.0)
    assert sum(c.mc_pct for c in r.contributions) == pytest.approx(100.0, abs=0.5)
    assert r.contributions[0].mc_pct == pytest.approx(90.0, abs=2.0)


def test_monte_carlo_matches_rss_for_normals(settings):
    cs = [sym("A", 10, 0.3), sym("B", 8, 0.2, Direction.MINUS), sym("C", 1, 0.1)]
    r = compute_stackup(cs, settings)
    assert r.monte_carlo.samples == 50_000
    assert r.monte_carlo.mean_mm == pytest.approx(r.worst_case.mean_mm, abs=0.005)
    assert r.monte_carlo.std_mm == pytest.approx(r.rss.sigma_mm, rel=0.02)
    assert sum(r.monte_carlo.hist_counts) == 50_000


def test_monte_carlo_uniform_and_triangular_match_analytic_sigma():
    s = StackupSettings(lsl_mm=None, mc_samples=100_000, mc_seed=7)
    cs = [sym("U", 5, 0.4, distribution=Distribution.UNIFORM), sym("T", 5, 0.4, distribution=Distribution.TRIANGULAR)]
    r = compute_stackup(cs, s)
    assert r.monte_carlo.std_mm == pytest.approx(r.rss.sigma_mm, rel=0.02)
    assert r.monte_carlo.min_mm >= 10 - 0.8 and r.monte_carlo.max_mm <= 10 + 0.8     # bounded distributions


def test_monte_carlo_is_reproducible_with_a_seed(settings):
    cs = [sym("A", 10, 0.3), sym("B", 8, 0.2, Direction.MINUS)]
    a, b = compute_stackup(cs, settings), compute_stackup(cs, settings)
    assert a.monte_carlo.mean_mm == b.monte_carlo.mean_mm and a.monte_carlo.hist_counts == b.monte_carlo.hist_counts


def test_monte_carlo_yield_and_truncation():
    s = StackupSettings(lsl_mm=-0.1, usl_mm=0.1, mc_samples=50_000, mc_seed=3, truncate_normal=True)
    r = compute_stackup([sym("A", 0.0, 0.3)], s)                         # sigma 0.1 -> ~68% inside +/-0.1
    assert r.monte_carlo.yield_fraction == pytest.approx(0.6827, abs=0.02)
    assert r.monte_carlo.min_mm >= -0.3 - 1e-9 and r.monte_carlo.max_mm <= 0.3 + 1e-9
    assert r.monte_carlo.passed is False


def test_recommended_shift_reaches_target_cpk():
    s = StackupSettings(lsl_mm=0.0, target_cpk=1.33)
    r = compute_stackup([sym("A", 0.05, 0.3)], s, run_mc=False)
    shifted = compute_stackup([sym("A", 0.05 + r.recommended_shift_mm, 0.3)], s, run_mc=False)
    assert shifted.capability.cpk == pytest.approx(1.33)


def test_warnings_and_empty_stack():
    r = compute_stackup([], StackupSettings(), run_mc=True)
    assert "no enabled contributors" in r.warnings and r.monte_carlo is None
    dup = compute_stackup([sym("A", 1, 0.1), sym("A", 2, 0.1)], StackupSettings(), run_mc=False)
    assert "duplicate contributor ids" in dup.warnings
    bad = Contributor("B", "b", 1, mode=ToleranceMode.BILATERAL, upper_mm=-0.1, lower_mm=0.1)
    assert any("lower deviation exceeds" in w for w in compute_stackup([bad], StackupSettings(), run_mc=False).warnings)


def test_contributor_json_roundtrip():
    c = Contributor("Z", "z", 3.2, Direction.MINUS, ToleranceMode.STANDARD, callout="H7", upper_mm=0.02, lower_mm=0,
                    distribution=Distribution.UNIFORM, step_refs=["S1-F2", "S1-F3"], overridden=True)
    assert Contributor.from_dict(c.to_dict()) == c
