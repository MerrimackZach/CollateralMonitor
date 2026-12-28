"""Deterministic stress tests: what the loan looks like if named things go wrong.

docs/stress_tests.md defines each scenario. Pure: cases, their valuations and the loan terms in,
one result per scenario out. Nothing is simulated: a scenario says exactly what happens, so the
answer is one number, not a distribution.

- A case that "loses" recovers nothing: its expected fee and present value become zero. It stays in
  the portfolio, so the concentration caps are worked out again on what is left, as a lender would.
- "Later" moves every payment the same number of years later. Discounting is (1 + rate) ^ -years,
  so that multiplies every present value by (1 + rate) ^ -years exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Protocol

from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.inputs import CaseInput
from engine.monitoring import covenant_status
from engine.valuation import CENTS, DEFAULT_DISCOUNT_RATE, CaseValuation, value_case

DELAY_YEARS = 2


class LoanTerms(Protocol):
    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


@dataclass(frozen=True)
class StressResult:
    key: str  # stable name, e.g. "three_largest_lose"
    name: str
    description: str  # what exactly happens, for this firm
    cases_affected: int
    present_value: Decimal
    borrowing_base: Decimal
    available_credit: Decimal
    shortfall: Decimal  # how far the loan is above the borrowing base
    coverage_ratio: Decimal | None
    covenant_level: str  # ok, watch or breach, from the covenant checks without the simulation
    borrowing_base_change: Decimal  # against today


def _money(value: Decimal) -> str:
    return f"${value:,.0f}"


def lose(valuations: list[CaseValuation], indices: set[int]) -> list[CaseValuation]:
    """The cases at these positions recover nothing."""
    zero = Decimal("0.00")
    return [CaseValuation(zero, zero) if i in indices else v for i, v in enumerate(valuations)]


def later(valuations: list[CaseValuation], years: int, rate: Decimal = DEFAULT_DISCOUNT_RATE,
          cases: list[CaseInput] | None = None, model=None) -> list[CaseValuation]:
    """Every payment `years` later: each present value times (1 + rate) ^ -years.

    With a loan maturity, moving a case later can also push it past maturity, where it counts
    for nothing. So those cases are valued again with `years` fewer years before maturity,
    then discounted for the delay (same months, all shifted by the delay).
    """
    factor = (Decimal(1) + rate) ** -years
    if cases is not None and model is not None and any(c.months_to_maturity is not None for c in cases):
        shifted = [c if c.months_to_maturity is None
                   else replace(c, months_to_maturity=max(c.months_to_maturity - 12 * years, 0.0)) for c in cases]
        valuations = [value_case(c, model, rate) for c in shifted]
    return [replace(v, present_value=(v.present_value * factor).quantize(CENTS)) for v in valuations]


def largest(valuations: list[CaseValuation], n: int) -> set[int]:
    """Positions of the n cases with the highest present value (ties: the earlier case)."""
    order = sorted(range(len(valuations)), key=lambda i: -valuations[i].present_value)
    return set(order[:n])


def largest_mdl(cases: list[CaseInput], valuations: list[CaseValuation]) -> tuple[str, set[int]] | None:
    """The MDL docket holding the most present value, and the positions of its cases."""
    totals: dict[str, Decimal] = {}
    for c, v in zip(cases, valuations):
        if c.mdl_docket:
            totals[c.mdl_docket] = totals.get(c.mdl_docket, Decimal(0)) + v.present_value
    if not totals:
        return None
    docket = min(totals, key=lambda d: (-totals[d], d))  # ties: the lower docket name
    return docket, {i for i, c in enumerate(cases) if c.mdl_docket == docket}


def scenarios(cases: list[CaseInput], valuations: list[CaseValuation],
              model=None) -> list[tuple[str, str, str, set[int] | None, list[CaseValuation]]]:
    """(key, name, description, affected positions or None for every case, valuations) per scenario.

    A scenario that would touch no case of this firm (no mass torts, say) is left out.
    """
    out = []
    every = set(range(len(cases)))

    one = largest(valuations, 1)
    if one:
        (i,) = one
        out.append(("largest_loses", "Largest case loses",
                    f"The case worth the most ({_money(valuations[i].present_value)}, a {cases[i].case_type} "
                    f"case in {cases[i].jurisdiction}) recovers nothing.", one, lose(valuations, one)))
    three = largest(valuations, 3)
    if len(three) > 1:
        total = sum((valuations[i].present_value for i in three), Decimal(0))
        out.append(("three_largest_lose", f"{len(three)} largest cases lose",
                    f"The {len(three)} cases worth the most ({_money(total)} together) recover nothing.",
                    three, lose(valuations, three)))
    mdl = largest_mdl(cases, valuations)
    if mdl is not None:
        docket, idx = mdl
        out.append(("largest_mdl_loses", "Largest MDL loses",
                    f"Every case in {docket}, the MDL holding the most value ({len(idx)} cases), recovers nothing.",
                    idx, lose(valuations, idx)))
    for case_type, label in (("mass_tort", "mass tort"), ("class_action", "class action")):
        idx = {i for i, c in enumerate(cases) if c.case_type == case_type}
        if idx:
            out.append((f"every_{case_type}_loses", f"Every {label} loses",
                        f"All {len(idx)} {label} cases recover nothing.", idx, lose(valuations, idx)))
    if cases:
        out.append(("two_years_later", f"Every case pays {DELAY_YEARS} years later",
                    f"Every case resolves {DELAY_YEARS} years later than expected, with the same recovery; "
                    f"each present value falls by the same {1 - 1 / (1 + DEFAULT_DISCOUNT_RATE) ** DELAY_YEARS:.1%}.",
                    None, later(valuations, DELAY_YEARS, cases=cases, model=model)))
    if len(three) > 1:
        out.append(("severe", "Severe: largest lose and the rest pay later",
                    f"The {len(three)} largest cases recover nothing, and every other case pays {DELAY_YEARS} years later.",
                    every, lose(later(valuations, DELAY_YEARS, cases=cases, model=model), three)))
    return out


def _result(key, name, description, affected, cases, valuations, terms: LoanTerms, base_bb) -> StressResult:
    base = compute_borrowing_base(
        cases, valuations, advance_rates=terms.advance_rates, concentration_limits=terms.concentration_limits,
        commitment=terms.commitment, outstanding=terms.outstanding,
    )
    cov = check_covenants(base, outstanding=terms.outstanding, min_coverage_ratio=terms.min_coverage_ratio)
    status = covenant_status(
        counted_value=base.counted_value, outstanding=terms.outstanding, min_coverage_ratio=terms.min_coverage_ratio,
        coverage_breached=cov.coverage_breached, borrowing_base_deficiency=cov.borrowing_base_deficiency,
        breach_range_high=None,
    )
    return StressResult(
        key=key, name=name, description=description,
        cases_affected=len(cases) if affected is None else len(affected),
        present_value=base.total_present_value, borrowing_base=base.borrowing_base,
        available_credit=base.available_credit, shortfall=cov.borrowing_base_deficiency,
        coverage_ratio=cov.coverage_ratio, covenant_level=status.level,
        borrowing_base_change=base.borrowing_base - (base_bb if base_bb is not None else base.borrowing_base),
    )


def run_stress_tests(cases: list[CaseInput], valuations: list[CaseValuation],
                     terms: LoanTerms, model=None) -> tuple[StressResult, list[StressResult]]:
    """(today, one result per scenario), in the order docs/stress_tests.md lists them.

    Pass the model when cases carry a loan maturity, so "pays later" can revalue them.
    """
    today = _result("today", "Today", "The portfolio as it stands.", set(), cases, valuations, terms, None)
    results = [_result(*s[:4], cases, s[4], terms, today.borrowing_base) for s in scenarios(cases, valuations, model)]
    return today, results
