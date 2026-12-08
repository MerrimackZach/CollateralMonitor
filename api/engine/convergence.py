"""Convergence study: how much simulated results move between seeds as scenarios grow.

Running the same portfolio with several seeds at each size shows the sampling
noise directly: if the results barely change from seed to seed, the scenario
count is large enough for the decision at hand.
"""
import time
from dataclasses import dataclass
from statistics import mean

from engine.simulation import SimCase, simulate_portfolio
from engine.uncertainty import wilson_interval


@dataclass(frozen=True)
class ConvergenceRow:
    n_scenarios: int
    n_seeds: int
    p10_mean: float  # average P10 across seeds
    p10_low: float  # lowest P10 across seeds
    p10_high: float  # highest P10 across seeds
    breach_mean: float  # average covenant breach probability across seeds
    breach_low: float
    breach_high: float
    half_width: float  # average half-width of one run's 95% breach range
    seconds_per_run: float


def convergence_rows(
    cases: list[SimCase],
    *,
    sizes: tuple[int, ...],
    seeds: tuple[int, ...],
    annual_discount_rate: float,
    outstanding_balance: float,
    min_coverage_ratio: float,
    correlations: dict[str, float] | None = None,
) -> list[ConvergenceRow]:
    """One row per scenario count, each summarizing one run per seed."""
    if not sizes or not seeds:
        raise ValueError("sizes and seeds must each list at least one value")

    rows = []
    for n in sizes:
        p10s: list[float] = []
        breaches: list[float] = []
        half_widths: list[float] = []
        start = time.perf_counter()
        for seed in seeds:
            result = simulate_portfolio(
                cases,
                n,
                seed,
                annual_discount_rate,
                outstanding_balance,
                correlations=correlations,
                min_coverage_ratio=min_coverage_ratio,
            )
            p10s.append(result.p10)
            breaches.append(result.covenant_breach_probability)
            low, high = wilson_interval(result.covenant_breach_probability, n)
            half_widths.append((high - low) / 2)
        elapsed = time.perf_counter() - start

        rows.append(
            ConvergenceRow(
                n_scenarios=n,
                n_seeds=len(seeds),
                p10_mean=mean(p10s),
                p10_low=min(p10s),
                p10_high=max(p10s),
                breach_mean=mean(breaches),
                breach_low=min(breaches),
                breach_high=max(breaches),
                half_width=mean(half_widths),
                seconds_per_run=elapsed / len(seeds),
            )
        )
    return rows
