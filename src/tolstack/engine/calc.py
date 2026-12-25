"""Slice 3 - stack-up calculations: worst case, RSS, Cp/Cpk, Monte Carlo, variance contribution.

Conventions
-----------
* A contributor's dimension varies inside ``[lower, upper]`` around its nominal.
* The closing dimension is ``sum(direction * coefficient * dimension)``.
* ``sigma_level`` k: a *normal* contributor's tolerance half-range equals k sigma
  (k = 3 is the classic RSS assumption, k = 4 / 6 model more capable processes).
  Uniform:  sigma = half / sqrt(3).   Triangular: sigma = half / sqrt(6).
* Normal and triangular distributions are centred on the middle of the tolerance zone,
  so an asymmetric tolerance (+0.2 / -0.0) shifts the mean by +0.1 before RSS.
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np
from scipy.stats import norm

from .models import (CapabilityResult, ContributionRow, Contributor, Distribution, MonteCarloResult, RSSResult,
                     StackupResult, StackupSettings, WorstCaseResult)


def sigma_of(c: Contributor, settings: StackupSettings) -> float:
    """Standard deviation of one contributor's dimension (mm)."""
    half = c.half_range_mm
    if half <= 0:
        return 0.0
    if c.distribution is Distribution.UNIFORM:
        return half / math.sqrt(3.0)
    if c.distribution is Distribution.TRIANGULAR:
        return half / math.sqrt(6.0)
    return half / settings.sigma_level


def _active(contributors: Sequence[Contributor]) -> list[Contributor]:
    return [c for c in contributors if c.enabled]


def worst_case(active: Sequence[Contributor], settings: StackupSettings) -> WorstCaseResult:
    nominal = sum(c.nominal_effect_mm for c in active)
    shift = sum(int(c.direction) * c.coefficient * c.zone_mid_mm for c in active)
    half = sum(abs(c.coefficient) * c.half_range_mm for c in active)
    mean = nominal + shift
    res = WorstCaseResult(nominal, mean, half, mean - half, mean + half)
    res.passed = _within(res.min_mm, res.max_mm, settings)
    return res


def rss(active: Sequence[Contributor], settings: StackupSettings, mean_mm: float) -> RSSResult:
    sigma = math.sqrt(sum((c.coefficient * sigma_of(c, settings)) ** 2 for c in active))
    classic = math.sqrt(sum((abs(c.coefficient) * c.half_range_mm) ** 2 for c in active))
    res = RSSResult(mean_mm, sigma, settings.rss_k, classic, mean_mm - settings.rss_k * sigma, mean_mm + settings.rss_k * sigma)
    res.passed = _within(res.min_mm, res.max_mm, settings)
    return res


def _within(lo: float, hi: float, s: StackupSettings) -> bool | None:
    if s.lsl_mm is None and s.usl_mm is None:
        return None
    return (s.lsl_mm is None or lo >= s.lsl_mm) and (s.usl_mm is None or hi <= s.usl_mm)


def capability(mean: float, sigma: float, s: StackupSettings) -> CapabilityResult:
    if s.lsl_mm is None and s.usl_mm is None:
        return CapabilityResult(None, None, None, None, None, None, None)
    if sigma <= 0:
        inside = _within(mean, mean, s)
        big = float("inf") if inside else float("-inf")
        return CapabilityResult(big, big, big, None, big, 0.0 if inside else 1e6, inside)
    z_l = (mean - s.lsl_mm) / sigma if s.lsl_mm is not None else None
    z_u = (s.usl_mm - mean) / sigma if s.usl_mm is not None else None
    zs = [z for z in (z_l, z_u) if z is not None]
    z_min = min(zs)
    cp = (s.usl_mm - s.lsl_mm) / (6 * sigma) if s.lsl_mm is not None and s.usl_mm is not None else None
    dpmo = sum(norm.sf(z) for z in zs) * 1e6
    cpk = z_min / 3.0
    return CapabilityResult(z_l, z_u, z_min, cp, cpk, dpmo, cpk >= s.target_cpk)


def sample_contributor(c: Contributor, settings: StackupSettings, n: int, rng: np.random.Generator) -> np.ndarray:
    """Draw *n* samples of the dimension's deviation from nominal (mm)."""
    u, l = c.deviations()
    if u - l <= 0:
        return np.full(n, u)
    mid, sigma = (u + l) / 2.0, sigma_of(c, settings)
    if c.distribution is Distribution.UNIFORM:
        return rng.uniform(l, u, n)
    if c.distribution is Distribution.TRIANGULAR:
        return rng.triangular(l, mid, u, n)
    x = rng.normal(mid, sigma, n)
    return np.clip(x, l, u) if settings.truncate_normal else x


