"""Assumption versions in the database (recalibration step 5, docs/recalibration_plan.md).

Rules:
- The version in force is the most recently approved one. Version 1 is today's assumptions.
- A new version starts as "proposed" and records the version in force at the time (based_on).
- One proposal waits at a time: decide it before making another.
- A decided version never changes.

Approving and rejecting come with the before-and-after view (step 5b).

From the repository root, with the containers running:

    docker compose exec api python -m app.assumptions list
    docker compose exec api python -m app.assumptions propose /validation/output/recalibration_proposal.json
"""
from __future__ import annotations

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AssumptionVersion
from engine.assumptions import cells_from_json, model_from_cells
from engine.transition import TransitionModel


def in_force(session: Session) -> AssumptionVersion:
    """The most recently approved version."""
    version = session.scalar(
        select(AssumptionVersion)
        .where(AssumptionVersion.status == "approved")
        .order_by(AssumptionVersion.decided_at.desc(), AssumptionVersion.id.desc())
    )
    if version is None:
        raise LookupError("No approved assumption version: run the migrations (alembic upgrade head)")
    return version


def model_for(version: AssumptionVersion) -> TransitionModel:
    """The TransitionModel a stored version describes."""
    return model_from_cells(cells_from_json(version.cells))


def pending(session: Session) -> AssumptionVersion | None:
    return session.scalar(select(AssumptionVersion).where(AssumptionVersion.status == "proposed"))


def propose(session: Session, proposal: dict) -> AssumptionVersion:
    """Store a proposal (validation/recalibration_proposal.py's output) as a new proposed version."""
    waiting = pending(session)
    if waiting is not None:
        raise ValueError(f"Version {waiting.id} is still waiting for a decision. Approve or reject it first.")
    cells_from_json(proposal["cells"])  # refuse a malformed proposal before storing anything
    version = AssumptionVersion(
        status="proposed",
        description=proposal["description"],
        created_at=datetime.now(UTC),
        based_on=in_force(session).id,
        data_end=date.fromisoformat(proposal["data_end"]) if proposal.get("data_end") else None,
        source_sha256=proposal.get("source_sha256"),
        k_timing=proposal.get("k_timing"),
        k_recovery=proposal.get("k_recovery"),
        cells=proposal["cells"],
    )
    session.add(version)
    session.flush()  # assigns the version number
    return version


def describe(version: AssumptionVersion, current_id: int) -> str:
    when = (version.decided_at or version.created_at).strftime("%Y-%m-%d %H:%M UTC")
    marker = "  <- in force" if version.id == current_id else ""
    return f"version {version.id}  {version.status:9} {when}  {version.description}{marker}"


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("list", "propose") or (argv[0] == "propose" and len(argv) != 2):
        print("usage: python -m app.assumptions list | propose PROPOSAL.json")
        return 2
    with SessionLocal() as session:
        if argv[0] == "propose":
            version = propose(session, json.loads(Path(argv[1]).read_text()))
            session.commit()
            print(f"Stored version {version.id} as proposed, compared with version {version.based_on}.")
        current = in_force(session).id
        for version in session.scalars(select(AssumptionVersion).order_by(AssumptionVersion.id)):
            print(describe(version, current))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
