"""The audit log (docs/security_plan.md, step 3): who viewed or changed which firm, and when.

What is recorded: every request that names a firm (read or change, allowed or denied), every sign-in (success or
failure, never the password), and every firm purge. Each entry is written on its own short connection and
committed at once, so it is kept even when the request itself fails or changes nothing.

    python -m app.audit                       # the latest 50 entries
    python -m app.audit --firm 4 --limit 200  # one firm's history
    python -m app.audit --user tester@firm.com
"""
from __future__ import annotations

import argparse
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AuditEvent

log = logging.getLogger(__name__)


def record(email: str, action: str, outcome: str, *, user_id: int | None = None, firm_id: int | None = None,
           detail: str = "") -> None:
    """Write one entry now. A failure to write is logged, never raised: the log must not break the app."""
    try:
        with SessionLocal() as db:
            db.add(AuditEvent(user_id=user_id, email=email[:254], action=action, firm_id=firm_id, outcome=outcome,
                              detail=detail[:300]))
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("could not write the audit log")


def entries(session: Session, *, firm_id: int | None = None, email: str | None = None,
            limit: int = 50) -> list[AuditEvent]:
    """Newest first."""
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if firm_id is not None:
        query = query.where(AuditEvent.firm_id == firm_id)
    if email is not None:
        query = query.where(AuditEvent.email == email.strip().lower())
    return list(session.scalars(query))


def line(e: AuditEvent) -> str:
    firm = f"firm {e.firm_id}" if e.firm_id is not None else "-"
    return f"{e.at:%Y-%m-%d %H:%M:%S}  {e.email:32} {e.action:8} {e.outcome:8} {firm:10} {e.detail}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--firm", type=int)
    parser.add_argument("--user")
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        rows = entries(db, firm_id=args.firm, email=args.user, limit=args.limit)
    print("\n".join(line(e) for e in rows) or "No entries")


if __name__ == "__main__":
    main()
