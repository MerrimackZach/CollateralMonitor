"""Aging endpoint: how long cases have been open, split by stage."""
from datetime import date
from decimal import Decimal
from typing import get_args

from fastapi import APIRouter
from pydantic import BaseModel

from app.assumptions import current_model
from app.deps import SessionDep, get_firm_or_404
from app.services import case_ids, load_case_inputs
from app.write_schemas import Stage
from engine.valuation import value_portfolio

router = APIRouter(prefix="/firms/{firm_id}", tags=["analytics"])

STAGES = get_args(Stage)  # filed, discovery, settlement_talks
OLDEST_N = 5
DAYS_PER_YEAR = 365.25

# (label, from years inclusive, to years exclusive; None means no upper limit)
BUCKETS: list[tuple[str, float, float | None]] = [
    ("Under 1 year", 0, 1),
    ("1 to 2 years", 1, 2),
    ("2 to 3 years", 2, 3),
    ("3 to 5 years", 3, 5),
    ("5+ years", 5, None),
]


class AgingBucket(BaseModel):
    label: str
    min_years: float
    max_years: float | None
    case_count: int
    present_value: Decimal
    by_stage: dict[str, int]  # case count per stage, every stage present


class OldCase(BaseModel):
    rank: int
    case_id: int  # for the Explain button
    case_type: str
    stage: str
    jurisdiction: str
    filed_date: date
    age_years: float
    present_value: Decimal
    projected_fee: Decimal  # for the Compare button
    mdl_docket: str | None


class AgingOut(BaseModel):
    firm_id: int
    as_of: date
    case_count: int
    buckets: list[AgingBucket]
    oldest_cases: list[OldCase]


def _age_days(filed: date, as_of: date) -> int:
    return max((as_of - filed).days, 0)  # a case filed after as_of counts as new


def _bucket_index(age_years: float) -> int:
    for i, (_, low, high) in enumerate(BUCKETS):
        if age_years >= low and (high is None or age_years < high):
            return i
    return len(BUCKETS) - 1


@router.get("/aging", response_model=AgingOut)
def get_aging(firm_id: int, session: SessionDep, as_of: date | None = None):
    firm = get_firm_or_404(session, firm_id)
    as_of = as_of or date.today()
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, current_model(session))  # the version in force

    rows = [
        (case, valuation, _age_days(case.filed_date, as_of), case_id)
        for case, valuation, case_id in zip(cases, result.case_valuations, case_ids(session, firm.name))
    ]

    counts = [0] * len(BUCKETS)
    values = [Decimal("0")] * len(BUCKETS)
    stage_counts = [{stage: 0 for stage in STAGES} for _ in BUCKETS]
    for case, valuation, days, _ in rows:
        i = _bucket_index(days / DAYS_PER_YEAR)
        counts[i] += 1
        values[i] += valuation.present_value
        stage_counts[i][case.stage] += 1

    # Oldest first; ties keep their original order so the result is stable.
    ordered = sorted(enumerate(rows), key=lambda t: (-t[1][2], t[0]))
    oldest = [row for _, row in ordered[:OLDEST_N]]

    return AgingOut(
        firm_id=firm.id,
        as_of=as_of,
        case_count=len(cases),
        buckets=[
            AgingBucket(
                label=label,
                min_years=low,
                max_years=high,
                case_count=counts[i],
                present_value=values[i],
                by_stage=stage_counts[i],
            )
            for i, (label, low, high) in enumerate(BUCKETS)
        ],
        oldest_cases=[
            OldCase(
                rank=rank,
                case_id=case_id,
                case_type=case.case_type,
                stage=case.stage,
                jurisdiction=case.jurisdiction,
                filed_date=case.filed_date,
                age_years=round(days / DAYS_PER_YEAR, 2),
                present_value=valuation.present_value,
                projected_fee=case.projected_fee,
                mdl_docket=case.mdl_docket,
            )
            for rank, (case, valuation, days, case_id) in enumerate(oldest, start=1)
        ],
    )