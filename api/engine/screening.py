"""What-if screening: what one prospective case would do to a firm's loan, without saving it.

docs/screening.md. A lender deciding whether to fund a new case asks: what is it worth, how much
would it add to the borrowing base, does it push any concentration share over a cap, and how does
the covenant picture change? This answers those by running the same rules twice, once on the
portfolio as it stands and once with the case added, and reporting both.

Pure: cases, one prospective case, a model and the loan terms in; figures out. Nothing is stored.

- The case is added at the end of the list. The simulation draws each case's luck in list order,
  so every existing case gets exactly the same futures in both runs ("common random numbers"):
  any change in the breach chance comes from the new case, not from new random draws.
- `advance` is the money the lender would lend against the case. It raises the loan balance, so a
  case can add collateral and still leave the covenants worse if too much is lent against it.

This is decision support, not a prediction, and not legal advice.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from engine.borrowing_base import (
    PER_JURISDICTION,
    PER_MDL,
    SINGLE_CASE,
    compute_borrowing_base,
)
from engine.covenants import check_covenants
from engine.inputs import CaseInput
from engine.monitoring import covenant_status
from engine.scenario_caps import CapRules
from engine.simulation import Ranges, build_sim_cases, simulate_portfolio
from engine.transition import TransitionModel
from engine.uncertainty import wilson_interval
from engine.valuation import CENTS, DEFAULT_DISCOUNT_RATE, value_case, value_portfolio

ZERO = Decimal("0")


class LoanTerms(Protocol):
    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


@dataclass(frozen=True)
class CaseView:
    """The prospective case on its own."""

    win_probability: Decimal  # chance of any recovery, from the model in force
    years_remaining: Decimal  # expected time until it resolves
    net_fee: Decimal  # what the firm keeps if it recovers
    expected_fee: Decimal  # net fee x win probability
    present_value: Decimal  # expected fee discounted, counting only what arrives by maturity
    value_if_recovers: Decimal  # present value given that it recovers; $0 if it loses
    eligible: bool  # False when its case type has no advance rate: it counts for nothing


@dataclass(frozen=True)
class LoanFigures:
    """The loan, once without and once with the case."""

    present_value: Decimal
    counted_value: Decimal  # after eligibility and the concentration caps
    borrowing_base: Decimal
    outstanding: Decimal
    available_credit: Decimal
    shortfall: Decimal  # how far the loan is above the borrowing base
    coverage_ratio: Decimal | None
    cushion: Decimal | None  # counted value above the covenant line; negative is below it
    covenant_level: str  # ok, watch or breach, the same four checks as the dashboard
    breach_probability: float | None  # simulated, after the caps; None with nothing outstanding
    # The same with assumption ranges (docs/assumption_ranges_plan.md): the table values are uncertain too
    breach_probability_ranges: float | None = None


@dataclass(frozen=True)
class ShareChange:
    """One concentration share the case touches, before and after."""

    key: str  # "single_case", "case_type", "jurisdiction" or "mdl"
    label: str  # the group: "the case itself", "class_action", "NY", an MDL docket
    before: float  # share of total present value, 0 to 1
    after: float
    limit: float | None  # the cap as a share, None when the facility has none
    over_before: bool
    over_after: bool


@dataclass(frozen=True)
class ScreenResult:
    case: CaseView
    advance: Decimal
    before: LoanFigures
    after: LoanFigures
    added_counted_value: Decimal  # counted value after minus before; under the case's value when caps bite
    added_borrowing_base: Decimal
    shares: list[ShareChange]
    flags: list[str]  # plain sentences on what to look at


def _share(part: Decimal, total: Decimal) -> float:
    return float(part / total) if total > 0 else 0.0


def loan_figures(cases: list[CaseInput], model: TransitionModel, terms: LoanTerms, outstanding: Decimal, *,
                 correlations: dict, n_scenarios: int, seed: int) -> LoanFigures:
    """The dashboard's loan figures for these cases at this balance."""
    valuation = value_portfolio(cases, model)
    base = compute_borrowing_base(
        cases, valuation.case_valuations, advance_rates=terms.advance_rates,
        concentration_limits=terms.concentration_limits, commitment=terms.commitment, outstanding=outstanding,
    )
    cov = check_covenants(base, outstanding=outstanding, min_coverage_ratio=terms.min_coverage_ratio)
    breach = high = with_ranges = None
    if outstanding > 0:
        sim_cases = build_sim_cases(cases, model)

        def simulate(ranges: Ranges | None):
            return simulate_portfolio(
                sim_cases, n_scenarios, seed, float(DEFAULT_DISCOUNT_RATE), float(outstanding),
                correlations=correlations, min_coverage_ratio=float(terms.min_coverage_ratio),
                cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits), ranges=ranges,
            )

        sim = simulate(None)
        breach = sim.exact_breach_probability
        _, high = wilson_interval(breach, sim.n_scenarios)
        with_ranges = simulate(Ranges()).exact_breach_probability
    status = covenant_status(
        counted_value=base.counted_value, outstanding=outstanding, min_coverage_ratio=terms.min_coverage_ratio,
        coverage_breached=cov.coverage_breached, borrowing_base_deficiency=cov.borrowing_base_deficiency,
        breach_range_high=high,
    )
    return LoanFigures(
        present_value=base.total_present_value, counted_value=base.counted_value,
        borrowing_base=base.borrowing_base, outstanding=outstanding, available_credit=base.available_credit,
        shortfall=cov.borrowing_base_deficiency, coverage_ratio=cov.coverage_ratio,
        cushion=status.cushion.amount if status.cushion else None,
        covenant_level=status.level, breach_probability=breach, breach_probability_ranges=with_ranges,
    )


