"""Shared pieces used by more than one router."""
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Firm


def get_session():
    """Give each request its own database session, and close it afterward."""
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_firm_or_404(session: Session, firm_id: int) -> Firm:
    firm = session.get(Firm, firm_id)
    if firm is None:
        raise HTTPException(status_code=404, detail=f"Firm {firm_id} not found")
    return firm