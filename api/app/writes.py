"""Write endpoints: create and delete portfolios, update facilities."""
from decimal import Decimal

from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser
from app.deps import SessionDep, get_firm_or_404
from app.models import AdvanceRate, Case, ConcentrationLimit, Facility, Firm
from app.schemas import FacilityOut, FirmDetail
from app.seed import ADVANCE_RATES, ensure_limits
from app.write_schemas import FacilityUpdate, FirmCreate

router = APIRouter(tags=["write"])


@router.post("/firms", response_model=FirmDetail, status_code=201)
def create_firm(body: FirmCreate, session: SessionDep, user: CurrentUser):
    firm = Firm(name=body.name, state=body.state, owner_id=user.id)  # the person who enters it owns it
    session.add(firm)
    try:
        # The database enforces unique names, so two simultaneous requests
        # cannot both succeed.
        session.flush()  # assigns firm.id
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail=f"A firm named {body.name!r} already exists"
        ) from None

    facility = Facility(
        firm_id=firm.id,
        commitment_amount=body.commitment_amount,
        outstanding_balance=body.outstanding_balance,
    )
    session.add(facility)
    session.flush()  # assigns facility.id

    for case_type, rate in ADVANCE_RATES.items():
        session.add(
            AdvanceRate(
                facility_id=facility.id,
                case_type=case_type,
                advance_rate=Decimal(rate),
            )
        )
    ensure_limits(session, facility.id)

    session.commit()  # saves the firm, facility, rates and limits together
    session.refresh(facility)
    return FirmDetail(
        id=firm.id,
        name=firm.name,
        state=firm.state,
        demo=firm.demo,
        case_count=0,
        facility=FacilityOut.model_validate(facility),
    )


@router.patch("/firms/{firm_id}/facility", response_model=FacilityOut)
def update_facility(firm_id: int, body: FacilityUpdate, session: SessionDep):
    get_firm_or_404(session, firm_id)
    facility = session.scalar(select(Facility).where(Facility.firm_id == firm_id))
    if facility is None:
        raise HTTPException(status_code=409, detail=f"Firm {firm_id} has no facility")

    changes = body.model_dump(exclude_unset=True)  # only what the caller sent
    commitment = changes.get("commitment_amount", facility.commitment_amount)
    outstanding = changes.get("outstanding_balance", facility.outstanding_balance)
    if outstanding > commitment:
        raise HTTPException(
            status_code=422,
            detail="outstanding_balance cannot exceed commitment_amount",
        )

    for field, value in changes.items():
        setattr(facility, field, value)
    session.commit()
    session.refresh(facility)
    return facility


@router.delete("/firms/{firm_id}", status_code=204)
def delete_firm(firm_id: int, session: SessionDep):
    get_firm_or_404(session, firm_id)
    case_count = session.scalar(
        select(func.count()).select_from(Case).where(Case.firm_id == firm_id)
    )
    if case_count:
        raise HTTPException(
            status_code=409,
            detail=f"Firm {firm_id} still has {case_count} cases; remove them first",
        )

    facility = session.scalar(select(Facility).where(Facility.firm_id == firm_id))
    if facility is not None:
        session.execute(
            delete(AdvanceRate).where(AdvanceRate.facility_id == facility.id)
        )
        session.execute(
            delete(ConcentrationLimit).where(
                ConcentrationLimit.facility_id == facility.id
            )
        )
        session.delete(facility)
        session.flush()
    session.delete(session.get(Firm, firm_id))
    session.commit()