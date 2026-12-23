"""One-at-a-time sensitivity: which input moves the loan's figures most.

docs/stress_tests.md, "Sensitivity". Each input is moved one notch worse and one notch better
while every other input stays at today's value; the borrowing base and the simulated breach chance
are worked out again each time. Sorted by how far the borrowing base swings, the bars make the
"tornado" chart: the widest at the top is the input that most needs to be right.

Pure: cases, a model and the loan terms in, figures out.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Protocol

from engine.borrowing_base import compute_borrowing_base
from engine.inputs import CaseInput
from engine.scenario_caps import CapRules
from engine.simulation import build_sim_cases, simulate_portfolio
from engine.transition import StageOutlook, TransitionModel
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_portfolio

RATE_STEP = Decimal("0.04")  # discount rate 12% -> 16% worse, 8% better
WIN_FACTOR = Decimal("0.10")  # every recovery chance x 0.9 worse, x 1.1 better (at most 100%)
ADVANCE_STEP = Decimal("0.05")  # every advance rate 5 points lower worse, 5 higher better
HIGH_CORRELATIONS = {"mass_tort": 0.6, "class_action": 0.4, "pi": 0.0}  # the PDF's "High" setting
INDEPENDENT = {"mass_tort": 0.0, "class_action": 0.0, "pi": 0.0}


class LoanTerms(Protocol):
    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


@dataclass(frozen=True)
class ScaledModel:
    """Another model with every recovery chance multiplied by `factor`, at most 100%."""

    base: TransitionModel
    factor: Decimal

    def outlook(self, case: CaseInput) -> StageOutlook:
        o = self.base.outlook(case)
        return replace(o, probability=min(o.probability * self.factor, Decimal(1)))


@dataclass(frozen=True)
class Setting:
    discount_rate: Decimal = DEFAULT_DISCOUNT_RATE
    win_factor: Decimal = Decimal(1)
    correlations: dict | None = None  # None: today's
    advance_shift: Decimal = Decimal(0)


@dataclass(frozen=True)
class Figures:
    borrowing_base: Decimal
    breach_probability: float | None  # None when nothing is outstanding


@dataclass(frozen=True)
class Swing:
    key: str
    name: str
    worse_label: str
    better_label: str
    worse: Figures
    better: Figures
    borrowing_base_swing: Decimal  # better minus worse
    breach_swing: float | None  # worse minus better, in probability


def figures(cases: list[CaseInput], model: TransitionModel, terms: LoanTerms, setting: Setting, *,
            correlations: dict, n_scenarios: int, seed: int) -> Figures:
    m = model if setting.win_factor == 1 else ScaledModel(model, setting.win_factor)
    rates = {k: min(max(v + setting.advance_shift, Decimal(0)), Decimal(1)) for k, v in terms.advance_rates.items()}
    valuation = value_portfolio(cases, m, setting.discount_rate)
    base = compute_borrowing_base(
        cases, valuation.case_valuations, advance_rates=rates, concentration_limits=terms.concentration_limits,
        commitment=terms.commitment, outstanding=terms.outstanding,
    )
    breach = None
    if terms.outstanding > 0:
        sim = simulate_portfolio(
            build_sim_cases(cases, m), n_scenarios, seed, float(setting.discount_rate), float(terms.outstanding),
            correlations=setting.correlations if setting.correlations is not None else correlations,
            min_coverage_ratio=float(terms.min_coverage_ratio),
            cap_rules=CapRules.from_terms(rates, terms.concentration_limits),
        )
        breach = sim.exact_breach_probability
    return Figures(base.borrowing_base, breach)


def _pct(v: Decimal) -> str:
    return f"{v:.0%}"


def run_sensitivity(cases: list[CaseInput], model: TransitionModel, terms: LoanTerms, *,
                    correlations: dict, n_scenarios: int, seed: int) -> tuple[Figures, list[Swing]]:
    """(today, one swing per input), widest borrowing-base swing first; ties: wider breach swing first."""
    run = dict(correlations=correlations, n_scenarios=n_scenarios, seed=seed)
    today = figures(cases, model, terms, Setting(), **run)
    r = DEFAULT_DISCOUNT_RATE
    inputs = [
        ("discount_rate", "Discount rate",
         Setting(discount_rate=r + RATE_STEP), f"{_pct(r + RATE_STEP)} instead of {_pct(r)}",
         Setting(discount_rate=r - RATE_STEP), f"{_pct(r - RATE_STEP)} instead of {_pct(r)}"),
        ("win_chances", "Win chances",
         Setting(win_factor=1 - WIN_FACTOR), f"every one {WIN_FACTOR:.0%} lower",
         Setting(win_factor=1 + WIN_FACTOR), f"every one {WIN_FACTOR:.0%} higher (at most 100%)"),
        ("correlation", "Correlation",
         Setting(correlations=HIGH_CORRELATIONS), "high: cases win and lose together more",
         Setting(correlations=INDEPENDENT), "independent: every case on its own"),
        ("advance_rates", "Advance rates",
         Setting(advance_shift=-ADVANCE_STEP), f"each {ADVANCE_STEP * 100:.0f} points lower",
         Setting(advance_shift=ADVANCE_STEP), f"each {ADVANCE_STEP * 100:.0f} points higher"),
    ]
    swings = []
    for key, name, worse_s, worse_label, better_s, better_label in inputs:
        worse = figures(cases, model, terms, worse_s, **run)
        better = figures(cases, model, terms, better_s, **run)
        breach_swing = (None if worse.breach_probability is None
                        else round(worse.breach_probability - better.breach_probability, 6))
        swings.append(Swing(key, name, worse_label, better_label, worse, better,
                            better.borrowing_base - worse.borrowing_base, breach_swing))
    swings.sort(key=lambda s: (-s.borrowing_base_swing, -(s.breach_swing or 0)))
    return today, swings
