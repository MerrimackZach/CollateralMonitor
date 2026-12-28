"""Concentration endpoint: where a portfolio's value sits, against the firm's caps."""
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.assumptions import current_model
from app.deps import SessionDep, get_firm_or_404
from app.services import case_ids, load_case_inputs, load_facility_terms
from engine.borrowing_base import PER_JURISDICTION, PER_MDL, SINGLE_CASE
from engine.valuation import value_portfolio

router = APIRouter(prefix="/firms/{firm_id}", tags=["analytics"])

ZERO = Decimal("0")
TOP_N = 5


class GroupShare(BaseModel):
    name: str
    case_count: int
    present_value: Decimal
    share: float  # fraction of the firm's total present value, 0 to 1
    cap: float | None  # the facility's limit for this group; None when it has none
    over_cap: bool


class TopCase(BaseModel):
    rank: int
    case_id: int  # for the Explain button
    case_type: str
    stage: str
    jurisdiction: str
    filed_date: date  # with projected_fee and mdl_docket, for the Compare button
    projected_fee: Decimal
    mdl_docket: str | None
    present_value: Decimal
    share: float
    over_cap: bool  # above the single-case cap


class LimitsOut(BaseModel):
    """The concentration limits stored for the firm's facility, as fractions."""

    single_case: float | None
    per_jurisdiction: float | None
    per_mdl: float | None
    by_case_type: dict[str, float]


class ConcentrationOut(BaseModel):
    firm_id: int
    total_present_value: Decimal
    limits: LimitsOut | None  # None when the firm has no facility
    by_jurisdiction: list[GroupShare]
    by_mdl: list[GroupShare]  # cases in an MDL only
    by_case_type: list[GroupShare]
    top_cases: list[TopCase]


def _share(value: Decimal, total: Decimal) -> float:
    return float(value / total) if total > 0 else 0.0


def _load_limits(session: Session, firm_name: str) -> dict[str, Decimal] | None:
    """The facility's limits, or None when the firm has no facility."""
    try:
        return load_facility_terms(session, firm_name).concentration_limits
    except ValueError:
        return None


def _over(value: Decimal, cap: Decimal | None, total: Decimal) -> bool:
    """True when value is more than cap x total. Exactly at the cap is fine."""
    return cap is not None and value > cap * total


def _float(cap: Decimal | None) -> float | None:
    return float(cap) if cap is not None else None


def _group(
    rows, key, total: Decimal, cap_for: Callable[[str], Decimal | None]
) -> list[GroupShare]:
    buckets: dict[str, list] = {}
    for case, valuation in rows:
        bucket = buckets.setdefault(key(case), [0, ZERO])
        bucket[0] += 1
        bucket[1] += valuation.present_value
    groups = [
        GroupShare(
            name=name,
            case_count=count,
            present_value=value,
            share=_share(value, total),
            cap=_float(cap_for(name)),
            over_cap=_over(value, cap_for(name), total),
        )
        for name, (count, value) in buckets.items()
    ]
    # Largest first; ties broken by name so the order is always the same.
    return sorted(groups, key=lambda g: (-g.present_value, g.name))


@router.get("/concentration", response_model=ConcentrationOut)
def get_concentration(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, current_model(session))  # the version in force
    total = result.total_present_value
    rows = list(zip(cases, result.case_valuations))
    ids = dict(zip(map(id, cases), case_ids(session, firm.name)))  # each case input -> its database id

    stored = _load_limits(session, firm.name)
    limits = stored or {}  # no facility: no caps to compare against
    single_cap = limits.get(SINGLE_CASE)
    jurisdiction_cap = limits.get(PER_JURISDICTION)
    mdl_cap = limits.get(PER_MDL)
    # Every other stored category is a case type (the borrowing base reads them
    # the same way).
    type_caps = {
        name: cap
        for name, cap in limits.items()
        if name not in (SINGLE_CASE, PER_JURISDICTION, PER_MDL)
    }

    largest = sorted(rows, key=lambda r: r[1].present_value, reverse=True)[:TOP_N]
    return ConcentrationOut(
        firm_id=firm.id,
        total_present_value=total,
        limits=(
            LimitsOut(
                single_case=_float(single_cap),
                per_jurisdiction=_float(jurisdiction_cap),
                per_mdl=_float(mdl_cap),
                by_case_type={
                    name: float(cap) for name, cap in sorted(type_caps.items())
                },
            )
            if stored is not None
            else None
        ),
        by_jurisdiction=_group(
            rows, lambda c: c.jurisdiction, total, lambda name: jurisdiction_cap
        ),
        by_mdl=_group(
            [(c, v) for c, v in rows if c.mdl_docket], lambda c: c.mdl_docket, total, lambda name: mdl_cap
        ),
        by_case_type=_group(rows, lambda c: c.case_type, total, type_caps.get),
        top_cases=[
            TopCase(
                rank=i,
                case_id=ids[id(case)],
                case_type=case.case_type,
                stage=case.stage,
                jurisdiction=case.jurisdiction,
                filed_date=case.filed_date,
                projected_fee=case.projected_fee,
                mdl_docket=case.mdl_docket,
                present_value=valuation.present_value,
                share=_share(valuation.present_value, total),
                over_cap=_over(valuation.present_value, single_cap, total),
            )
            for i, (case, valuation) in enumerate(largest, start=1)
        ],
    )