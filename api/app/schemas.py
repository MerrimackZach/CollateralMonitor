from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from engine.monitoring import Level


class FirmOut(BaseModel):
    """How a firm appears in API replies."""

    model_config = ConfigDict(from_attributes=True)  # lets it read database objects

    id: int
    name: str
    state: str
    demo: bool = False  # a synthetic demo firm: read-only for analysts (docs/security_plan.md)


class FacilityOut(BaseModel):
    """A firm's credit line."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    commitment_amount: Decimal
    outstanding_balance: Decimal
    min_coverage_ratio: Decimal
    maturity_date: date | None  # only case value expected by then counts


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
    mdl_docket: str | None = None
    fee_share: Decimal  # the firm's share of the fee after any referral or co-counsel split
    reference: str | None = None  # the firm's own code for the case (docs/case_import.md)
    stage_date: date | None = None  # when it entered its current stage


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


class OutcomeBandsOut(BaseModel):
    """Shares of simulated futures in each band of the outcome bar. They add up to 1."""

    above_line: float  # at or above the covenant line
    between: float  # below the covenant line but above the loan balance
    below_loan: float  # below the loan balance (a shortfall)


class ProbabilityIntervalOut(BaseModel):
    """The sampling noise around a simulated probability."""

    standard_error: float  # typical size of the noise
    low: float  # 95% interval (Wilson), lower end
    high: float  # 95% interval (Wilson), upper end


class RangesOut(BaseModel):
    """The assumption-range settings a run used (docs/assumption_ranges_plan.md)."""

    win_concentration: float  # kappa: the table's win chances count as this many cases of evidence
    duration_sigma: float  # spread of the per-cell duration multiplier
    shared: bool  # every case in a cell draws the same values in a future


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
    # None when nothing is outstanding: there is no loan to fall short of.
    shortfall_interval: ProbabilityIntervalOut | None
    min_coverage_ratio: float
    # Value below which the coverage covenant is breached.
    covenant_line: float
    # Before caps: raw simulated value below the line. A lower bound.
    covenant_breach_probability: float
    # None when there is no covenant line (nothing outstanding).
    breach_interval: ProbabilityIntervalOut | None
    # Exact: counted value (after eligibility and the concentration caps,
    # applied inside every future) below the line. The headline figure.
    exact_breach_probability: float
    exact_breach_interval: ProbabilityIntervalOut | None
    outcome_bands: OutcomeBandsOut  # built from the exact figure
    bin_edges: list[float]  # one more edge than there are bins
    bin_counts: list[int]
    ranges: RangesOut | None = None  # set when the table values were drawn too


class CheckOut(BaseModel):
    """One row of the covenant alert panel."""

    key: str  # "coverage", "cushion", "borrowing_base" or "simulated_breach"
    level: Level


class CushionOut(BaseModel):
    """How far counted collateral could fall before the coverage covenant breaks."""

    covenant_line: Decimal  # minimum ratio x outstanding
    amount: Decimal  # counted value minus the line; negative means below it
    share: float  # amount as a fraction of counted value


class AlertSimulationOut(BaseModel):
    """The simulation run behind the simulated breach check."""

    n_scenarios: int
    seed: int
    correlations: dict[str, float]
    breach_probability: float  # before caps: a lower bound, as in SimulationOut
    breach_interval: ProbabilityIntervalOut | None  # None without a covenant line
    exact_breach_probability: float  # after the caps; the alert uses its range
    exact_breach_interval: ProbabilityIntervalOut | None


class ThresholdsOut(BaseModel):
    """Monitoring choices for when to warn. Not lender rules."""

    watch_cushion_share: float
    # Compared with the upper end of the exact breach probability's 95% range.
    watch_breach_probability: float


class CovenantStatusOut(BaseModel):
    firm_id: int
    level: Level  # the worst level among the checks
    checks: list[CheckOut]
    outstanding: Decimal
    counted_value: Decimal
    coverage_ratio: Decimal | None  # None when nothing is outstanding
    min_coverage_ratio: Decimal
    borrowing_base: Decimal
    available_credit: Decimal
    borrowing_base_deficiency: Decimal
    cushion: CushionOut | None  # None when nothing is outstanding or nothing counts
    simulation: AlertSimulationOut | None  # None when nothing is outstanding
    thresholds: ThresholdsOut
