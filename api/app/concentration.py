"""Concentration endpoint: where a portfolio's value sits."""
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from app.deps import SessionDep, get_firm_or_404
from app.services import load_case_inputs
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

router = APIRouter(prefix="/firms/{firm_id}", tags=["analytics"])

MODEL = LookupTransitionModel()
ZERO = Decimal("0")
TOP_N = 5


class GroupShare(BaseModel):
    name: str
    case_count: int
    present_value: Decimal
    share: float  # fraction of the firm's total present value, 0 to 1


class TopCase(BaseModel):
    rank: int
    case_type: str
    stage: str
    jurisdiction: str
    present_value: Decimal
    share: float


class ConcentrationOut(BaseModel):
    firm_id: int
    total_present_value: Decimal
    by_jurisdiction: list[GroupShare]
    by_case_type: list[GroupShare]
    top_cases: list[TopCase]


def _share(value: Decimal, total: Decimal) -> float:
    return float(value / total) if total > 0 else 0.0


def _group(rows, key, total: Decimal) -> list[GroupShare]:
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
        )
        for name, (count, value) in buckets.items()
    ]
    # Largest first; ties broken by name so the order is always the same.
    return sorted(groups, key=lambda g: (-g.present_value, g.name))


@router.get("/concentration", response_model=ConcentrationOut)
def get_concentration(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, MODEL)
    total = result.total_present_value
    rows = list(zip(cases, result.case_valuations))

    largest = sorted(rows, key=lambda r: r[1].present_value, reverse=True)[:TOP_N]
    return ConcentrationOut(
        firm_id=firm.id,
        total_present_value=total,
        by_jurisdiction=_group(rows, lambda c: c.jurisdiction, total),
        by_case_type=_group(rows, lambda c: c.case_type, total),
        top_cases=[
            TopCase(
                rank=i,
                case_type=case.case_type,
                stage=case.stage,
                jurisdiction=case.jurisdiction,
                present_value=valuation.present_value,
                share=_share(valuation.present_value, total),
            )
            for i, (case, valuation) in enumerate(largest, start=1)
        ],
    )