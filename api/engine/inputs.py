from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class CaseInput:
    """What the engine needs to know about one case. No database types here."""

    case_type: str
    stage: str
    filed_date: date
    projected_fee: Decimal  # the whole contingency fee, before any split (docs/borrowing_base_plan.md)
    jurisdiction: str
    mdl_docket: str | None = None  # mass torts only; the valuation doesn't use it
    fee_share: Decimal = Decimal(1)  # the firm's share of the fee after referral or co-counsel splits
    common_benefit_share: Decimal = Decimal(0)  # share of the fee an MDL's common-benefit order takes
    # Months from the as-of date to the loan's maturity; None when there is no maturity date.
    # Only value expected by then counts (docs/borrowing_base_plan.md, rule 2).
    months_to_maturity: float | None = None

    @property
    def net_fee(self) -> Decimal:
        """What the firm keeps: projected fee x its share x (1 - the common-benefit share).

        With the defaults (share 1, no assessment) this is exactly the projected fee.
        """
        return self.projected_fee * self.fee_share * (1 - self.common_benefit_share)
