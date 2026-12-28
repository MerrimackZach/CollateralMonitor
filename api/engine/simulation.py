import math
from collections.abc import Iterator
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
from scipy.special import ndtr, ndtri  # normal CDF and its inverse, on whole arrays

from engine.curves import Curve
from engine.inputs import CaseInput
from engine.scenario_caps import Bucket, CapRules, cap_one_case, counted_from_buckets
from engine.transition import TransitionModel

_NORMAL = NormalDist()  # standard normal distribution, from the standard library


@dataclass(frozen=True)
class SimCase:
    case_id: str
    win_prob: float     # chance of any recovery (win or settlement)
    mean_years: float   # expected time until resolution
    fee_low: float
    fee_mode: float     # most likely fee
    fee_high: float
    group: str = "default"  # cases in the same group share one luck shock
    # Only the exact covenant test reads these two (see engine/scenario_caps.py).
    case_type: str = ""
    jurisdiction: str = ""
    mdl_docket: str | None = None  # for the MDL cap inside each simulated future
    horizon_years: float | None = None  # the loan's maturity: a case ending later pays nothing toward it
    curve: Curve | None = None  # a recalibrated version's timing; None means today's lognormal
    cell: str = ""  # the assumption table cell, "case_type:stage"; assumption ranges draw one value per cell


@dataclass(frozen=True)
class Ranges:
    """Assumption ranges (docs/assumption_ranges_plan.md): each future draws its own table values.

    win_concentration is kappa: a cell's win chance is Beta(p * kappa, (1 - p) * kappa), average p.
    duration_sigma sets one multiplier per cell, exp(sigma * z - sigma^2 / 2), average 1.
    shared=True gives every case in a cell the same draws in a future; False gives each case its own.
    """

    win_concentration: float = 10.0
    duration_sigma: float = 0.5
    shared: bool = True

    def __post_init__(self):
        if self.win_concentration <= 0 or self.duration_sigma < 0:
            raise ValueError("win_concentration must be above 0 and duration_sigma at least 0")


RANGE_STREAM = 0x52414E47  # "RANG": the ranges' own random stream, so each case's luck is unchanged


DURATION_SIGMA = 0.5  # how spread out resolution times are
DEFAULT_BINS = 30  # histogram bins for the distribution chart


def _win_cutoff(win_prob: float) -> float:
    """A case wins when its luck score falls below this cutoff.

    The cutoff is chosen so that exactly win_prob of all possible luck
    scores fall below it.
    """
    if win_prob <= 0.0:
        return -math.inf  # never wins
    if win_prob >= 1.0:
        return math.inf  # always wins
    return _NORMAL.inv_cdf(win_prob)


def simulate_case(
    case: SimCase,
    n_scenarios: int,
    rng: np.random.Generator,
    annual_discount_rate: float,
    shock: np.ndarray | None = None,
    correlation: float = 0.0,
    win_probs: np.ndarray | None = None,
    time_scale: np.ndarray | None = None,
) -> np.ndarray:
    """Return one present value per scenario (array of length n_scenarios).

    win_probs and time_scale, when given, are this case's drawn win chance and duration multiplier
    in each scenario (assumption ranges). They change the cutoff and the timing, not the random draws.
    """
    own_luck = rng.standard_normal(n_scenarios)
    if shock is None or correlation == 0.0:
        luck = own_luck
    else:
        # Mix the group's shared luck with this case's own luck.
        luck = math.sqrt(correlation) * shock + math.sqrt(1.0 - correlation) * own_luck
    if win_probs is None:
        won = luck < _win_cutoff(case.win_prob)
    else:
        won = luck < ndtri(win_probs)  # the cutoff for each scenario's own win chance (0 -> -inf, 1 -> inf)

    if case.curve is None:
        # Resolution time: lognormal, centered so the average equals mean_years
        mu = np.log(case.mean_years) - DURATION_SIGMA**2 / 2
        years = rng.lognormal(mu, DURATION_SIGMA, n_scenarios)
    else:
        # Read off the curve, using the same random draws a lognormal would have used, so a
        # change of assumptions changes the timing and not the luck.
        years = case.curve.years_at(ndtr(rng.standard_normal(n_scenarios)))

    if case.fee_low == case.fee_high:
        fees = np.full(n_scenarios, case.fee_mode)
    else:
        fees = rng.triangular(case.fee_low, case.fee_mode, case.fee_high, n_scenarios)

    if time_scale is not None:
        years = years * time_scale
    discount = (1 + annual_discount_rate) ** (-years)
    if case.horizon_years is not None:
        won = won & (years <= case.horizon_years)  # resolving after maturity can't repay the loan
    return np.where(won, fees * discount, 0.0)


