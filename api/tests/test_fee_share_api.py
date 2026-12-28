"""Net fees, step 2a: the new column, the mdl_assessments table, the loader and the API (database)."""
from decimal import Decimal

from sqlalchemy import select
from test_api import CASE, new_case, new_firm

from app.models import Case, Firm, MdlAssessment
from app.services import COMMON_BENEFIT_DEFAULT, load_case_inputs
from app.synthetic import PROFILES, fee_shares
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio


def test_demo_cases_carry_the_plans_shares(session):
    """Step 2b: the seed gives each demo case its share from the plan; MDL cases lose 20% of the fee."""
    assert COMMON_BENEFIT_DEFAULT == Decimal("0.20")
    for name in PROFILES:
        cases = load_case_inputs(session, name)
        assert [c.fee_share for c in cases] == fee_shares([c.case_type for c in cases], name)
        for c in cases:
            assert c.common_benefit_share == (Decimal("0.20") if c.mdl_docket else 0)
            assert c.net_fee == c.projected_fee * c.fee_share * (1 - c.common_benefit_share)
        assert {c.fee_share for c in cases if c.case_type == "class_action"} == {Decimal("0.4")}


def test_an_assessment_touches_only_its_mdl(session):
    firm, docket = session.execute(
        select(Firm, Case.mdl_docket).join(Case, Case.firm_id == Firm.id).where(Case.mdl_docket.is_not(None))
    ).first()
    before = load_case_inputs(session, firm.name)
    session.add(MdlAssessment(docket=docket, common_benefit_share=Decimal("0.2"), source="test"))
    session.flush()
    after = load_case_inputs(session, firm.name)
    session.execute(MdlAssessment.__table__.update().values(common_benefit_share=Decimal("0.3")))
    session.flush()
    higher = load_case_inputs(session, firm.name)
    for b, a in zip(before, after):  # an order's own share replaces the default for its MDL only
        assert a.common_benefit_share == (Decimal("0.2") if b.mdl_docket == docket else b.common_benefit_share)
    model = LookupTransitionModel()
    assert value_portfolio(higher, model).total_present_value < value_portfolio(after, model).total_present_value


def test_api_sets_and_returns_the_fee_share(client):
    firm = new_firm(client)
    whole = client.get(f"/firms/{firm}/cases/{new_case(client, firm)}").json()
    assert Decimal(whole["fee_share"]) == 1
    case = new_case(client, firm, fee_share="0.6667")
    assert Decimal(client.get(f"/firms/{firm}/cases/{case}").json()["fee_share"]) == Decimal("0.6667")
    r = client.patch(f"/firms/{firm}/cases/{case}", json={"fee_share": "0.5"})
    assert r.status_code == 200 and Decimal(r.json()["fee_share"]) == Decimal("0.5")
    for bad in ("0", "1.5", "-0.1"):
        assert client.post(f"/firms/{firm}/cases", json={**CASE, "fee_share": bad}).status_code == 422
