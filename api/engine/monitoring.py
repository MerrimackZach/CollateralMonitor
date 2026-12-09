"""Monitoring rules: how close a firm is to a covenant breach, and when to warn.

The two warning thresholds are monitoring choices made for this project, not
lender rules. A real lender would set its own early-warning levels.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Level = Literal["ok", "watch", "breach"]

# Warn when less than this share of counted collateral stands before a breach.
WATCH_CUSHION_SHARE = Decimal("0.15")
# Warn when the simulated chance of ending below the covenant line could be this
# high: the check compares the upper end of its 95% range with this threshold,
# so a figure just under it still warns when sampling noise can't rule it out.
WATCH_BREACH_PROBABILITY = 0.05

CENTS = Decimal("0.01")
SHARE_PLACES = Decimal("0.0001")
_SEVERITY: dict[str, int] = {"ok": 0, "watch": 1, "breach": 2}


@dataclass(frozen=True)
class Cushion:
    covenant_line: Decimal  # counted value needed to pass: minimum ratio x outstanding
    amount: Decimal  # counted value minus the line; negative means below the line
    share: Decimal  # amount as a share of counted value (rounded to 4 places)


@dataclass(frozen=True)
class Check:
    key: str  # "coverage", "cushion", "borrowing_base" or "simulated_breach"
    level: Level


@dataclass(frozen=True)
class CovenantStatus:
    level: Level  # the worst level among the checks
    checks: list[Check]
    cushion: Cushion | None  # None when nothing is outstanding or nothing counts


@dataclass(frozen=True)
class OutcomeBands:
    """Shares of simulated futures in each band. They add up to 1."""

    above_line: float  # at or above the covenant line
    between: float  # below the covenant line but still above the loan balance
    below_loan: float  # below the loan balance (a shortfall)


def worst(levels: list[Level]) -> Level:
    return max(levels, key=lambda level: _SEVERITY[level], default="ok")


def covenant_status(
    *,
    counted_value: Decimal,
    outstanding: Decimal,
    min_coverage_ratio: Decimal,
    coverage_breached: bool,
    borrowing_base_deficiency: Decimal,
    breach_range_high: float | None,
) -> CovenantStatus:
    """Run the four checks the dashboard shows.

    breach_range_high is the upper end of the 95% range around the simulated
    covenant breach probability (after the concentration caps), or None to
    leave the simulated check out.
    """
    zero = Decimal("0")
    has_loan = outstanding > zero
    checks = [Check("coverage", "breach" if coverage_breached else "ok")]

    cushion = None
    if has_loan and counted_value > zero:
        line = min_coverage_ratio * outstanding
        amount = counted_value - line
        share = amount / counted_value  # compared unrounded, like the covenant ratio
        if coverage_breached:
            level: Level = "breach"
        elif share < WATCH_CUSHION_SHARE:
            level = "watch"
        else:
            level = "ok"
        checks.append(Check("cushion", level))
        cushion = Cushion(
            covenant_line=line.quantize(CENTS),
            amount=amount.quantize(CENTS),
            share=share.quantize(SHARE_PLACES),
        )

    checks.append(
        Check("borrowing_base", "breach" if borrowing_base_deficiency > zero else "ok")
    )

    if has_loan and breach_range_high is not None:
        checks.append(
            Check(
                "simulated_breach",
                "watch" if breach_range_high >= WATCH_BREACH_PROBABILITY else "ok",
            )
        )

    return CovenantStatus(
        level=worst([c.level for c in checks]), checks=checks, cushion=cushion
    )


def outcome_bands(
    shortfall_probability: float, breach_probability: float
) -> OutcomeBands:
    """Split simulated futures into three bands for the outcome bar.

    With a minimum coverage ratio of 1 or more, the covenant line sits at or
    above the loan, so every shortfall is also a breach and the middle band is
    breach minus shortfall. The max() guards keep every band at zero or more.
    """
    below = shortfall_probability
    between = max(breach_probability - shortfall_probability, 0.0)
    above = max(1.0 - below - between, 0.0)
    return OutcomeBands(above_line=above, between=between, below_loan=below)
