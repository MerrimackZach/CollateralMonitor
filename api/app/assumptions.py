"""Assumption versions in the database (recalibration step 5, docs/recalibration_plan.md).

Rules:
- The version in force is the most recently approved one. Version 1 is today's assumptions.
- A new version starts as "proposed" and records the version in force at the time (based_on).
- Versions are numbered one after the highest so far, so the history has no gaps.
- One proposal waits at a time: decide it before making another.
- Approving needs a name, and a written reason if any firm's borrowing base would rise.
  Names are typed in, not verified: the app has no sign-in yet.
- A proposal compared with a version no longer in force cannot be approved.
- A decided version never changes. A proposal nobody has decided can be withdrawn (deleted).
- A proposal can also be made in the dashboard by typing new values into cells (propose_edit,
  docs/editable_assumptions.md). Anyone signed in may propose; only an admin may approve (maker-checker).

From the repository root, with the containers running:

    docker compose exec api python -m app.assumptions list
    docker compose exec api python -m app.assumptions propose /validation/output/recalibration_proposal.json
    docker compose exec api python -m app.assumptions review 2
    docker compose exec api python -m app.assumptions approve 2 --by "Your Name" --reason "Why"
    docker compose exec api python -m app.assumptions reject 2 --by "Your Name" --reason "Why"
    docker compose exec api python -m app.assumptions withdraw 2
"""
from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AssumptionVersion
from engine.assumptions import cells_from_json, model_from_cells
from engine.transition import TransitionModel


class VersionNotFound(LookupError):
    pass


class VersionConflict(ValueError):
    """The version is in the wrong state for this: already decided, out of date, or another is waiting."""


class ReasonRequired(ValueError):
    """A name, or a written reason, is missing."""


class InvalidEdit(ValueError):
    """An edited proposal names a cell that doesn't exist, a value out of range, or changes nothing."""


# The range a typed-in value may take. Outside it the number is almost certainly a typo (65 for 0.65, say).
PROBABILITY_RANGE = (Decimal("0.01"), Decimal("0.99"))
YEARS_RANGE = (Decimal("0.1"), Decimal("15"))
MAX_DECIMALS = 4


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


def current_model(session: Session) -> TransitionModel:
    """The model every firm page, the firm PDF and the Compare form use: the version in force."""
    return model_for(in_force(session))


def version_line(version: AssumptionVersion) -> str:
    """One sentence naming the version, for the PDF: "Assumptions: version 2, approved December 21, 2026 by ..."."""
    when = version.decided_at
    approved = f", approved {when:%B} {when.day}, {when.year} by {version.decided_by}" if when else ""
    return f"Assumptions: version {version.id}{approved}."


def pending(session: Session) -> AssumptionVersion | None:
    return session.scalar(select(AssumptionVersion).where(AssumptionVersion.status == "proposed"))


def get_version(session: Session, version_id: int) -> AssumptionVersion:
    version = session.get(AssumptionVersion, version_id)
    if version is None:
        raise VersionNotFound(f"No assumption version {version_id}")
    return version


def next_number(session: Session) -> int:
    """One more than the highest version so far.

    Postgres's own counter never goes back, so a rolled-back insert (every database test
    does one) would leave a gap. Numbering from the highest stored version does not.
    """
    return (session.scalar(select(func.max(AssumptionVersion.id))) or 0) + 1


