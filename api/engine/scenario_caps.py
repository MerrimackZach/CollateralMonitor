"""Apply the borrowing base's concentration caps inside every simulated scenario.

The coverage covenant counts collateral after eligibility and the concentration
caps (docs/assumptions.md, "Borrowing base rules" and "Jurisdiction cap"). The
simulation gives each case a value in each scenario, so to know whether a
scenario breaches the covenant, the same rules are run on that scenario's values.

engine/borrowing_base.py applies the rules once, in exact Decimal arithmetic.
This file applies the same rules, in the same order, to thousands of scenarios
at once with numpy arrays of floats. A test feeds it the Phase 2 present values
as a single scenario and checks that it matches borrowing_base.py.

Each scenario's caps are measured against that scenario's own total value, the
way rule 4 measures them against total present value. When cases lose, the
total shrinks, so the winners left can hit a cap they were under before.
"""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

import numpy as np

from engine.borrowing_base import PER_JURISDICTION, SINGLE_CASE


@dataclass(frozen=True)
class CapRules:
    """The facility terms the caps need, as plain floats."""

    eligible_types: frozenset[str]  # case types with an advance rate
    # Max share of total value: "single_case", "per_jurisdiction" or a case type.
    limits: dict[str, float]

    @classmethod
    def from_terms(
        cls,
        advance_rates: Mapping[str, Decimal],
        concentration_limits: Mapping[str, Decimal],
    ) -> "CapRules":
        """Build the rules from a facility's stored terms (Decimal -> float, once)."""
        return cls(
            eligible_types=frozenset(advance_rates),
            limits={key: float(share) for key, share in concentration_limits.items()},
        )


# A bucket is every case sharing one jurisdiction and one case type.
Bucket = tuple[str, str]  # (jurisdiction, case type)


def cap_one_case(
    values: np.ndarray, case_type: str, totals: np.ndarray, rules: CapRules
) -> np.ndarray:
    """Step 1 for one case: its value in each scenario after eligibility and the
    single-case cap. totals is each scenario's total value."""
    if case_type not in rules.eligible_types:
        return np.zeros(len(totals))  # ineligible types count for nothing
    if SINGLE_CASE in rules.limits:
        return np.minimum(values, rules.limits[SINGLE_CASE] * totals)
    return values


def counted_from_buckets(
    buckets: Mapping[Bucket, np.ndarray], totals: np.ndarray, rules: CapRules
) -> np.ndarray:
    """Steps 2 and 3, from the step-1 value of each bucket in each scenario.

    Both steps only need these sums: the jurisdiction cap scales every case in
    a jurisdiction by the same percentage, and the type cap works on type totals.
    """
    counted = dict(buckets)

    # Step 2: jurisdiction cap. In a scenario where a jurisdiction is over its
    # cap, every case in it is reduced by the same percentage.
    if PER_JURISDICTION in rules.limits:
        cap = rules.limits[PER_JURISDICTION] * totals
        for jurisdiction in sorted({j for j, _ in buckets}):
            keys = [key for key in buckets if key[0] == jurisdiction]
            in_jurisdiction = sum(counted[key] for key in keys)
            over = in_jurisdiction > cap
            scale = np.ones(len(totals))
            # Divide only where over the cap, so an empty jurisdiction never divides by 0.
            scale[over] = cap[over] / in_jurisdiction[over]
            for key in keys:
                counted[key] = counted[key] * scale

    # Step 3: add up each case type, capped at its share of the total.
    result = np.zeros(len(totals))
    for case_type in sorted({t for _, t in buckets}):
        type_counted = sum(counted[key] for key in counted if key[1] == case_type)
        if case_type in rules.limits:
            type_counted = np.minimum(type_counted, rules.limits[case_type] * totals)
        result += type_counted
    return result


def counted_totals(
    values: np.ndarray,
    case_types: Sequence[str],
    jurisdictions: Sequence[str],
    rules: CapRules,
) -> np.ndarray:
    """Counted collateral in each scenario, after eligibility and the caps.

    values has one row per scenario and one column per case. The result has one
    number per scenario. The simulation feeds the two steps one case at a time
    instead, so it never holds this whole table in memory.
    """
    values = np.asarray(values, dtype=float)
    if values.ndim != 2:
        raise ValueError("values must have one row per scenario and one column per case")
    if not values.shape[1] == len(case_types) == len(jurisdictions):
        raise ValueError("need one case type and one jurisdiction per column of values")

    # Caps are shares of the scenario's total value before any exclusions.
    totals = values.sum(axis=1)

    buckets: dict[Bucket, np.ndarray] = {}
    for i, (case_type, jurisdiction) in enumerate(zip(case_types, jurisdictions)):
        key = (jurisdiction, case_type)
        buckets[key] = buckets.get(key, 0.0) + cap_one_case(
            values[:, i], case_type, totals, rules
        )
    return counted_from_buckets(buckets, totals, rules)
