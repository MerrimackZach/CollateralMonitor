"""The before-and-after review of an assumption version, for every firm in the database.

Recalibration step 5b (docs/recalibration_plan.md, "What a proposal shows before anyone
approves"). "Before" is the version the proposal was compared with (based_on); "after" is
the proposal. The figures come from engine/review.py; this file only fetches the firms.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.lending_range import ranges_for
from app.models import AssumptionVersion, Facility, Firm
from app.services import load_case_inputs, load_facility_terms
from engine import review as rv
from engine.assumptions import cells_from_json

NAMES_NOTE = "Names are typed in, not verified: the app has no sign-in yet."


@dataclass(frozen=True)
class StepEffect:
    """How much one step moved present value and the borrowing base."""

    step: str  # discounting, timing or recovery
    present_value: Decimal
    borrowing_base: Decimal


@dataclass(frozen=True)
class FirmReview:
    firm_id: int
    name: str
    outstanding: Decimal
    before: rv.FirmFigures
    after: rv.FirmFigures
    steps: list[StepEffect]  # add up exactly to after - before
    half_tail_borrowing_base: Decimal  # the proposal with every assumed tail at half speed
    safe_borrowing_base: Decimal  # the safe case with this version as the middle (addendum 1)
    watch: bool  # the loan would be above the safe borrowing base
    borrowing_base_rises: bool
    covenant_changes: bool


@dataclass(frozen=True)
class ReviewWarning:
    kind: str  # borrowing_base_rises, covenant_changes, tail or out_of_date
    message: str


@dataclass(frozen=True)
class ProposalReview:
    version_id: int
    status: str
    based_on: int
    in_force: int
    out_of_date: bool  # compared with a version no longer in force: cannot be approved
    reason_required: bool  # approving needs a written reason: some firm's borrowing base rises
    cells: list[rv.CellChange]
    firms: list[FirmReview]
    warnings: list[ReviewWarning] = field(default_factory=list)
    names_note: str = NAMES_NOTE


def _money(value: Decimal) -> str:
    return f"${value:,.0f}"


def review_version(session: Session, version: AssumptionVersion, in_force_id: int,
                   firm_names: list[str] | None = None) -> ProposalReview:
    """firm_names limits the per-firm part to those firms (the signed-in user's); None means every firm."""
    if version.based_on is None:
        raise ValueError(f"Version {version.id} has no earlier version to compare with")
    before = cells_from_json(session.get(AssumptionVersion, version.based_on).cells)
    after = cells_from_json(version.cells)
    stages = rv.attribution_cells(before, after)
    half = rv.half_tail_cells(version.cells)
    safe, _ = ranges_for(after)
    sim = {"correlations": ALERT_CORRELATIONS, "n_scenarios": ALERT_SCENARIOS, "seed": ALERT_SEED}

    warnings = []
    if version.based_on != in_force_id:
        warnings.append(ReviewWarning("out_of_date", f"Compared with version {version.based_on}, but version "
                                f"{in_force_id} is now in force. Make the proposal again."))

    cells = rv.cell_changes(before, version.cells)
    for c in cells:
        if c.tail_warning:
            warnings.append(ReviewWarning("tail", f"{c.case_type} {c.stage}: {c.open_at_data_end:.0%} of cases are "
                                    f"still open where the court data ends (month {c.data_months}); "
                                    "the rest of the curve is assumed."))

    firms = []
    with_loans = select(Firm).join(Facility, Facility.firm_id == Firm.id).order_by(Firm.name).distinct()
    if firm_names is not None:
        with_loans = with_loans.where(Firm.name.in_(firm_names))
    for firm in session.scalars(with_loans):
        cases = load_case_inputs(session, firm.name)
        terms = load_facility_terms(session, firm.name)
        old, new = (rv.firm_figures(cases, c, terms, **sim) for c in (before, after))
        bases = [rv.borrowing_base(cases, c, terms)[0] for c in stages]
        steps = [
            StepEffect(step, b.total_present_value - a.total_present_value, b.borrowing_base - a.borrowing_base)
            for step, a, b in zip(rv.STEPS, bases, bases[1:])
        ]
        rises = new.borrowing_base > old.borrowing_base
        safe_base = rv.borrowing_base(cases, safe, terms)[0].borrowing_base
        changes = new.covenant_level != old.covenant_level
        if rises:
            warnings.append(ReviewWarning("borrowing_base_rises", f"{firm.name}: borrowing base rises from "
                                    f"{_money(old.borrowing_base)} to {_money(new.borrowing_base)}."))
        if changes:
            warnings.append(ReviewWarning("covenant_changes", f"{firm.name}: covenant status changes from "
                                    f"{old.covenant_level} to {new.covenant_level}."))
        firms.append(FirmReview(
            firm_id=firm.id, name=firm.name, outstanding=terms.outstanding, before=old, after=new,
            steps=steps, half_tail_borrowing_base=rv.borrowing_base(cases, half, terms)[0].borrowing_base,
            safe_borrowing_base=safe_base, watch=terms.outstanding > safe_base,
            borrowing_base_rises=rises, covenant_changes=changes,
        ))

    return ProposalReview(
        version_id=version.id, status=version.status, based_on=version.based_on, in_force=in_force_id,
        out_of_date=version.based_on != in_force_id,
        reason_required=any(f.borrowing_base_rises for f in firms),
        cells=cells, firms=firms, warnings=warnings,
    )


def review_text(r: ProposalReview) -> str:
    """The review as plain text, for the command line."""
    lines = [f"Version {r.version_id} ({r.status}) compared with version {r.based_on}. In force: {r.in_force}.", ""]
    lines.append(f"{'cell':30}{'recovery':>18}{'median years':>16}{'ends in 12 months':>22}")
    for c in r.cells:
        if c.timing_changed or c.recovery_changed:
            lines.append(f"{c.case_type + ' ' + c.stage:30}{c.recovery_before:>8.1%} -> {c.recovery_after:<6.1%}"
                         f"{c.median_years_before:>7.2f} -> {c.median_years_after:<6.2f}"
                         f"{c.ended_12_before:>11.1%} -> {c.ended_12_after:.1%}")
    for f in r.firms:
        lines += ["", f"{f.name} (loan {_money(f.outstanding)})"]
        for label, attr in (("present value", "present_value"), ("borrowing base", "borrowing_base"),
                            ("available credit", "available_credit")):
            a, b = getattr(f.before, attr), getattr(f.after, attr)
            lines.append(f"  {label:18}{_money(a):>14} -> {_money(b):>14}  ({b - a:+,.0f})")
        lines.append(f"  {'coverage ratio':18}{f.before.coverage_ratio!s:>14} -> {f.after.coverage_ratio!s:>14}")
        lines.append(f"  {'covenant status':18}{f.before.covenant_level:>14} -> {f.after.covenant_level:>14}")
        if f.before.breach_probability is not None:
            lines.append(f"  {'breach chance':18}{f.before.breach_probability:>14.2%} -> {f.after.breach_probability:>14.2%}")
        for s in f.steps:
            lines.append(f"    from {s.step:12} present value {s.present_value:+14,.0f}   borrowing base {s.borrowing_base:+12,.0f}")
        lines.append(f"  borrowing base with every assumed tail at half speed: {_money(f.half_tail_borrowing_base)}")
        watch = "  (the loan is above it: watch)" if f.watch else ""
        lines.append(f"  safe borrowing base under this version: {_money(f.safe_borrowing_base)}{watch}")
    lines += ["", "Warnings:" if r.warnings else "No warnings."]
    lines += [f"  - {w.message}" for w in r.warnings]
    if r.reason_required:
        lines.append("Approving needs a written reason: a borrowing base rises.")
    return "\n".join(lines)