def propose(session: Session, proposal: dict) -> AssumptionVersion:
    """Store a proposal (validation/recalibration_proposal.py's output) as a new proposed version."""
    waiting = pending(session)
    if waiting is not None:
        raise VersionConflict(f"Version {waiting.id} is still waiting for a decision. Approve or reject it first.")
    cells_from_json(proposal["cells"])  # refuse a malformed proposal before storing anything
    version = AssumptionVersion(
        id=next_number(session),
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
    session.flush()
    return version


def _number(value, name: str, low: Decimal, high: Decimal) -> Decimal:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise InvalidEdit(f"{name} must be a number") from None
    if not number.is_finite() or not low <= number <= high:
        raise InvalidEdit(f"{name} must be between {low} and {high}")
    if -number.as_tuple().exponent > MAX_DECIMALS:
        raise InvalidEdit(f"{name} can have at most {MAX_DECIMALS} decimal places")
    return number


def propose_edit(session: Session, changes: list[dict], description: str, proposed_by: str) -> AssumptionVersion:
    """A new proposed version: the version in force with some cells' recovery chance or years typed in.

    changes is a list of {"case_type", "stage", "probability"?, "years"?}. Every other cell is copied unchanged,
    timing curves included. A cell whose timing was measured from court data (it has a curve) keeps that timing:
    its years are the curve's own average, so a typed number would overwrite measured evidence. Its recovery chance
    can still change. Each changed cell records what it was ("edit"), so the review can show before and after.
    """
    waiting = pending(session)
    if waiting is not None:
        raise VersionConflict(f"Version {waiting.id} is still waiting for a decision. Approve or reject it first.")
    text = (description or "").strip()
    if not text:
        raise ReasonRequired("Say why you are proposing this change.")
    if len(text) > 500:
        raise ReasonRequired("The reason can be at most 500 characters.")

    base = in_force(session)
    cells = deepcopy(base.cells)
    for cell in cells:
        cell.pop("edit", None)  # describes the edit that made the base version, not this one
    by_key = {(c["case_type"], c["stage"]): c for c in cells}
    seen: set[tuple[str, str]] = set()
    changed = 0
    for change in changes:
        key = (change.get("case_type"), change.get("stage"))
        if key not in by_key:
            raise InvalidEdit(f"There is no {key[0]} / {key[1]} cell")
        if key in seen:
            raise InvalidEdit(f"{key[0]} / {key[1]} is listed twice")
        seen.add(key)
        cell, edit = by_key[key], {}
        label = f"{key[0]} / {key[1]}"
        if change.get("probability") is not None:
            new = _number(change["probability"], f"Recovery chance for {label}", *PROBABILITY_RANGE)
            if new != Decimal(cell["probability"]):
                edit["probability"] = {"from": cell["probability"], "to": str(new)}
                cell["probability"] = str(new)
        if change.get("years") is not None:
            new = _number(change["years"], f"Years for {label}", *YEARS_RANGE)
            if new != Decimal(cell["years"]):
                if cell.get("curve") is not None:
                    raise InvalidEdit(f"The timing for {label} was measured from court data, so its years can't "
                                      "be typed in. Its recovery chance can still change.")
                edit["years"] = {"from": cell["years"], "to": str(new)}
                cell["years"] = str(new)
        if edit:
            cell["edit"] = edit
            changed += 1
    if changed == 0:
        raise InvalidEdit("Nothing changed: every value is the same as the version in force.")
    cells_from_json(cells)  # the same check a recalibration proposal gets

    version = AssumptionVersion(
        id=next_number(session),
        status="proposed",
        description=text,
        created_at=datetime.now(UTC),
        based_on=base.id,
        cells=cells,
        proposed_by=proposed_by,
    )
    session.add(version)
    session.flush()
    return version


def _waiting(session: Session, version_id: int) -> AssumptionVersion:
    version = get_version(session, version_id)
    if version.status != "proposed":
        raise VersionConflict(f"Version {version_id} is already {version.status}; a decided version never changes.")
    return version


def _name(decided_by: str) -> str:
    name = (decided_by or "").strip()
    if not name:
        raise ReasonRequired("Type the name of the person deciding.")
    if len(name) > 100:
        raise ReasonRequired("The name can be at most 100 characters.")
    return name


def approve(session: Session, version_id: int, decided_by: str, reason: str = ""):
    """Put a proposal in force. Returns (version, review): the review the decision was checked against."""
    # Imported here, not at the top: proposal_review imports the app's routers.
    from app.proposal_review import review_version

    version = _waiting(session, version_id)
    name = _name(decided_by)
    current = in_force(session).id
    if version.based_on != current:
        raise VersionConflict(f"Version {version_id} was compared with version {version.based_on}, but version "
                              f"{current} is now in force. Withdraw it and make the proposal again.")
    review = review_version(session, version, current)  # worked out now, from today's firms
    if review.reason_required and not (reason or "").strip():
        raise ReasonRequired("A firm's borrowing base rises under this version, so approving it needs a written reason.")
    _decide(version, "approved", name, reason)
    return version, review


def reject(session: Session, version_id: int, decided_by: str, reason: str = "") -> AssumptionVersion:
    version = _waiting(session, version_id)
    _decide(version, "rejected", _name(decided_by), reason)
    return version


def _decide(version: AssumptionVersion, status: str, name: str, reason: str) -> None:
    version.status = status
    version.decided_by = name
    version.decided_at = datetime.now(UTC)
    version.reason = (reason or "").strip() or None


def withdraw(session: Session, version_id: int) -> None:
    """Delete a proposal nobody has decided. Decided versions stay forever."""
    session.delete(_waiting(session, version_id))
    session.flush()


def describe(version: AssumptionVersion, current_id: int) -> str:
    when = (version.decided_at or version.created_at).strftime("%Y-%m-%d %H:%M UTC")
    marker = "  <- in force" if version.id == current_id else ""
    who = f"  (by {version.decided_by})" if version.decided_by else ""
    return f"version {version.id}  {version.status:9} {when}  {version.description}{who}{marker}"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.assumptions")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("propose").add_argument("path")
    commands.add_parser("review").add_argument("version", type=int)
    commands.add_parser("withdraw").add_argument("version", type=int)
    for name in ("approve", "reject"):
        p = commands.add_parser(name)
        p.add_argument("version", type=int)
        p.add_argument("--by", required=True, help="who is deciding (typed in, not verified)")
        p.add_argument("--reason", default="")
    args = parser.parse_args(argv)

    from app.proposal_review import review_text, review_version

    with SessionLocal() as session:
        try:
            if args.command == "propose":
                version = propose(session, json.loads(Path(args.path).read_text()))
                print(f"Stored version {version.id} as proposed, compared with version {version.based_on}.")
            elif args.command == "review":
                print(review_text(review_version(session, get_version(session, args.version), in_force(session).id)))
                return 0
            elif args.command == "approve":
                approve(session, args.version, args.by, args.reason)
                print(f"Version {args.version} approved and in force.")
            elif args.command == "reject":
                reject(session, args.version, args.by, args.reason)
                print(f"Version {args.version} rejected.")
            elif args.command == "withdraw":
                withdraw(session, args.version)
                print(f"Version {args.version} withdrawn.")
        except (LookupError, ValueError) as exc:
            print(exc)
            return 1
        session.commit()
        current = in_force(session).id
        for version in session.scalars(select(AssumptionVersion).order_by(AssumptionVersion.id)):
            print(describe(version, current))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
