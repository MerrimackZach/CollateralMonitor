"""Tests for the cap limits and over-cap flags in the concentration reply."""
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import ConcentrationLimit, Facility, Firm

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def concentration(client, fid):
    r = client.get(f"/firms/{fid}/concentration")
    assert r.status_code == 200, r.text
    return r.json()


def stored_limit(session, fid, category):
    """The ConcentrationLimit row for one category of a firm's facility."""
    return session.scalar(
        select(ConcentrationLimit)
        .join(Facility, ConcentrationLimit.facility_id == Facility.id)
        .where(Facility.firm_id == fid, ConcentrationLimit.category == category)
    )


def by_name(groups):
    return {g["name"]: g for g in groups}


def test_seeded_limits_are_reported(client):
    body = concentration(client, firm_id_named(client, "Demo Firm Alpha"))
    assert body["limits"] == {
        "single_case": 0.10,
        "per_jurisdiction": 0.25,
        "per_mdl": 0.25,  # docs/borrowing_base_plan.md, rule 3
        "by_case_type": {"class_action": 0.60, "mass_tort": 0.60, "pi": 0.60},
    }


def test_mdl_shares_are_reported(client):
    body = concentration(client, firm_id_named(client, "Demo Firm Bravo"))
    mdls = body["by_mdl"]
    assert mdls and all(g["cap"] == 0.25 for g in mdls)
    # After net fees Bravo's largest MDL is about 6.6% of its value, well under the cap.
    assert max(g["share"] for g in mdls) < 0.25 and not any(g["over_cap"] for g in mdls)
    cases = client.get(f"/firms/{firm_id_named(client, 'Demo Firm Bravo')}/cases", params={"limit": 500}).json()
    assert sum(g["case_count"] for g in mdls) == sum(1 for c in cases if c["mdl_docket"])  # 209 of its 250 mass torts


def test_alpha_against_the_caps(client):
    # With net fees (docs/borrowing_base.md): class actions 48.4%, under the 60% cap (67.7% before,
    # when they counted at their whole fee); California 41.3%, over the 25% cap; New York 24.6%,
    # just under it (30.3% before); top three cases 19.1%, 19.0% and 10.2%, all over the 10% cap.
    body = concentration(client, firm_id_named(client, "Demo Firm Alpha"))
    assert by_name(body["by_case_type"])["class_action"]["over_cap"] is False
    jurisdictions = by_name(body["by_jurisdiction"])
    assert jurisdictions["CA"]["over_cap"] is True
    assert jurisdictions["NY"]["over_cap"] is False
    assert [c["over_cap"] for c in body["top_cases"][:3]] == [True, True, True]


@pytest.mark.parametrize("name", DEMO_FIRMS)
def test_flags_agree_with_shares_and_caps(client, name):
    body = concentration(client, firm_id_named(client, name))
    for groups in (body["by_case_type"], body["by_jurisdiction"]):
        for g in groups:
            assert g["over_cap"] == (g["cap"] is not None and g["share"] > g["cap"])
    single = body["limits"]["single_case"]
    for c in body["top_cases"]:
        assert c["over_cap"] == (c["share"] > single)


def test_limits_are_read_from_the_database(client, session):
    # Raise Alpha's jurisdiction cap to 50%. California (41.3% with net fees) is then under it.
    fid = firm_id_named(client, "Demo Firm Alpha")
    stored_limit(session, fid, "per_jurisdiction").max_share = Decimal("0.50")
    session.flush()  # send the change to the database inside this test's transaction

    body = concentration(client, fid)
    assert body["limits"]["per_jurisdiction"] == 0.50
    california = by_name(body["by_jurisdiction"])["CA"]
    assert california["cap"] == 0.50
    assert california["over_cap"] is False


def test_a_case_type_without_a_limit_has_no_cap(client, session):
    fid = firm_id_named(client, "Demo Firm Alpha")
    session.delete(stored_limit(session, fid, "class_action"))
    session.flush()

    body = concentration(client, fid)
    assert "class_action" not in body["limits"]["by_case_type"]
    class_actions = by_name(body["by_case_type"])["class_action"]
    assert class_actions["cap"] is None
    assert class_actions["over_cap"] is False


def test_firm_without_a_facility_has_no_limits(client, session):
    firm = Firm(name="No Facility Firm", state="NY")
    session.add(firm)
    session.flush()
    body = concentration(client, firm.id)
    assert body["limits"] is None
    assert body["by_case_type"] == []
