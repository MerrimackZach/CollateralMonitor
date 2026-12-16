"""Tests for MDL dockets on cases (MDL tracker, step 1)."""


def firm_id(client, name="Demo Firm Alpha"):
    return next(f["id"] for f in client.get("/firms").json() if f["name"] == name)


def test_seeded_mass_torts_carry_an_mdl(client):
    fid = firm_id(client)
    cases = client.get(f"/firms/{fid}/cases", params={"limit": 500}).json()
    mass = [c for c in cases if c["case_type"] == "mass_tort"]
    assert sum(c["mdl_docket"] is not None for c in mass) > len(mass) / 2
    assert all(c["mdl_docket"] is None for c in cases if c["case_type"] != "mass_tort")


def test_a_new_mass_tort_can_name_its_mdl(client):
    fid = firm_id(client)
    body = {"case_type": "mass_tort", "stage": "filed", "filed_date": "2025-06-01",
            "projected_fee": "40000", "jurisdiction": "NJ", "mdl_docket": "2738"}
    reply = client.post(f"/firms/{fid}/cases", json=body)
    assert reply.status_code == 201
    assert reply.json()["mdl_docket"] == "2738"


def test_only_mass_torts_have_an_mdl(client):
    fid = firm_id(client)
    body = {"case_type": "pi", "stage": "filed", "filed_date": "2025-06-01",
            "projected_fee": "40000", "jurisdiction": "NJ", "mdl_docket": "2738"}
    assert client.post(f"/firms/{fid}/cases", json=body).status_code == 422
    body.update(case_type="mass_tort", mdl_docket="talc")  # dockets are numbers
    assert client.post(f"/firms/{fid}/cases", json=body).status_code == 422


def test_listed_cases_carry_their_mdl_for_the_compare_button(client):
    fid = firm_id(client, "Demo Firm Bravo")
    top = client.get(f"/firms/{fid}/concentration").json()["top_cases"]
    oldest = client.get(f"/firms/{fid}/aging").json()["oldest_cases"]
    assert all("mdl_docket" in c for c in top + oldest)
    assert any(c["mdl_docket"] for c in oldest if c["case_type"] == "mass_tort")
