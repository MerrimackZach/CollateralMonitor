"""GET /audit: the audit log, for the admin only (docs/security_plan.md, step 3)."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app import audit
from app.auth import require_admin
from app.deps import SessionDep

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditOut(BaseModel):
    at: datetime
    email: str
    action: str
    outcome: str
    firm_id: int | None
    detail: str


@router.get("", response_model=list[AuditOut], dependencies=[Depends(require_admin)])
def audit_log(session: SessionDep, firm_id: int | None = None, user: str | None = None,
              limit: int = Query(100, ge=1, le=1000)):
    """Newest first. Filter by firm_id or by the user's email."""
    return [AuditOut(at=e.at, email=e.email, action=e.action, outcome=e.outcome, firm_id=e.firm_id, detail=e.detail)
            for e in audit.entries(session, firm_id=firm_id, email=user, limit=limit)]
