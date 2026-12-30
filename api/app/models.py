from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    """Someone who can sign in (docs/security_plan.md). Passwords are stored only as scrypt hashes."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))  # "admin" or "analyst"
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    """One entry in the audit log (docs/security_plan.md, step 3): who did what to which firm, and when.

    The user is kept as an id and an email with no foreign key, so the log is written on its own connection
    the moment something happens, and an entry outlives any change to the account.
    """

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    user_id: Mapped[int | None] = mapped_column(nullable=True)
    email: Mapped[str] = mapped_column(String(254))
    action: Mapped[str] = mapped_column(String(40))  # read, change, sign-in, purge
    firm_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String(40))  # allowed, denied, failed, done
    detail: Mapped[str] = mapped_column(String(300), default="")  # the method and address, never data


class Firm(Base):
    """A law firm that borrows."""

    __tablename__ = "firms"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(String(2))
    # Who entered it. None for the synthetic demo firms, which every user can read and only admins change.
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True,
                                                 index=True)

    @property
    def demo(self) -> bool:
        """A synthetic demo firm: no owner, readable by everyone."""
        return self.owner_id is None

    facilities: Mapped[list["Facility"]] = relationship(back_populates="firm")
    cases: Mapped[list["Case"]] = relationship(back_populates="firm")


class Facility(Base):
    """A credit line extended to a firm."""

    __tablename__ = "facilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"))
    commitment_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    outstanding_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0")
    )
    # When the loan must be repaid; only case value expected by then counts (None: no cut-off)
    maturity_date: Mapped[date | None] = mapped_column(Date)
    min_coverage_ratio: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("1.50")
    )

    firm: Mapped["Firm"] = relationship(back_populates="facilities")


class Case(Base):
    """One case, which is one piece of collateral."""

    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"))
    case_type: Mapped[str] = mapped_column(String(30))  # mass_tort, class_action, pi
    stage: Mapped[str] = mapped_column(String(30))  # e.g. filed, discovery, settled
    filed_date: Mapped[date] = mapped_column(Date)
    projected_fee: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    jurisdiction: Mapped[str] = mapped_column(String(50))
    mdl_docket: Mapped[str | None] = mapped_column(String(10))  # mass torts only, like 2738
    # The firm's share of the fee after referral or co-counsel splits (1 = keeps it all)
    fee_share: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal(1), server_default="1")
    # The firm's own short code for the case (never a court number), unique within the firm (docs/case_import.md)
    reference: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # When the case entered its current stage, if the firm said
    stage_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    firm: Mapped["Firm"] = relationship(back_populates="cases")


class CaseDate(Base):
    """A key date in a case: a trial, mediation, settlement conference, hearing or deadline (docs/key_dates.md).

    Deleted with its case. The note is short and checked for identifying details, like the CSV import.
    """

    __tablename__ = "case_dates"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # trial, mediation, settlement_conference, hearing, deadline, other
    event_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[str | None] = mapped_column(String(254))  # the account that added it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MdlAssessment(Base):
    """An MDL's common-benefit assessment, where its court order is known.

    Stored as the share of the private attorney's fee it takes. An MDL with no row here gets
    the plan's default (app/services.py, COMMON_BENEFIT_DEFAULT).
    """

    __tablename__ = "mdl_assessments"

    docket: Mapped[str] = mapped_column(String(10), primary_key=True)  # like 2738
    common_benefit_share: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    source: Mapped[str | None] = mapped_column(String(300))  # link to the court's order


class AdvanceRate(Base):
    """The share of collateral value a facility will lend, per case type."""

    __tablename__ = "advance_rates"
    __table_args__ = (UniqueConstraint("facility_id", "case_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    case_type: Mapped[str] = mapped_column(String(30))
    advance_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4))  # 0.4000 = 40%


class ConcentrationLimit(Base):
    """A cap on how much of the borrowing base one category can represent."""

    __tablename__ = "concentration_limits"
    __table_args__ = (UniqueConstraint("facility_id", "category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    category: Mapped[str] = mapped_column(String(50))  # e.g. a case type or jurisdiction
    max_share: Mapped[Decimal] = mapped_column(Numeric(5, 4))  # 0.2500 = 25%


class Valuation(Base):
    """A saved valuation of one case on one run date."""

    __tablename__ = "valuations"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"))
    run_date: Mapped[date] = mapped_column(Date)
    expected_fee: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    present_value: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class AssumptionVersion(Base):
    """A dated set of assumptions: recovery chance and timing per case type and stage.

    Version 1 is docs/assumptions.md. A recalibration adds a proposed version; a person
    approves or rejects it, and the most recently approved version is the one in force.
    A decided version never changes (docs/recalibration_plan.md).
    """

    __tablename__ = "assumption_versions"

    id: Mapped[int] = mapped_column(primary_key=True)  # the version number
    status: Mapped[str] = mapped_column(String(10))  # proposed, approved or rejected
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    based_on: Mapped[int | None] = mapped_column(ForeignKey("assumption_versions.id"))  # in force when proposed
    data_end: Mapped[date | None] = mapped_column(Date)  # last day of court data used
    source_sha256: Mapped[str | None] = mapped_column(String(64))  # fingerprint of that data file
    k_timing: Mapped[str | None] = mapped_column(String(10))
    k_recovery: Mapped[str | None] = mapped_column(String(10))
    cells: Mapped[list] = mapped_column(JSON)  # engine.assumptions.cells_to_json, plus how each was reached
    proposed_by: Mapped[str | None] = mapped_column(String(254))  # the account that proposed it from the app
    decided_by: Mapped[str | None] = mapped_column(String(100))  # typed in: the app has no sign-in yet
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
