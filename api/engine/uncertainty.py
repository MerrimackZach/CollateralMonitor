"""How far a simulated probability could be from the truth, from sampling alone.

A Monte Carlo probability is a count: "161 of 10,000 scenarios fell short"
gives 1.61%. A different seed would give a slightly different count, so the
figure carries sampling noise. These functions measure that noise.
"""
import math
from dataclasses import dataclass
from statistics import NormalDist

# 95% of a normal distribution lies within this many standard deviations of
# its center (about 1.96).
Z_95 = NormalDist().inv_cdf(0.975)


@dataclass(frozen=True)
class ProbabilityEstimate:
    estimate: float  # the simulated probability, such as 0.0161
    standard_error: float  # typical size of the sampling noise
    low: float  # 95% interval, lower end
    high: float  # 95% interval, upper end


def _check(probability: float, n_scenarios: int) -> None:
    if n_scenarios <= 0:
        raise ValueError(f"n_scenarios must be positive, got {n_scenarios}")
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"probability must be 0 to 1, got {probability}")


def standard_error(probability: float, n_scenarios: int) -> float:
    """sqrt(p x (1 - p) / n): the standard error of a simulated proportion."""
    _check(probability, n_scenarios)
    return math.sqrt(probability * (1.0 - probability) / n_scenarios)


def wilson_interval(
    probability: float, n_scenarios: int, z: float = Z_95
) -> tuple[float, float]:
    """The Wilson score interval: a 95% range that stays sensible near 0 and 1.

    The simpler "estimate plus or minus 1.96 standard errors" collapses to a
    single point when no scenario falls short (p = 0), as if the answer were
    certain. Wilson still gives a small upper bound in that case.
    """
    _check(probability, n_scenarios)
    z2 = z * z
    denominator = 1.0 + z2 / n_scenarios
    center = (probability + z2 / (2 * n_scenarios)) / denominator
    half_width = (z / denominator) * math.sqrt(
        probability * (1.0 - probability) / n_scenarios
        + z2 / (4 * n_scenarios * n_scenarios)
    )
    return max(0.0, center - half_width), min(1.0, center + half_width)


def estimate(probability: float, n_scenarios: int) -> ProbabilityEstimate:
    low, high = wilson_interval(probability, n_scenarios)
    return ProbabilityEstimate(
        estimate=probability,
        standard_error=standard_error(probability, n_scenarios),
        low=low,
        high=high,
    )
