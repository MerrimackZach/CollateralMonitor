"""Synthetic portfolio generator. No database access: returns plain objects.

All numbers are illustrative; see docs/assumptions.md.
"""
import math
import random
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

# Fixed anchor date so seeded output is identical on every run.
ANCHOR_DATE = date(2026, 11, 25)

STAGES = ["filed", "discovery", "settlement_talks"]
STAGE_WEIGHTS = [0.40, 0.40, 0.20]

# How old a case typically is at each stage, in years (min, max).
AGE_YEARS = {
    "filed": (0.0, 1.0),
    "discovery": (1.0, 3.0),
    "settlement_talks": (2.0, 5.0),
}

# Projected fee range per case, in USD (low, high).
FEE_RANGES = {
    "mass_tort": (10_000, 80_000),
    "class_action": (500_000, 15_000_000),
    "pi": (15_000, 400_000),
}

JURISDICTIONS = ["NY", "CA", "TX", "FL", "IL", "NJ", "PA", "OH"]

# Real MDL dockets that synthetic mass torts are assigned to, with illustrative weights.
# None means a mass tort that is not (yet) in an MDL. The weights add up to 1.
MDLS = [
    ("2738", 0.22),  # talc (Johnson & Johnson), D. New Jersey
    ("2873", 0.15),  # AFFF firefighting foam, D. South Carolina
    ("3060", 0.15),  # hair relaxer, N.D. Illinois
    ("3047", 0.10),  # social media adolescent addiction, N.D. California
    ("3094", 0.10),  # GLP-1 drugs, E.D. Pennsylvania
    ("2741", 0.08),  # Roundup, N.D. California
    ("2885", 0.05),  # 3M combat arms earplugs, N.D. Florida
    (None, 0.15),
]

# Three fictional demo firms with different sizes and risk profiles.
PROFILES = {
    "Demo Firm Alpha": {
        "state": "NY",
        "seed": 101,
        "counts": {"mass_tort": 40, "class_action": 3, "pi": 30},
    },
    "Demo Firm Bravo": {
        "state": "TX",
        "seed": 202,
        "counts": {"mass_tort": 250, "class_action": 2, "pi": 40},
    },
    "Demo Firm Charlie": {
        "state": "CA",
        "seed": 303,
        "counts": {"mass_tort": 120, "class_action": 8, "pi": 200},
    },
}


@dataclass(frozen=True)
class CaseRecord:
    case_type: str
    stage: str
    filed_date: date
    projected_fee: Decimal
    jurisdiction: str
    mdl_docket: str | None = None  # mass torts only


def generate_cases(counts: dict[str, int], seed: int) -> list[CaseRecord]:
    """Generate synthetic cases. The same seed always gives the same result."""
    rng = random.Random(seed)
    cases = []
    for case_type, n in counts.items():
        low, high = FEE_RANGES[case_type]
        for _ in range(n):
            stage = rng.choices(STAGES, weights=STAGE_WEIGHTS)[0]
            min_age, max_age = AGE_YEARS[stage]
            age_days = int(rng.uniform(min_age, max_age) * 365)
            # Log scale: many small fees, a few large ones.
            fee = math.exp(rng.uniform(math.log(low), math.log(high)))
            cases.append(
                CaseRecord(
                    case_type=case_type,
                    stage=stage,
                    filed_date=ANCHOR_DATE - timedelta(days=age_days),
                    projected_fee=Decimal(str(round(fee, 2))),
                    jurisdiction=rng.choice(JURISDICTIONS),
                )
            )
    # MDLs come from their own generator, so every draw above (and so every
    # earlier figure in the docs and tests) stays exactly the same.
    mdl_rng = random.Random(f"mdl-{seed}")
    dockets = [d for d, _ in MDLS]
    weights = [w for _, w in MDLS]
    return [
        replace(c, mdl_docket=mdl_rng.choices(dockets, weights=weights)[0])
        if c.case_type == "mass_tort"
        else c
        for c in cases
    ]


if __name__ == "__main__":
    for name, profile in PROFILES.items():
        cases = generate_cases(profile["counts"], seed=profile["seed"])
        total = sum(c.projected_fee for c in cases)
        print(f"{name}: {len(cases)} cases, total projected fee ${total:,.0f}")
        for case_type in profile["counts"]:
            subset = [c for c in cases if c.case_type == case_type]
            subtotal = sum(c.projected_fee for c in subset)
            print(f"    {case_type}: {len(subset)} cases, ${subtotal:,.0f}")


# ---------- fee shares (docs/borrowing_base_plan.md, rule 1) ----------

TWO_THIRDS = Decimal("0.6667")  # a referred case: one third of the fee goes to the referring lawyer


def fee_shares(case_types: list[str], firm_name: str) -> list[Decimal]:
    """Each demo case's share of its fee, in case order, from the plan's table:

    - personal injury: 70% keep the whole fee, the rest keep two thirds (referred cases);
    - mass tort: 50% keep the whole fee, the rest keep half (co-counsel);
    - class action: 40% (class fees are shared among all class counsel).

    Seeded by the firm's name, so the seed and the migration that fills in existing databases
    give every machine the same shares.
    """
    rng = random.Random(f"fee-share:{firm_name}")
    shares = []
    for case_type in case_types:
        draw = rng.random()  # drawn for every case, so one type's rule can't shift another's
        if case_type == "pi":
            shares.append(Decimal(1) if draw < 0.70 else TWO_THIRDS)
        elif case_type == "mass_tort":
            shares.append(Decimal(1) if draw < 0.50 else Decimal("0.5"))
        elif case_type == "class_action":
            shares.append(Decimal("0.4"))
        else:
            shares.append(Decimal(1))
    return shares
