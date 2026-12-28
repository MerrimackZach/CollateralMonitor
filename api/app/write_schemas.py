"""Request bodies for the write endpoints, with their validation rules."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# Matches the database columns: Numeric(14, 2) holds 12 digits and 2 decimals.
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
CoverageRatio = Annotated[Decimal, Field(ge=1, le=10, max_digits=5, decimal_places=2)]
# The firm's share of a case's fee after referral or co-counsel splits: more than 0, at most 1.
FeeShare = Annotated[Decimal, Field(gt=0, le=1, max_digits=5, decimal_places=4)]

# Keep these in step with engine/transition.py (a test will check this).
CaseType = Literal["mass_tort", "class_action", "pi"]
Stage = Literal["filed", "discovery", "settlement_talks"]
STAGE_ORDER = {"filed": 0, "discovery": 1, "settlement_talks": 2}

Jurisdiction = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]  # like NY
MdlDocket = Annotated[str, Field(pattern=r"^[0-9]{3,4}$")]  # like 2738


def _reject_nulls_and_empty(model: BaseModel) -> None:
    """For PATCH bodies: something must be sent, and nothing may be null."""
    if not model.model_fields_set:
        raise ValueError("send at least one field to change")
    for name in model.model_fields_set:
        if getattr(model, name) is None:
            raise ValueError(f"{name} cannot be null")


class FirmCreate(BaseModel):
    """A new firm and its credit facility."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    state: str = Field(pattern=r"^[A-Z]{2}$")  # two capital letters, like NY
    commitment_amount: PositiveMoney
    outstanding_balance: Money = Decimal("0")

    @model_validator(mode="after")
    def balance_within_commitment(self):
        if self.outstanding_balance > self.commitment_amount:
            raise ValueError("outstanding_balance cannot exceed commitment_amount")
        return self


class FacilityUpdate(BaseModel):
    """Send only the fields you want to change."""

    commitment_amount: PositiveMoney | None = None
    outstanding_balance: Money | None = None
    min_coverage_ratio: CoverageRatio | None = None
    maturity_date: date | None = None  # when the loan must be repaid

    @model_validator(mode="after")
    def check_fields(self):
        _reject_nulls_and_empty(self)
        return self


class CaseCreate(BaseModel):
    """A new case for a firm."""

    case_type: CaseType
    stage: Stage
    filed_date: date
    projected_fee: PositiveMoney
    jurisdiction: Jurisdiction
    mdl_docket: MdlDocket | None = None
    fee_share: FeeShare = Decimal(1)  # the firm's share of the fee; 1 when it keeps it all

    @model_validator(mode="after")
    def mdl_only_for_mass_torts(self):
        if self.mdl_docket is not None and self.case_type != "mass_tort":
            raise ValueError("only a mass tort can belong to an MDL")
        return self

    @field_validator("filed_date")
    @classmethod
    def not_in_the_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("filed_date cannot be in the future")
        return value


class CaseUpdate(BaseModel):
    """Send only the fields you want to change."""

    stage: Stage | None = None
    projected_fee: PositiveMoney | None = None
    jurisdiction: Jurisdiction | None = None
    fee_share: FeeShare | None = None

    @model_validator(mode="after")
    def check_fields(self):
        _reject_nulls_and_empty(self)
        return self