def case_view(case: CaseInput, model: TransitionModel, terms: LoanTerms) -> CaseView:
    outlook = model.outlook(case)
    v = value_case(case, model)
    p = outlook.probability
    return CaseView(
        win_probability=p, years_remaining=outlook.years_remaining, net_fee=case.net_fee.quantize(CENTS),
        expected_fee=v.expected_fee, present_value=v.present_value,
        value_if_recovers=(v.present_value / p).quantize(CENTS) if p > 0 else ZERO,
        eligible=case.case_type in terms.advance_rates,
    )


def share_changes(cases: list[CaseInput], new: CaseInput, model: TransitionModel,
                  limits: dict[str, Decimal]) -> list[ShareChange]:
    """The shares of total present value held by the groups the new case joins."""
    old_pv = [v.present_value for v in value_portfolio(cases, model).case_valuations]
    new_pv = value_case(new, model).present_value
    old_total = sum(old_pv, ZERO)
    new_total = old_total + new_pv

    def group(key: str, label: str, member, limit_key: str) -> ShareChange:
        part = sum((pv for c, pv in zip(cases, old_pv) if member(c)), ZERO)
        limit = limits.get(limit_key)
        before, after = _share(part, old_total), _share(part + new_pv, new_total)
        cap = float(limit) if limit is not None else None
        return ShareChange(key, label, before, after, cap,
                           cap is not None and before > cap, cap is not None and after > cap)

    out = [group("single_case", "the case itself", lambda c: False, SINGLE_CASE)]
    out.append(group("case_type", new.case_type, lambda c: c.case_type == new.case_type, new.case_type))
    out.append(group("jurisdiction", new.jurisdiction, lambda c: c.jurisdiction == new.jurisdiction,
                     PER_JURISDICTION))
    if new.mdl_docket:
        out.append(group("mdl", new.mdl_docket, lambda c: c.mdl_docket == new.mdl_docket, PER_MDL))
    return out


def _money(v: Decimal) -> str:
    return f"${v:,.0f}"


def flags(case: CaseView, before: LoanFigures, after: LoanFigures, advance: Decimal,
          shares: list[ShareChange], terms: LoanTerms, added_counted: Decimal) -> list[str]:
    out = []
    if not case.eligible:
        out.append("Its case type has no advance rate, so it adds nothing to the borrowing base.")
    elif case.present_value > 0 and added_counted < case.present_value - Decimal("0.01"):
        out.append(f"The caps count only {_money(added_counted)} of its {_money(case.present_value)} value.")
    elif added_counted > case.present_value + Decimal("0.01"):
        out.append(f"It adds {_money(added_counted)} of counted value, more than its own "
                   f"{_money(case.present_value)}: a bigger total loosens the caps on cases already there.")
    if case.present_value == 0 and case.net_fee > 0:
        out.append("None of its value is expected before the loan matures.")
    for s in shares:
        if s.over_after and not s.over_before:
            if s.key == "single_case":
                out.append(f"It would be {s.after:.1%} of the portfolio, over the {s.limit:.0%} single-case cap.")
            else:
                out.append(f"It pushes the {s.label} share over its {s.limit:.0%} cap ({s.after:.1%}).")
    if advance > terms.commitment - before.outstanding:
        out.append(f"The advance is more than the {_money(terms.commitment - before.outstanding)} "
                   "left on the commitment.")
    if after.shortfall > 0 and before.shortfall > 0:
        out.append(f"The loan stays over the borrowing base: {_money(after.shortfall)} over, "
                   f"against {_money(before.shortfall)} today.")
    elif after.shortfall > 0:
        out.append(f"The loan would be {_money(after.shortfall)} over the borrowing base.")
    elif before.shortfall > 0:
        out.append(f"The loan would no longer be over the borrowing base (it is {_money(before.shortfall)} over today).")
    rank = {"ok": 0, "watch": 1, "breach": 2}
    if rank[after.covenant_level] > rank[before.covenant_level]:
        out.append(f"Covenant status worsens from {before.covenant_level} to {after.covenant_level}.")
    elif rank[after.covenant_level] < rank[before.covenant_level]:
        out.append(f"Covenant status improves from {before.covenant_level} to {after.covenant_level}.")
    return out


def screen_case(cases: list[CaseInput], new: CaseInput, model: TransitionModel, terms: LoanTerms, *,
                advance: Decimal = ZERO, correlations: dict, n_scenarios: int, seed: int) -> ScreenResult:
    """The loan without and with the prospective case, and `advance` more lent against it."""
    if advance < 0:
        raise ValueError("advance cannot be negative")
    run = dict(correlations=correlations, n_scenarios=n_scenarios, seed=seed)
    before = loan_figures(cases, model, terms, terms.outstanding, **run)
    after = loan_figures([*cases, new], model, terms, terms.outstanding + advance, **run)
    view = case_view(new, model, terms)
    shares = share_changes(cases, new, model, terms.concentration_limits)
    added_counted = after.counted_value - before.counted_value
    return ScreenResult(
        case=view, advance=advance, before=before, after=after,
        added_counted_value=added_counted, added_borrowing_base=after.borrowing_base - before.borrowing_base,
        shares=shares, flags=flags(view, before, after, advance, shares, terms, added_counted),
    )
