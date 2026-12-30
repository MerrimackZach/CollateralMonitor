"""Key dates per case: trials, mediations, settlement conferences, hearings and deadlines (docs/key_dates.md).

Each date gets a status against the as-of date (app/services.as_of):
- past: the date has gone by, so the case probably needs updating (did it settle, did its stage change?)
- soon: within SOON_DAYS
- later: further out

And each carries its case's share of the firm's present value, under the assumptions in force. A case worth
HIGH_IMPACT_SHARE or more is high impact: a trial on it is a single day that can move the whole loan.

Endpoints, all checked by app/auth.check_firm_access like every other firm address:
    GET    /firms/{firm_id}/key-dates
    POST   /firms/{firm_id}/cases/{case_id}/key-dates
    DELETE /firms/{firm_id}/key-dates/{date_id}

Sample dates for the demo firms, relative to today (adds nothing to a firm that already has dates):
    docker compose exec api python -m app.key_dates demo
"""
from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assumptions import current_model
from app.auth import CurrentUser
from app.case_import import LOOKS_LIKE
from app.deps import SessionDep, get_firm_or_404
from app.models import Case, CaseDate, Firm
from app.services import as_of, case_ids, load_case_inputs
from engine.valuation import value_portfolio

KINDS = {
    "trial": "Trial",
    "mediation": "Mediation",
    "settlement_conference": "Settlement conference",
    "hearing": "Hearing",
    "deadline": "Deadline",
    "other": "Other",
}
SOON_DAYS = 30
HIGH_IMPACT_SHARE = 0.05  # a case worth 5% or more of the firm's present value
PAST_LIMIT = timedelta(days=2 * 365)  # how far back a date may be entered
FUTURE_LIMIT = timedelta(days=10 * 365)  # and how far ahead

Status = Literal["past", "soon", "later"]


class KeyDateIn(BaseModel):
    kind: str = Field(description=", ".join(KINDS))
    event_date: date
    note: str = Field("", max_length=200)


class KeyDateOut(BaseModel):
    id: int
    case_id: int
    reference: str | None  # the firm's own code for the case, if it gave one
    case_type: str
    stage: str
    kind: str
    kind_label: str
    event_date: date
    note: str | None
    days_away: int  # negative once the date has passed
    status: Status
    share_of_value: float  # the case's share of the firm's present value
    high_impact: bool


class KeyDatesOut(BaseModel):
    firm_id: int
    as_of: date
    soon_days: int
    high_impact_share: float
    past: int
    soon: int
    later: int
    high_impact_soon: int  # high-impact cases with a date in the next SOON_DAYS
    dates: list[KeyDateOut]


class KeyDateError(ValueError):
    pass


def status_of(event_date: date, today: date) -> Status:
    days = (event_date - today).days
    if days < 0:
        return "past"
    return "soon" if days <= SOON_DAYS else "later"


def check_date(kind: str, event_date: date, note: str, today: date) -> str | None:
    """The cleaned note, or KeyDateError. The note is never echoed back in an error."""
    if kind not in KINDS:
        raise KeyDateError(f"Kind must be one of: {', '.join(KINDS)}")
    if event_date < today - PAST_LIMIT or event_date > today + FUTURE_LIMIT:
        raise KeyDateError("The date must be within 2 years before and 10 years after today")
    text = (note or "").strip()
    for pattern, what in LOOKS_LIKE:
        if pattern.search(text):
            raise KeyDateError(f"The note looks like it holds {what}. Remove it: the app needs no identifying details")
    return text or None


def value_shares(session: Session, firm: Firm) -> dict[int, float]:
    """Each case's share of the firm's present value, under the assumptions in force."""
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, current_model(session))
    total = result.total_present_value
    ids = case_ids(session, firm.name)  # the same order as load_case_inputs
    return {cid: (float(v.present_value / total) if total > 0 else 0.0)
            for cid, v in zip(ids, result.case_valuations)}


def firm_dates(session: Session, firm: Firm, today: date | None = None) -> KeyDatesOut:
    today = today or as_of()
    shares = value_shares(session, firm)
    rows = session.execute(
        select(CaseDate, Case).join(Case, CaseDate.case_id == Case.id)
        .where(Case.firm_id == firm.id).order_by(CaseDate.event_date, CaseDate.id)
    ).all()
    dates = [_out(d, c, today, shares.get(c.id, 0.0)) for d, c in rows]
    return KeyDatesOut(
        firm_id=firm.id, as_of=today, soon_days=SOON_DAYS, high_impact_share=HIGH_IMPACT_SHARE,
        past=sum(d.status == "past" for d in dates),
        soon=sum(d.status == "soon" for d in dates),
        later=sum(d.status == "later" for d in dates),
        high_impact_soon=len({d.case_id for d in dates if d.status == "soon" and d.high_impact}),
        dates=dates,
    )