def monte_carlo(active: Sequence[Contributor], settings: StackupSettings, nominal_mm: float,
                bins: int = 60) -> tuple[MonteCarloResult, dict[str, float]]:
    """Run the simulation; returns the result plus per-contributor variance shares (covariance method)."""
    n = max(int(settings.mc_samples), 1000)
    rng = np.random.default_rng(settings.mc_seed)
    total = np.full(n, nominal_mm)
    parts: dict[str, np.ndarray] = {}
    for c in active:
        term = int(c.direction) * c.coefficient * sample_contributor(c, settings, n, rng)
        parts[c.id] = term
        total += term
    mean, std = float(total.mean()), float(total.std(ddof=1))
    pct = {f"p{p:g}": float(np.percentile(total, p)) for p in (0.135, 1, 5, 50, 95, 99, 99.865)}
    counts, edges = np.histogram(total, bins=bins)

    yield_f = dpmo = cpk = passed = None
    if settings.lsl_mm is not None or settings.usl_mm is not None:
        ok = np.ones(n, dtype=bool)
        if settings.lsl_mm is not None:
            ok &= total >= settings.lsl_mm
        if settings.usl_mm is not None:
            ok &= total <= settings.usl_mm
        yield_f = float(ok.mean())
        dpmo = (1.0 - yield_f) * 1e6
        zs = []
        if settings.lsl_mm is not None:
            zs.append((mean - settings.lsl_mm) / std if std > 0 else float("inf"))
        if settings.usl_mm is not None:
            zs.append((settings.usl_mm - mean) / std if std > 0 else float("inf"))
        cpk = min(zs) / 3.0
        passed = yield_f >= settings.mc_pass_yield

    var_total = float(total.var(ddof=1)) or 1.0
    shares = {cid: float(np.cov(term, total, ddof=1)[0, 1] / var_total) for cid, term in parts.items()}
    res = MonteCarloResult(n, settings.mc_seed, mean, std, float(total.min()), float(total.max()), pct, yield_f, dpmo,
                           cpk, counts.tolist(), edges.tolist(), passed)
    return res, shares


def contributions(active: Sequence[Contributor], settings: StackupSettings,
                  mc_shares: dict[str, float] | None = None) -> list[ContributionRow]:
    var = [(c, (c.coefficient * sigma_of(c, settings)) ** 2) for c in active]
    var_sum = sum(v for _, v in var) or 1.0
    wc_sum = sum(abs(c.coefficient) * c.half_range_mm for c in active) or 1.0
    rows = [ContributionRow(c.id, c.label, c.nominal_effect_mm, c.half_range_mm, sigma_of(c, settings),
                            100.0 * v / var_sum, 100.0 * abs(c.coefficient) * c.half_range_mm / wc_sum,
                            None if mc_shares is None else 100.0 * mc_shares.get(c.id, 0.0), abs(c.coefficient))
            for c, v in var]
    return sorted(rows, key=lambda r: r.variance_pct, reverse=True)


def compute_stackup(contributors: Sequence[Contributor], settings: StackupSettings, run_mc: bool = True) -> StackupResult:
    """Full stack-up: worst case, RSS, capability, contributions and (optionally) Monte Carlo."""
    active = _active(contributors)
    warnings = [p for c in active for p in c.validate()]
    ids = [c.id for c in contributors]
    if len(ids) != len(set(ids)):
        warnings.append("duplicate contributor ids")
    if not active:
        warnings.append("no enabled contributors")

    wc = worst_case(active, settings)
    rs = rss(active, settings, wc.mean_mm)
    cap = capability(wc.mean_mm, rs.sigma_mm, settings)
    mc = shares = None
    if run_mc and active:
        mc, shares = monte_carlo(active, settings, wc.nominal_mm)
    result = StackupResult(len(active), wc, rs, cap, contributions(active, settings, shares), mc, warnings=warnings)
    if settings.lsl_mm is not None and rs.sigma_mm > 0:
        needed = settings.lsl_mm + 3.0 * settings.target_cpk * rs.sigma_mm - wc.mean_mm
        result.recommended_shift_mm = max(0.0, needed)
    return result
