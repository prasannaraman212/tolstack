"""Slice 3 - data model of the stack-up engine (pure Python, no Qt, no OCP).

All lengths are millimetres.  A *contributor* is one dimension in the loop:

* ``direction``   +1 if a larger dimension makes the closing gap larger, -1 if it makes it smaller
* ``coefficient`` sensitivity multiplier (1.0 normally, 0.5 for half-width / centre-line effects)
* ``carries_nominal`` False for deviation-only rows (hole float, position errors): the row adds
  variation but its nominal value does not enter the closing dimension
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum, IntEnum
from typing import Any


class Direction(IntEnum):
    PLUS = 1
    MINUS = -1

    @property
    def symbol(self) -> str:
        return "+" if self is Direction.PLUS else "-"


class ToleranceMode(str, Enum):
    STANDARD = "standard"                    # resolved from ISO 286 / 2768 / drawing block
    SYMMETRIC = "symmetric"                  # +/- tol
    UNILATERAL_UPPER = "unilateral_upper"    # 0 / +tol
    UNILATERAL_LOWER = "unilateral_lower"    # -tol / 0
    BILATERAL = "bilateral"                  # +upper / -lower (asymmetric)


class Distribution(str, Enum):
    NORMAL = "normal"
    UNIFORM = "uniform"
    TRIANGULAR = "triangular"


@dataclass
class Contributor:
    id: str
    label: str = ""
    nominal_mm: float = 0.0
    direction: Direction = Direction.PLUS
    mode: ToleranceMode = ToleranceMode.SYMMETRIC
    tol_mm: float = 0.0                  # +/- value (symmetric) or magnitude (unilateral)
    upper_mm: float = 0.0                # used by BILATERAL and STANDARD
    lower_mm: float = 0.0
    callout: str = ""                    # e.g. "H7" when mode == STANDARD
    distribution: Distribution = Distribution.NORMAL
    enabled: bool = True
    flagged: bool = False
    coefficient: float = 1.0
    carries_nominal: bool = True
    tol_source: str = "manual"           # text for the report
    overridden: bool = False             # True if a standard value was replaced by hand
    step_refs: list[str] = field(default_factory=list)   # geometry ids the nominal was measured from
    notes: str = ""

    # -- derived values ------------------------------------------------------
    def deviations(self) -> tuple[float, float]:
        """(upper, lower) deviation of the dimension itself, in mm."""
        if self.mode is ToleranceMode.SYMMETRIC:
            return (abs(self.tol_mm), -abs(self.tol_mm))
        if self.mode is ToleranceMode.UNILATERAL_UPPER:
            return (abs(self.tol_mm), 0.0)
        if self.mode is ToleranceMode.UNILATERAL_LOWER:
            return (0.0, -abs(self.tol_mm))
        return (self.upper_mm, self.lower_mm)

    @property
    def half_range_mm(self) -> float:
        u, l = self.deviations()
        return (u - l) / 2.0

    @property
    def zone_mid_mm(self) -> float:
        u, l = self.deviations()
        return (u + l) / 2.0

    @property
    def nominal_effect_mm(self) -> float:
        """Signed contribution of the nominal value to the closing dimension."""
        return int(self.direction) * self.coefficient * self.nominal_mm if self.carries_nominal else 0.0

    def validate(self) -> list[str]:
        problems = []
        u, l = self.deviations()
        if l > u:
            problems.append(f"{self.id}: lower deviation exceeds upper deviation")
        if self.coefficient == 0:
            problems.append(f"{self.id}: coefficient is zero")
        if self.mode is ToleranceMode.STANDARD and not self.callout:
            problems.append(f"{self.id}: standard mode without a callout")
        return problems

    # -- (de)serialisation -----------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["direction"] = int(self.direction)
        d["mode"], d["distribution"] = self.mode.value, self.distribution.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Contributor":
        d = dict(d)
        d["direction"] = Direction(int(d.get("direction", 1)))
        d["mode"] = ToleranceMode(d.get("mode", "symmetric"))
        d["distribution"] = Distribution(d.get("distribution", "normal"))
        d["step_refs"] = list(d.get("step_refs", []))
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class StackupSettings:
    axis_label: str = "X"                # stack-up axis (documentation / report)
    closing_label: str = "Gap"
    sigma_level: float = 3.0             # a normal contributor's tolerance is +/- sigma_level * sigma
    rss_k: float = 3.0                   # RSS limits = mean +/- rss_k * sigma_total
    lsl_mm: float | None = 0.0           # lower spec limit of the closing dimension (None = no limit)
    usl_mm: float | None = None
    target_cpk: float = 1.33
    mc_samples: int = 50_000
    mc_seed: int | None = 12345
    truncate_normal: bool = False        # clip normal samples to the tolerance zone
    mc_pass_yield: float = 0.9973        # Monte Carlo passes when the in-spec fraction reaches this

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "StackupSettings":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


# ---------------------------------------------------------------------------- results
@dataclass
class ContributionRow:
    id: str
    label: str
    nominal_effect_mm: float
    half_range_mm: float
    sigma_mm: float
    variance_pct: float                  # share of the RSS variance
    wc_pct: float                        # share of the worst-case range
    mc_pct: float | None = None          # share of the Monte Carlo variance (covariance method)
    sensitivity: float = 1.0             # |direction * coefficient|


@dataclass
class WorstCaseResult:
    nominal_mm: float
    mean_mm: float
    half_range_mm: float
    min_mm: float
    max_mm: float
    passed: bool | None = None


@dataclass
class RSSResult:
    mean_mm: float
    sigma_mm: float
    k: float
    classic_tol_mm: float                # sqrt(sum(half_range_i^2))
    min_mm: float
    max_mm: float
    passed: bool | None = None


@dataclass
class CapabilityResult:
    z_lsl: float | None
    z_usl: float | None
    z_min: float | None
    cp: float | None
    cpk: float | None
    dpmo: float | None
    passed: bool | None = None


@dataclass
class MonteCarloResult:
    samples: int
    seed: int | None
    mean_mm: float
    std_mm: float
    min_mm: float
    max_mm: float
    percentiles: dict[str, float]
    yield_fraction: float | None
    dpmo: float | None
    cpk: float | None
    hist_counts: list[int]
    hist_edges: list[float]
    passed: bool | None = None


@dataclass
class StackupResult:
    n_enabled: int
    worst_case: WorstCaseResult
    rss: RSSResult
    capability: CapabilityResult
    contributions: list[ContributionRow]
    monte_carlo: MonteCarloResult | None = None
    recommended_shift_mm: float | None = None   # nominal gap increase needed to reach the target Cpk
    warnings: list[str] = field(default_factory=list)