def _case_values(
    cases: list[SimCase],
    n_scenarios: int,
    seed: int,
    annual_discount_rate: float,
    correlations: dict[str, float],
    ranges: Ranges | None = None,
) -> Iterator[tuple[SimCase, np.ndarray]]:
    """Each case with its value in every scenario, in a fixed order.

    A fresh generator from the seed means two calls draw exactly the same
    random numbers, so the same futures can be replayed. Assumption ranges
    draw from a second generator, so each case's luck is the same with or without them.
    """
    rng = np.random.default_rng(seed)  # one generator for the whole run
    params = _ParameterDraws(ranges, n_scenarios, seed) if ranges is not None else None
    shocks: dict[str, np.ndarray] = {}  # one shared shock per group
    for i, case in enumerate(cases):
        if case.group not in shocks:
            shocks[case.group] = rng.standard_normal(n_scenarios)
        win_probs, time_scale = params.draw(case, i) if params is not None else (None, None)
        yield case, simulate_case(
            case,
            n_scenarios,
            rng,
            annual_discount_rate,
            shock=shocks[case.group],
            correlation=correlations.get(case.group, 0.0),
            win_probs=win_probs,
            time_scale=time_scale,
        )


class _ParameterDraws:
    """The drawn win chances and duration multipliers, one set per cell (or per case) per scenario."""

    def __init__(self, ranges: Ranges, n_scenarios: int, seed: int):
        self.ranges, self.n = ranges, n_scenarios
        self.rng = np.random.default_rng([seed, RANGE_STREAM])
        self.drawn: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}

    def draw(self, case: SimCase, index: int) -> tuple[np.ndarray, np.ndarray]:
        # Shared: one draw per (cell, table value). Not shared: one per case.
        key = (case.cell, case.win_prob) if self.ranges.shared else (index,)
        if key not in self.drawn:
            p, kappa = case.win_prob, self.ranges.win_concentration
            if p <= 0.0 or p >= 1.0:
                probs = np.full(self.n, min(max(p, 0.0), 1.0))  # certain either way: nothing to draw
            else:
                probs = self.rng.beta(p * kappa, (1.0 - p) * kappa, self.n)
            sigma = self.ranges.duration_sigma
            scale = np.exp(sigma * self.rng.standard_normal(self.n) - sigma**2 / 2)
            self.drawn[key] = (probs, scale)
        return self.drawn[key]


def _counted_values(
    cases: list[SimCase],
    n_scenarios: int,
    seed: int,
    annual_discount_rate: float,
    correlations: dict[str, float],
    totals: np.ndarray,
    rules: CapRules,
    ranges: Ranges | None = None,
) -> np.ndarray:
    """Replay the futures and return counted value (after the caps) in each.

    The caps are shares of each future's total, which is only known after every
    case is drawn. So the futures are drawn twice: once for the totals, then
    again here, capping each case as it arrives and keeping only one running
    sum per (jurisdiction, case type). Memory stays small at any scenario count.
    """
    buckets: dict[Bucket, np.ndarray] = {}
    replayed = np.zeros(n_scenarios)
    for case, values in _case_values(
        cases, n_scenarios, seed, annual_discount_rate, correlations, ranges
    ):
        replayed += values
        key = (case.jurisdiction, case.case_type, case.mdl_docket)
        buckets[key] = buckets.get(key, 0.0) + cap_one_case(
            values, case.case_type, totals, rules
        )
    if not np.array_equal(replayed, totals):
        raise RuntimeError("the replay drew different futures from the first pass")
    return counted_from_buckets(buckets, totals, rules)


