from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class FirmOut(BaseModel):
    """How a firm appears in API replies."""

    model_config = ConfigDict(from_attributes=True)  # lets it read database objects

    id: int
    name: str
    state: str


class FacilityOut(BaseModel):
    """A firm's credit line."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    commitment_amount: Decimal
    outstanding_balance: Decimal
    min_coverage_ratio: Decimal


class FirmDetail(FirmOut):
    """A firm plus its case count and credit facility."""

    case_count: int
    facility: FacilityOut | None


class CaseOut(BaseModel):
    """How a case appears in API replies."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    case_type: str
    stage: str
    filed_date: date
    projected_fee: Decimal
    jurisdiction: str


class TypeValuationOut(BaseModel):
    case_type: str
    case_count: int
    projected_fee: Decimal
    expected_fee: Decimal
    present_value: Decimal


class ValuationOut(BaseModel):
    firm_id: int
    case_count: int
    discount_rate: Decimal
    total_projected_fee: Decimal
    total_expected_fee: Decimal
    total_present_value: Decimal
    by_type: list[TypeValuationOut]


class TypeBorrowingOut(BaseModel):
    case_type: str
    present_value: Decimal
    counted_value: Decimal
    borrowing_base: Decimal


class BorrowingBaseOut(BaseModel):
    firm_id: int
    total_present_value: Decimal
    counted_value: Decimal
    excluded_value: Decimal
    borrowing_base: Decimal
    commitment: Decimal
    outstanding: Decimal
    available_credit: Decimal
    coverage_ratio: Decimal | None  # None when nothing is outstanding
    min_coverage_ratio: Decimal
    coverage_breached: bool
    borrowing_base_deficiency: Decimal
    by_type: list[TypeBorrowingOut]


class SimulationOut(BaseModel):
    firm_id: int
    phase2_present_value: Decimal
    n_scenarios: int
    seed: int
    correlations: dict[str, float]
    mean: float
    p10: float
    p50: float
    p90: float
    outstanding_balance: float
    shortfall_probability: float
    min_coverage_ratio: float
    # Value below which the coverage covenant is breached. The breach
    # probability uses raw simulated value, so it is a lower bound.
    covenant_line: float
    covenant_breach_probability: float
    bin_edges: list[float]  # one more edge than there are bins
    bin_counts: list[int]