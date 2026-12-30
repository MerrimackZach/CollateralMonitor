"""Delete everything held for one firm (docs/security_plan.md, step 3): for when a tester asks for their data
to be removed. Run from api/, as the admin.

    python -m app.firm_purge 12          # shows what would go, deletes nothing
    python -m app.firm_purge 12 --yes    # deletes it, and records the purge in the audit log

The firm's cases, their saved valuations, its credit facility with its advance rates and limits, and the firm
itself go, in one transaction: all of it or none. The synthetic demo firms can't be purged. The audit log keeps
its entries (who, when and which firm id, never the data), as a record that the deletion happened.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import audit
from app.models import AdvanceRate, Case, CaseDate, ConcentrationLimit, Facility, Firm, Valuation


class PurgeError(Exception):
    pass


@dataclass(frozen=True)
class PurgeCounts:
    firm: str
    cases: int
    valuations: int
    facilities: int


def counts(session: Session, firm_id: int) -> PurgeCounts:
    firm = session.get(Firm, firm_id)
    if firm is None:
        raise PurgeError(f"No firm {firm_id}")
    if firm.demo:
        raise PurgeError(f"{firm.name} is a synthetic demo firm; demo firms can't be purged")
    case_ids = select(Case.id).where(Case.firm_id == firm_id)
    return PurgeCounts(
        firm=firm.name,
        cases=session.scalar(select(func.count()).select_from(Case).where(Case.firm_id == firm_id)) or 0,
        valuations=session.scalar(select(func.count()).select_from(Valuation).where(Valuation.case_id.in_(case_ids))) or 0,
        facilities=session.scalar(select(func.count()).select_from(Facility).where(Facility.firm_id == firm_id)) or 0,
    )


def purge_firm(session: Session, firm_id: int) -> PurgeCounts:
    """Delete the firm and everything under it, children first. The caller commits."""
    found = counts(session, firm_id)
    case_ids = select(Case.id).where(Case.firm_id == firm_id)
    facility_ids = select(Facility.id).where(Facility.firm_id == firm_id)
    session.execute(delete(Valuation).where(Valuation.case_id.in_(case_ids)))
    session.execute(delete(CaseDate).where(CaseDate.case_id.in_(case_ids)))
    session.execute(delete(Case).where(Case.firm_id == firm_id))
    session.execute(delete(AdvanceRate).where(AdvanceRate.facility_id.in_(facility_ids)))
    session.execute(delete(ConcentrationLimit).where(ConcentrationLimit.facility_id.in_(facility_ids)))
    session.execute(delete(Facility).where(Facility.firm_id == firm_id))
    session.execute(delete(Firm).where(Firm.id == firm_id))
    session.flush()
    return found


def main(argv: list[str] | None = None) -> int:
    from app.database import SessionLocal

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("firm_id", type=int)
    parser.add_argument("--yes", action="store_true", help="really delete (without it, only show what would go)")
    args = parser.parse_args(argv)
    with SessionLocal() as session:
        try:
            found = counts(session, args.firm_id)
        except PurgeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        summary = (f"{found.firm} (firm {args.firm_id}): {found.cases} cases, {found.valuations} saved valuations, "
                   f"{found.facilities} credit facility")
        if not args.yes:
            print(f"Would delete {summary}. Run again with --yes to delete it.")
            return 0
        purge_firm(session, args.firm_id)
        session.commit()
    audit.record("admin (command line)", "purge", "done", firm_id=args.firm_id,
                 detail=f"{found.cases} cases, {found.valuations} valuations, {found.facilities} facility")
    print(f"Deleted {summary}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
