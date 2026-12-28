"""Glue between the database and the engine."""
import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AdvanceRate, ConcentrationLimit, Facility, Firm, MdlAssessment
from engine.inputs import CaseInput


@dataclass(frozen=True)
class FacilityTerms:
    commitment: Decimal
    outstanding: Decimal
    min_coverage_ratio: Decimal
    advance_rates: dict[str, Decimal]
    concentration_limits: dict[str, Decimal]


def _get_firm(session: Session, firm_name: str) -> Firm:
    firm = session.scalar(select(Firm).where(Firm.name == firm_name))
    if firm is None:
        raise ValueError(f"No firm named {firm_name!r}")
    return firm


def as_of() -> date:
    """The date the figures are worked out on: today, or MONITOR_AS_OF (YYYY-MM-DD) if set.

    Maturity makes value depend on the date (docs/borrowing_base_plan.md, rule 2); the tests
    fix it so their figures don't change from one day to the next.
    """
    fixed = os.getenv("MONITOR_AS_OF")
    return date.fromisoformat(fixed) if fixed else date.today()


def months_until(maturity: date | None, today: date) -> float | None:
    """Months from today to maturity (0 once it has passed), or None with no maturity date."""
    if maturity is None:
        return None
    return max((maturity - today).days, 0) / DAYS_PER_MONTH


DAYS_PER_MONTH = 365.25 / 12


# The common-benefit share for an MDL case whose MDL has no row in mdl_assessments, as a share
# of the fee (docs/borrowing_base_plan.md, rule 1): an 8% assessment on a 40% contingency fee.
COMMON_BENEFIT_DEFAULT = Decimal("0.20")


def load_case_inputs(session: Session, firm_name: str) -> list[CaseInput]:
    """Load a firm's cases as engine inputs. The engine never sees database objects."""
    firm = _get_firm(session, firm_name)
    assessed = {a.docket: a.common_benefit_share for a in session.scalars(select(MdlAssessment))}
    facility = session.scalar(select(Facility).where(Facility.firm_id == firm.id))
    to_maturity = months_until(facility.maturity_date if facility else None, as_of())
    return [
        CaseInput(
            case_type=c.case_type,
            stage=c.stage,
            filed_date=c.filed_date,
            projected_fee=c.projected_fee,
            jurisdiction=c.jurisdiction,
            mdl_docket=c.mdl_docket,
            fee_share=c.fee_share,
            common_benefit_share=(assessed.get(c.mdl_docket, COMMON_BENEFIT_DEFAULT)
                                  if c.mdl_docket else Decimal(0)),
            months_to_maturity=to_maturity,
        )
        for c in sorted(firm.cases, key=lambda c: c.id)
    ]


def case_ids(session: Session, firm_name: str) -> list[int]:
    """The firm's case ids, in the same order as load_case_inputs (by id)."""
    return sorted(c.id for c in _get_firm(session, firm_name).cases)


def prospective_case(session: Session, firm_name: str, *, case_type: str, stage: str, filed_date: date,
                     projected_fee: Decimal, jurisdiction: str, mdl_docket: str | None = None,
                     fee_share: Decimal = Decimal(1)) -> CaseInput:
    """A case the firm doesn't hold yet, as an engine input, on the same terms as its own cases:
    the MDL's common-benefit share and the firm's loan maturity. Nothing is saved."""
    firm = _get_firm(session, firm_name)
    assessment = session.scalar(select(MdlAssessment).where(MdlAssessment.docket == mdl_docket)) if mdl_docket else None
    facility = session.scalar(select(Facility).where(Facility.firm_id == firm.id))
    return CaseInput(
        case_type=case_type, stage=stage, filed_date=filed_date, projected_fee=projected_fee,
        jurisdiction=jurisdiction, mdl_docket=mdl_docket, fee_share=fee_share,
        common_benefit_share=(assessment.common_benefit_share if assessment else COMMON_BENEFIT_DEFAULT)
        if mdl_docket else Decimal(0),
        months_to_maturity=months_until(facility.maturity_date if facility else None, as_of()),
    )


def load_facility_terms(session: Session, firm_name: str) -> FacilityTerms:
    """Load a firm's credit terms. Assumes one facility per firm for now."""
    firm = _get_firm(session, firm_name)
    facility = session.scalar(select(Facility).where(Facility.firm_id == firm.id))
    if facility is None:
        raise ValueError(f"{firm_name!r} has no facility")

    rates = session.scalars(
        select(AdvanceRate).where(AdvanceRate.facility_id == facility.id)
    ).all()
    limits = session.scalars(
        select(ConcentrationLimit).where(ConcentrationLimit.facility_id == facility.id)
    ).all()

    return FacilityTerms(
        commitment=facility.commitment_amount,
        outstanding=facility.outstanding_balance,
        min_coverage_ratio=facility.min_coverage_ratio,
        advance_rates={r.case_type: r.advance_rate for r in rates},
        concentration_limits={lim.category: lim.max_share for lim in limits},
    )
