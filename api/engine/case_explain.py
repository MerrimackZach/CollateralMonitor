"""The per-case view: why one case is worth what it is, and how much the firm's loan leans on it.

Pure: the firm's cases, which one, a model and the loan terms in; the explanation out.

- The value is built up one step at a time, from the projected fee to the present value, each step a
  plain multiplication a reader can check (docs/assumptions.md, docs/borrowing_base_plan.md).
- "Without it" means the case recovers nothing. It stays in its place in the list with a fee of zero,
  so every other case draws exactly the same simulated futures (common random numbers, as in
  engine/screening.py) and every difference comes from this one case. Leaving a case out and it
  recovering nothing give the same borrowing base, since a case worth nothing adds nothing to the total.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Protocol

from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.inputs import CaseInput
from engine.scenario_caps import CapRules
from engine.simulation import build_sim_cases, simulate_portfolio
from engine.transition import TransitionModel
from engine.valuation import CENTS, DEFAULT_DISCOUNT_RATE, value_case, value_portfolio

ZERO = Decimal("0")


class LoanTerms(Protocol):
    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


@dataclass(frozen=True)
class Step:
    """One line of the build-up: what is done, and the value after it."""

    key: str  # projected_fee, fee_share, common_benefit, recovery, timing, maturity
    label: str
    factor: Decimal | None  # what the previous value is multiplied by; None for the starting fee
    value: Decimal
    note: str


@dataclass(frozen=True)
class LoanSide:
    """The loan with the case, or with the case recovering nothing."""

    present_value: Decimal
    counted_value: Decimal
    borrowing_base: Decimal
    shortfall: Decimal  # how far the loan is above the borrowing base
    coverage_ratio: Decimal | None
    p10: float | None  # simulated; None when nothing is outstanding
    breach_probability: float | None  # exact, after the caps
    shortfall_probability: float | None


@dataclass(frozen=True)
class CaseExplanation:
    steps: list[Step]
    present_value: Decimal
    rank: int  # 1 = the firm's most valuable case
    case_count: int
    share_of_firm: float  # of the firm's total present value
    win_probability: Decimal
    years_remaining: Decimal
    eligible: bool  # its case type has an advance rate
    with_case: LoanSide | None  # None when the firm has no loan
    without_case: LoanSide | None
    counted_value_added: Decimal | None  # counted value with it minus without: after the caps
    borrowing_base_added: Decimal | None
    breach_rise_if_lost: float | None  # breach chance if it recovers nothing, minus breach chance with it
    p10_fall_if_lost: float | None  # P10 with it minus P10 if it recovers nothing


def value_steps(case: CaseInput, model: TransitionModel, rate: Decimal = DEFAULT_DISCOUNT_RATE) -> list[Step]:
    """From projected fee to present value, one multiplication at a time."""
    outlook = model.outlook(case)
    steps = [Step("projected_fee", "Projected fee", None, case.projected_fee.quantize(CENTS),
                  "The whole contingency fee if the case recovers, before any split.")]
    after_split = case.projected_fee * case.fee_share
    steps.append(Step("fee_share", "Firm's share", case.fee_share, after_split.quantize(CENTS),
                      "Whole fee kept." if case.fee_share == 1 else
                      "After a referral or co-counsel split."))
    net = case.net_fee
    if case.common_benefit_share:
        steps.append(Step("common_benefit", "MDL common-benefit assessment", 1 - case.common_benefit_share,
                          net.quantize(CENTS), f"MDL {case.mdl_docket} takes {case.common_benefit_share:.0%} "
                          "of the fee for the lawyers who ran the shared work."))
    expected = value_case(replace(case, months_to_maturity=None), model, rate)
    steps.append(Step("recovery", "Recovery chance", outlook.probability, expected.expected_fee,
                      f"A {case.case_type.replace('_', ' ')} case at {case.stage.replace('_', ' ')} recovers "
                      f"{outlook.probability:.0%} of the time (assumption table)."))
    timing = expected.present_value / expected.expected_fee if expected.expected_fee else Decimal(0)
    steps.append(Step("timing", "Discount for timing", timing.quantize(Decimal("0.0001")), expected.present_value,
                      f"About {outlook.years_remaining} years to resolve, discounted at {rate:.0%} a year."))
    if case.months_to_maturity is not None:
        final = value_case(case, model, rate).present_value
        cut = final / expected.present_value if expected.present_value else Decimal(0)
        steps.append(Step("maturity", "Paid before the loan matures", cut.quantize(Decimal("0.0001")), final,
                          f"Only value expected within {case.months_to_maturity / 12:.1f} years, when the "
                          "loan is due, counts."))
    return steps


def _side(cases, model, terms: LoanTerms, *, correlations, n_scenarios, seed) -> LoanSide:
    vals = value_portfolio(cases, model).case_valuations
    base = compute_borrowing_base(cases, vals, advance_rates=terms.advance_rates,
                                  concentration_limits=terms.concentration_limits, commitment=terms.commitment,
                                  outstanding=terms.outstanding)
    cov = check_covenants(base, outstanding=terms.outstanding, min_coverage_ratio=terms.min_coverage_ratio)
    p10 = breach = short = None
    if terms.outstanding > 0:
        sim = simulate_portfolio(
            build_sim_cases(cases, model), n_scenarios, seed, float(DEFAULT_DISCOUNT_RATE), float(terms.outstanding),
            correlations=correlations, min_coverage_ratio=float(terms.min_coverage_ratio),
            cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits))
        p10, breach, short = sim.p10, sim.exact_breach_probability, sim.shortfall_probability
    return LoanSide(base.total_present_value, base.counted_value, base.borrowing_base, cov.borrowing_base_deficiency,
                    cov.coverage_ratio, p10, breach, short)


def explain_case(cases: list[CaseInput], index: int, model: TransitionModel, terms: LoanTerms | None, *,
                 correlations: dict, n_scenarios: int, seed: int) -> CaseExplanation:
    """Explain cases[index]. Without terms (no loan), only the value build-up and its share are given."""
    if not 0 <= index < len(cases):
        raise IndexError(f"no case at position {index}")
    case = cases[index]
    pv = [v.present_value for v in value_portfolio(cases, model).case_valuations]
    total = sum(pv, ZERO)
    rank = 1 + sum(1 for i, v in enumerate(pv) if v > pv[index] or (v == pv[index] and i < index))
    outlook = model.outlook(case)
    with_side = without_side = None
    if terms is not None:
        run = dict(correlations=correlations, n_scenarios=n_scenarios, seed=seed)
        with_side = _side(cases, model, terms, **run)
        nothing = [replace(c, fee_share=Decimal(0)) if i == index else c for i, c in enumerate(cases)]
        without_side = _side(nothing, model, terms, **run)

    def diff(a, b):
        return None if a is None or b is None else a - b

    return CaseExplanation(
        steps=value_steps(case, model), present_value=pv[index], rank=rank, case_count=len(cases),
        share_of_firm=float(pv[index] / total) if total > 0 else 0.0,
        win_probability=outlook.probability, years_remaining=outlook.years_remaining,
        eligible=terms is None or case.case_type in terms.advance_rates,
        with_case=with_side, without_case=without_side,
        counted_value_added=diff(with_side and with_side.counted_value, without_side and without_side.counted_value),
        borrowing_base_added=diff(with_side and with_side.borrowing_base,
                                  without_side and without_side.borrowing_base),
        breach_rise_if_lost=diff(without_side and without_side.breach_probability,
                          with_side and with_side.breach_probability),
        p10_fall_if_lost=diff(with_side and with_side.p10, without_side and without_side.p10),
    )
