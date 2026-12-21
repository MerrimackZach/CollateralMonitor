"""Reviewing a proposed assumption version before anyone approves it (recalibration step 5b).

docs/recalibration_plan.md, "What a proposal shows before anyone approves", and addendum 4.
Everything here is pure: assumptions and cases in, figures out. app/proposal_review.py
fetches the firms from the database and calls these.

- cell_changes: each assumption before and after, beside the public figure, n and Z.
- attribution_cells: the in-between versions that split a change into three steps.
- firm_figures: one firm's figures under one set of assumptions.
- half_tail_cells: the proposal with each curve's assumed tail running at half speed.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

import numpy as np

from engine.assumptions import CellAssumption, cells_from_json, model_from_cells
from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.curves import Curve, lognormal_curve
from engine.inputs import CaseInput
from engine.monitoring import covenant_status
from engine.scenario_caps import CapRules
from engine.simulation import DURATION_SIGMA, build_sim_cases, simulate_portfolio
from engine.uncertainty import wilson_interval
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_portfolio

# A changed curve "relies heavily on its assumed tail" when at least this share of its
# cases is still open where the court data ends (addendum 4).
TAIL_WARNING_SHARE = 0.25

STEPS = ("discounting", "timing", "recovery")  # the order the change is split in


# ---------- each assumption before and after ----------

def timing_curve(cell: CellAssumption) -> Curve:
    """A cell's timing as a curve: its own, or today's lognormal around its expected time."""
    return cell.curve if cell.curve is not None else lognormal_curve(float(cell.years), DURATION_SIGMA)


def median_years(curve: Curve) -> float:
    """The time by which half the cases have ended."""
    return float(curve.years_at(np.array([0.5]))[0])


@dataclass(frozen=True)
class CellChange:
    case_type: str
    stage: str
    recovery_before: Decimal
    recovery_after: Decimal
    median_years_before: float
    median_years_after: float
    ended_12_before: float  # share ending within 12 months
    ended_12_after: float
    ended_24_before: float
    ended_24_after: float
    timing_changed: bool
    recovery_changed: bool
    # From the court data (None where the cell has none):
    public_recovery: float | None
    public_ended_12: float | None
    public_ended_24: float | None
    n_timing: float | None  # effective groups
    n_recovery: float | None
    z_timing: float | None  # weight on the data
    z_recovery: float | None
    data_months: int | None
    open_at_data_end: float | None  # share still open where the data ends: the assumed tail carries these
    tail_warning: bool


def cell_changes(before: list[CellAssumption], after_rows: list[dict]) -> list[CellChange]:
    """after_rows are a version's stored cells, each with the "detail" the proposal recorded."""
    old = {(c.case_type, c.stage): c for c in before}
    changes = []
    for row, new in zip(after_rows, cells_from_json(after_rows)):
        b = old[(new.case_type, new.stage)]
        d = row.get("detail", {})
        before_curve, after_curve = timing_curve(b), timing_curve(new)
        timing_changed = b.curve != new.curve or b.years != new.years
        open_end = d.get("open_at_data_end")
        changes.append(CellChange(
            case_type=new.case_type, stage=new.stage,
            recovery_before=b.probability, recovery_after=new.probability,
            median_years_before=round(median_years(before_curve), 2),
            median_years_after=round(median_years(after_curve), 2),
            ended_12_before=round(before_curve.end_within(12), 4),
            ended_12_after=round(after_curve.end_within(12), 4),
            ended_24_before=round(before_curve.end_within(24), 4),
            ended_24_after=round(after_curve.end_within(24), 4),
            timing_changed=timing_changed,
            recovery_changed=b.probability != new.probability,
            public_recovery=d.get("public_recovery"), public_ended_12=d.get("public_ended_12"),
            public_ended_24=d.get("public_ended_24"),
            n_timing=d.get("n_timing"), n_recovery=d.get("n_recovery"),
            z_timing=d.get("z_timing"), z_recovery=d.get("z_recovery"),
            data_months=d.get("data_months"), open_at_data_end=open_end,
            tail_warning=timing_changed and new.curve is not None and open_end is not None
            and open_end >= TAIL_WARNING_SHARE,
        ))
    return changes


# ---------- splitting a change into three steps ----------

