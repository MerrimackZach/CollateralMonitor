"""Net fees, step 2a: the new column, the mdl_assessments table, the loader and the API (database)."""
from decimal import Decimal

from sqlalchemy import select
from test_api import CASE, new_case, new_firm

from app.models import Case, Firm, MdlAssessment
from app.services import COMMON_BENEFIT_DEFAULT, load_case_inputs
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio


def test_every_case_keeps_its_whole_fee_until_step_2b(session):
    assert COMMON_BENEFIT_DEFAULT == 0
    assert set(session.scalars(select(Case.fee_share))) == {Decimal(1)}
    for firm in session.scalars(select(Firm)):
        for c in load_case_inputs(session, firm.name):
            assert c.net_fee == c.projected_fee


def test_an_assessment_touches_only_its_mdl(session):
    firm, docket = session.execute(
        select(Firm, Case.mdl_docket).join(Case, Case.firm_id == Firm.id).where(Case.mdl_docket.is_not(None))
    ).first()
    before = load_case_inputs(session, firm.name)
    session.add(MdlAssessment(docket=docket, common_benefit_share=Decimal("0.2"), source="test"))
    session.flush()
    after = load_case_inputs(session, firm.name)
    for b, a in zip(before, after):
        assert a.common_benefit_share == (Decimal("0.2") if b.mdl_docket == docket else 0)
    model = LookupTransitionModel()
    assert value_portfolio(after, model).total_present_value < value_portfolio(before, model).total_present_value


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
