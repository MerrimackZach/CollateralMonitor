"""The 25% per-MDL cap (docs/borrowing_base_plan.md, rule 3): engine, simulation and demo firms."""
from datetime import date
from decimal import Decimal

import numpy as np
import pytest
from test_review_engine import AlphaTerms

from app.synthetic import PROFILES, fee_shares, generate_cases
from engine.borrowing_base import PER_MDL, compute_borrowing_base
from engine.inputs import CaseInput
from engine.scenario_caps import CapRules, counted_totals
from engine.transition import LookupTransitionModel
from engine.valuation import CaseValuation, value_portfolio

RATES = {"mass_tort": Decimal("0.30"), "pi": Decimal("0.45")}


def case(case_type, mdl=None, jurisdiction="NY"):
    return CaseInput(case_type, "discovery", date(2024, 1, 1), Decimal("1"), jurisdiction, mdl)


def base(cases, values, limits):
    vals = [CaseValuation(Decimal(v), Decimal(v)) for v in values]
    return compute_borrowing_base(cases, vals, advance_rates=RATES, concentration_limits=limits,
                                  commitment=Decimal("10000000"), outstanding=Decimal("0"))


def test_hand_checked():
    """$1,000 in all: MDL 2885 holds $400 (40%), so it is cut to its $250 cap; nothing else moves."""
    cases = [case("mass_tort", "2885"), case("mass_tort", "2885"), case("mass_tort", "3094"), case("pi")]
    values = ["300", "100", "200", "400"]
    capped = base(cases, values, {PER_MDL: Decimal("0.25")})
    assert capped.counted_value == Decimal("850.00")  # 250 + 200 + 400
    assert capped.borrowing_base == Decimal("315.00")  # 30% of 450 mass torts + 45% of 400 PI
    assert base(cases, values, {}).counted_value == Decimal("1000.00")  # no limit stored: no cap


def test_simulation_applies_the_same_cap():
    """One simulated future holding the present values counts what the borrowing base counts."""
    cases = [case("mass_tort", "2885", "NY"), case("mass_tort", "2885", "CA"), case("mass_tort", "3094", "CA"),
             case("pi", None, "NY"), case("pi", None, "CA")]
    values = ["300", "250", "100", "200", "150"]
    limits = {PER_MDL: Decimal("0.25"), "per_jurisdiction": Decimal("0.50"), "single_case": Decimal("0.30")}
    exact = base(cases, values, limits)
    counted = counted_totals(np.array([[float(v) for v in values]]), [c.case_type for c in cases],
                             [c.jurisdiction for c in cases], CapRules.from_terms(RATES, limits),
                             mdls=[c.mdl_docket for c in cases])
    assert counted[0] == pytest.approx(float(exact.counted_value), abs=0.01)
    assert exact.counted_value < Decimal("1000")  # the MDL cap did bind here


def test_it_does_not_bind_for_the_demo_firms():
    """After net fees no demo MDL is near 25% (the largest is 6.6%), so the cap changes nothing."""
    terms = AlphaTerms()
    for name, p in PROFILES.items():
        recs = generate_cases(p["counts"], p["seed"])
        shares = fee_shares([r.case_type for r in recs], name)
        cases = [CaseInput(r.case_type, r.stage, r.filed_date, r.projected_fee, r.jurisdiction, r.mdl_docket,
                           fee_share=s, common_benefit_share=Decimal("0.2") if r.mdl_docket else Decimal(0))
                 for r, s in zip(recs, shares)]
        vals = value_portfolio(cases, LookupTransitionModel()).case_valuations
        with_cap = dict(terms.concentration_limits, per_mdl=Decimal("0.25"))
        a = compute_borrowing_base(cases, vals, advance_rates=terms.advance_rates,
                                   concentration_limits=terms.concentration_limits,
                                   commitment=terms.commitment, outstanding=terms.outstanding)
        b = compute_borrowing_base(cases, vals, advance_rates=terms.advance_rates, concentration_limits=with_cap,
                                   commitment=terms.commitment, outstanding=terms.outstanding)
        assert a.borrowing_base == b.borrowing_base