def attribution_cells(before: list[CellAssumption], after: list[CellAssumption]) -> list[list[CellAssumption]]:
    """[before, after discounting, after timing, after] (addendum 4).

    1. Discounting: where a cell gets a curve and had none, its old timing written as a curve.
       Same timing, but the discount is averaged over the months instead of taken at one time.
    2. Timing: the new curve and expected time, with the old recovery chance.
    3. Recovery: the new recovery chance. This is the proposal itself.
    Each step's effect is the difference from the one before, so the three add up exactly.
    """
    old = {(c.case_type, c.stage): c for c in before}
    discounting, timing = [], []
    for a in after:
        b = old[(a.case_type, a.stage)]
        if b.curve is None and a.curve is not None:
            discounting.append(CellAssumption(b.case_type, b.stage, b.probability, b.years,
                                              lognormal_curve(float(b.years), DURATION_SIGMA)))
        else:
            discounting.append(b)
        timing.append(CellAssumption(a.case_type, a.stage, b.probability, a.years, a.curve))
    return [list(before), discounting, timing, list(after)]


def half_tail_cells(after_rows: list[dict]) -> list[CellAssumption]:
    """The proposal with each curve's assumed tail (after the court data ends) at half speed.

    The proposal stores these curves (detail "curve_half_tail"). Cells without one are unchanged.
    """
    cells = []
    for row, cell in zip(after_rows, cells_from_json(after_rows)):
        half = row.get("detail", {}).get("curve_half_tail")
        cells.append(cell if half is None else CellAssumption(
            cell.case_type, cell.stage, cell.probability, cell.years, Curve(tuple(float(v) for v in half))))
    return cells


# ---------- one firm under one set of assumptions ----------

class LoanTerms(Protocol):
    """What firm_figures needs from a facility (app.services.FacilityTerms has it)."""

    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


@dataclass(frozen=True)
class FirmFigures:
    present_value: Decimal
    borrowing_base: Decimal
    available_credit: Decimal
    coverage_ratio: Decimal | None  # None when nothing is outstanding
    covenant_level: str  # ok, watch or breach: the dashboard's covenant status
    breach_probability: float | None  # simulated, after the caps; None when nothing is outstanding


def borrowing_base(cases: list[CaseInput], cells: list[CellAssumption], terms: LoanTerms):
    """Value the cases and run the borrowing base and covenant checks, as the dashboard does."""
    valuation = value_portfolio(cases, model_from_cells(cells))
    base = compute_borrowing_base(
        cases, valuation.case_valuations,
        advance_rates=terms.advance_rates, concentration_limits=terms.concentration_limits,
        commitment=terms.commitment, outstanding=terms.outstanding,
    )
    cov = check_covenants(base, outstanding=terms.outstanding, min_coverage_ratio=terms.min_coverage_ratio)
    return base, cov


def firm_figures(cases: list[CaseInput], cells: list[CellAssumption], terms: LoanTerms, *,
                 correlations: dict[str, float], n_scenarios: int, seed: int) -> FirmFigures:
    """The figures /covenant-status shows, under these assumptions instead of version 1."""
    base, cov = borrowing_base(cases, cells, terms)
    breach, range_high = None, None
    if terms.outstanding > 0:
        sim = simulate_portfolio(
            build_sim_cases(cases, model_from_cells(cells)), n_scenarios, seed,
            float(DEFAULT_DISCOUNT_RATE), float(terms.outstanding),
            correlations=correlations, min_coverage_ratio=float(terms.min_coverage_ratio),
            cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits),
        )
        breach = sim.exact_breach_probability
        _, range_high = wilson_interval(breach, sim.n_scenarios)
    status = covenant_status(
        counted_value=base.counted_value, outstanding=terms.outstanding,
        min_coverage_ratio=terms.min_coverage_ratio, coverage_breached=cov.coverage_breached,
        borrowing_base_deficiency=cov.borrowing_base_deficiency, breach_range_high=range_high,
    )
    return FirmFigures(
        present_value=base.total_present_value, borrowing_base=base.borrowing_base,
        available_credit=base.available_credit, coverage_ratio=cov.coverage_ratio,
        covenant_level=status.level, breach_probability=breach,
    )