@dataclass(frozen=True)
class SimulationResult:
    n_scenarios: int
    seed: int
    mean: float
    p10: float
    p50: float
    p90: float
    outstanding_balance: float
    shortfall_probability: float
    covenant_line: float  # value below which the coverage covenant is breached
    covenant_breach_probability: float  # raw value below the line: a lower bound
    bin_edges: tuple[float, ...]  # one more edge than there are bins
    bin_counts: tuple[int, ...]  # scenarios falling in each bin
    # Counted value (after eligibility and the concentration caps) below the
    # line: the covenant as the loan defines it. None when no cap rules were given.
    exact_breach_probability: float | None = None


def simulate_portfolio(
    cases: list[SimCase],
    n_scenarios: int,
    seed: int,
    annual_discount_rate: float,
    outstanding_balance: float,
    correlations: dict[str, float] | None = None,
    min_coverage_ratio: float = 0.0,
    n_bins: int = DEFAULT_BINS,
    cap_rules: CapRules | None = None,
    ranges: Ranges | None = None,
) -> SimulationResult:
    """correlations maps a group name to its rho (0 to 1). Missing groups get 0.

    The covenant line is min_coverage_ratio times the outstanding balance.
    covenant_breach_probability compares it with raw simulated value, so it is
    a lower bound: the real covenant counts value after concentration caps,
    which is never more than raw value. With cap_rules, the same futures are
    replayed with the caps applied, giving exact_breach_probability.
    With ranges, each future first draws its own table values (docs/assumption_ranges_plan.md).
    """
    correlations = correlations or {}
    for group, rho in correlations.items():
        if not 0.0 <= rho <= 1.0:
            raise ValueError(f"correlation for {group!r} must be 0 to 1, got {rho}")

    totals = np.zeros(n_scenarios)  # portfolio value in each scenario
    for _, values in _case_values(
        cases, n_scenarios, seed, annual_discount_rate, correlations, ranges
    ):
        totals += values

    p10, p50, p90 = np.percentile(totals, [10, 50, 90])
    shortfall = float((totals < outstanding_balance).mean())

    covenant_line = min_coverage_ratio * outstanding_balance
    breach = float((totals < covenant_line).mean()) if covenant_line > 0 else 0.0

    exact_breach = None
    if cap_rules is not None:
        if covenant_line > 0:
            counted = _counted_values(
                cases,
                n_scenarios,
                seed,
                annual_discount_rate,
                correlations,
                totals,
                cap_rules,
                ranges,
            )
            exact_breach = float((counted < covenant_line).mean())
        else:
            exact_breach = 0.0

    counts, edges = np.histogram(totals, bins=n_bins)

    return SimulationResult(
        n_scenarios=n_scenarios,
        seed=seed,
        mean=float(totals.mean()),
        p10=float(p10),
        p50=float(p50),
        p90=float(p90),
        outstanding_balance=outstanding_balance,
        shortfall_probability=shortfall,
        covenant_line=covenant_line,
        covenant_breach_probability=breach,
        bin_edges=tuple(float(e) for e in edges),
        bin_counts=tuple(int(c) for c in counts),
        exact_breach_probability=exact_breach,
    )


def build_sim_cases(cases: list[CaseInput], model: TransitionModel) -> list[SimCase]:
    """Convert engine inputs into simulation inputs using any TransitionModel."""
    sim_cases = []
    for i, case in enumerate(cases):
        outlook = model.outlook(case)
        fee = float(case.net_fee)  # what the firm keeps; Decimal -> float, once, at the boundary
        sim_cases.append(
            SimCase(
                case_id=str(i),
                win_prob=float(outlook.probability),
                mean_years=float(outlook.years_remaining),
                fee_low=fee,
                fee_mode=fee,
                fee_high=fee,
                group=case.case_type,  # mass torts shocked together, etc.
                case_type=case.case_type,
                jurisdiction=case.jurisdiction,
                mdl_docket=case.mdl_docket,
                horizon_years=None if case.months_to_maturity is None else case.months_to_maturity / 12,
                curve=outlook.curve,
                cell=f"{case.case_type}:{case.stage}",
            )
        )
    return sim_cases
