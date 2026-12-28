"""Load synthetic demo portfolios into Postgres. Safe to re-run."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AdvanceRate, Case, ConcentrationLimit, Facility, Firm
from app.synthetic import PROFILES, fee_shares, generate_cases

FACILITY_TERMS = {
    # Loans resized for net fees (docs/borrowing_base_plan.md, addendum 1): each was
    # $1.5M, $3.0M and $8.0M, scaled by how far its borrowing base fell.
    # Maturities from docs/borrowing_base_plan.md, rule 2.
    "Demo Firm Alpha": {"commitment": "3000000", "outstanding": "1074000", "maturity": "2029-06-30"},
    "Demo Firm Bravo": {"commitment": "5000000", "outstanding": "2090000", "maturity": "2028-12-31"},
    "Demo Firm Charlie": {"commitment": "12000000", "outstanding": "5529000", "maturity": "2029-12-31"},
}

ADVANCE_RATES = {"mass_tort": "0.30", "class_action": "0.35", "pi": "0.45"}

CONCENTRATION_LIMITS = {
    "mass_tort": "0.60",
    "class_action": "0.60",
    "pi": "0.60",
    "single_case": "0.10",
    "per_jurisdiction": "0.25",
    "per_mdl": "0.25",  # docs/borrowing_base_plan.md, rule 3
}


def ensure_limits(session: Session, facility_id: int) -> None:
    """Add any concentration limits the facility is missing."""
    existing = set(
        session.scalars(
            select(ConcentrationLimit.category).where(
                ConcentrationLimit.facility_id == facility_id
            )
        )
    )
    for category, share in CONCENTRATION_LIMITS.items():
        if category not in existing:
            session.add(
                ConcentrationLimit(
                    facility_id=facility_id,
                    category=category,
                    max_share=Decimal(share),
                )
            )


def ensure_mdls(session: Session, firm: Firm, records: list) -> None:
    """Fill in MDL dockets on a firm seeded before they existed.

    Cases were added in generation order, so the firm's cases sorted by id line up
    with the generated records. If they don't (cases were added or removed by hand),
    leave the firm alone rather than guess.
    """
    cases = sorted(firm.cases, key=lambda c: c.id)
    if any(c.mdl_docket for c in cases):
        return  # already done
    lined_up = len(cases) == len(records) and all(
        c.case_type == r.case_type and c.filed_date == r.filed_date and c.projected_fee == r.projected_fee
        for c, r in zip(cases, records)
    )
    if not lined_up:
        print(f"{firm.name}: cases changed since seeding, MDLs not filled in")
        return
    for c, r in zip(cases, records):
        c.mdl_docket = r.mdl_docket
    print(f"{firm.name}: MDLs filled in")


def seed() -> None:
    with SessionLocal() as session:
        for name, profile in PROFILES.items():
            firm = session.scalar(select(Firm).where(Firm.name == name))
            if firm is not None:
                facility = session.scalar(
                    select(Facility).where(Facility.firm_id == firm.id)
                )
                ensure_limits(session, facility.id)
                ensure_mdls(session, firm, generate_cases(profile["counts"], seed=profile["seed"]))
                session.commit()
                print(f"{name}: already seeded, limits checked")
                continue

            firm = Firm(name=name, state=profile["state"])
            session.add(firm)
            session.flush()  # assigns firm.id

            terms = FACILITY_TERMS[name]
            facility = Facility(
                firm_id=firm.id,
                commitment_amount=Decimal(terms["commitment"]),
                outstanding_balance=Decimal(terms["outstanding"]),
                maturity_date=date.fromisoformat(terms["maturity"]),
            )
            session.add(facility)
            session.flush()  # assigns facility.id

            for case_type, rate in ADVANCE_RATES.items():
                session.add(
                    AdvanceRate(
                        facility_id=facility.id,
                        case_type=case_type,
                        advance_rate=Decimal(rate),
                    )
                )
            ensure_limits(session, facility.id)

            records = generate_cases(profile["counts"], seed=profile["seed"])
            shares = fee_shares([r.case_type for r in records], name)
            session.add_all(
                Case(
                    firm_id=firm.id,
                    case_type=r.case_type,
                    stage=r.stage,
                    filed_date=r.filed_date,
                    projected_fee=r.projected_fee,
                    jurisdiction=r.jurisdiction,
                    mdl_docket=r.mdl_docket,
                    fee_share=share,
                )
                for r, share in zip(records, shares)
            )
            session.commit()
            print(f"{name}: seeded {len(records)} cases")


if __name__ == "__main__":
    seed()