def _out(d: CaseDate, c: Case, today: date, share: float) -> KeyDateOut:
    return KeyDateOut(
        id=d.id, case_id=c.id, reference=c.reference, case_type=c.case_type, stage=c.stage, kind=d.kind,
        kind_label=KINDS.get(d.kind, d.kind), event_date=d.event_date, note=d.note,
        days_away=(d.event_date - today).days, status=status_of(d.event_date, today),
        share_of_value=share, high_impact=share >= HIGH_IMPACT_SHARE,
    )


def add_date(session: Session, case: Case, kind: str, event_date: date, note: str, created_by: str) -> CaseDate:
    entry = CaseDate(case_id=case.id, kind=kind, event_date=event_date,
                     note=check_date(kind, event_date, note, as_of()),
                     created_by=created_by, created_at=datetime.now(UTC))
    session.add(entry)
    session.flush()
    return entry


# ---------- the endpoints ----------

router = APIRouter(tags=["key dates"])


@router.get("/firms/{firm_id}/key-dates", response_model=KeyDatesOut)
def list_key_dates(firm_id: int, session: SessionDep):
    return firm_dates(session, get_firm_or_404(session, firm_id))


@router.post("/firms/{firm_id}/cases/{case_id}/key-dates", response_model=KeyDateOut, status_code=201)
def create_key_date(firm_id: int, case_id: int, body: KeyDateIn, session: SessionDep, user: CurrentUser):
    firm = get_firm_or_404(session, firm_id)
    case = session.get(Case, case_id)
    if case is None or case.firm_id != firm.id:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found in this firm")
    try:
        entry = add_date(session, case, body.kind, body.event_date, body.note, user.email)
    except KeyDateError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    session.commit()
    today = as_of()
    return _out(entry, case, today, value_shares(session, firm).get(case.id, 0.0))


@router.delete("/firms/{firm_id}/key-dates/{date_id}", status_code=204)
def delete_key_date(firm_id: int, date_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    entry = session.get(CaseDate, date_id)
    if entry is None or session.get(Case, entry.case_id).firm_id != firm.id:
        raise HTTPException(status_code=404, detail=f"Key date {date_id} not found in this firm")
    session.delete(entry)
    session.commit()
    return Response(status_code=204)


# ---------- sample dates for the demo firms ----------

# (kind, days from today, which case by present value: 0 = the largest, note)
DEMO_PLAN = (
    ("trial", 12, 0, "Jury trial set; largest case in the book"),
    ("mediation", 24, 1, "Court-ordered mediation"),
    ("settlement_conference", 45, 2, "Settlement conference before the magistrate judge"),
    ("hearing", 70, 3, "Hearing on summary judgment"),
    ("deadline", 120, 4, "Expert reports due"),
    ("hearing", -9, 5, "Hearing has passed: update the case's stage"),
)


def seed_demo(session: Session, today: date | None = None) -> dict[str, int]:
    """Add sample dates to each demo firm that has none. Returns how many were added per firm."""
    today = today or as_of()
    added: dict[str, int] = {}
    for firm in session.scalars(select(Firm).where(Firm.owner_id.is_(None)).order_by(Firm.name)):
        existing = session.scalar(
            select(func.count()).select_from(CaseDate).join(Case, CaseDate.case_id == Case.id)
            .where(Case.firm_id == firm.id))
        if existing:
            added[firm.name] = 0
            continue
        shares = value_shares(session, firm)
        largest = sorted(shares, key=lambda cid: (-shares[cid], cid))
        count = 0
        for kind, days, rank, note in DEMO_PLAN:
            if rank < len(largest):
                session.add(CaseDate(case_id=largest[rank], kind=kind, event_date=today + timedelta(days=days),
                                     note=note, created_by="demo data", created_at=datetime.now(UTC)))
                count += 1
        added[firm.name] = count
    session.flush()
    return added


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.key_dates")
    parser.add_argument("command", choices=["demo"], help="add sample dates to the demo firms")
    parser.parse_args(argv)
    from app.database import SessionLocal

    with SessionLocal() as session:
        added = seed_demo(session)
        session.commit()
    for name, count in added.items():
        print(f"{name}: {count} dates added" if count else f"{name}: already has dates, left alone")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
