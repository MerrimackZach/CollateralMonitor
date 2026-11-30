"""Request bodies for the write endpoints, with their validation rules."""
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Matches the database columns: Numeric(14, 2) holds 12 digits and 2 decimals.
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
CoverageRatio = Annotated[Decimal, Field(ge=1, le=10, max_digits=5, decimal_places=2)]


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

    @model_validator(mode="after")
    def no_nulls(self):
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self