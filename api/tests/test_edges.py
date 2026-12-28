"""Edge-case tests that close the gaps found by the coverage report."""
import hashlib

import numpy as np
import pytest
from sqlalchemy import func, select, text

from app.deps import get_session
from app.models import Case, Firm
from app.services import load_case_inputs
from app.synthetic import ANCHOR_DATE, FEE_RANGES, MDLS, PROFILES, generate_cases
from engine.simulation import SimCase, simulate_case

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")


def alpha_id(client):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == "Demo Firm Alpha")


def firm_without_facility(session) -> int:
    """The API always creates a facility, so this one goes in directly."""
    firm = Firm(name="No Facility Firm", state="NY")
    session.add(firm)
    session.flush()
    return firm.id


# --- firms with no credit facility ---

def test_analytics_that_need_a_facility_return_409(client, session):
    fid = firm_without_facility(session)
    for path in ("borrowing-base", "simulation"):
        r = client.get(f"/firms/{fid}/{path}")
        assert r.status_code == 409
        assert "no facility" in r.json()["detail"]


def test_valuation_does_not_need_a_facility(client, session):
    fid = firm_without_facility(session)
    r = client.get(f"/firms/{fid}/valuation")
    assert r.status_code == 200
    assert r.json()["case_count"] == 0


def test_updating_a_missing_facility_returns_409(client, session):
    fid = firm_without_facility(session)
    r = client.patch(f"/firms/{fid}/facility", json={"outstanding_balance": "0"})
    assert r.status_code == 409


def test_firm_without_facility_shows_null_facility(client, session):
    fid = firm_without_facility(session)
    body = client.get(f"/firms/{fid}").json()
    assert body["facility"] is None
    assert body["case_count"] == 0


# --- plumbing ---

def test_get_session_yields_a_working_session():
    generator = get_session()
    db = next(generator)
    assert db.execute(text("select 1")).scalar() == 1
    generator.close()


def test_loading_an_unknown_firm_raises(session):
    with pytest.raises(ValueError, match="No firm named"):
        load_case_inputs(session, "Nobody")


# --- case list: filters and paging agree with the full list ---

def test_case_filters_and_paging_agree_with_the_full_list(client):
    alpha = alpha_id(client)
    url = f"/firms/{alpha}/cases"
    everything = client.get(url, params={"limit": 500}).json()
    assert len(everything) == 73

    stage = everything[0]["stage"]
    r = client.get(url, params={"stage": stage, "limit": 500})
    assert {c["id"] for c in r.json()} == {
        c["id"] for c in everything if c["stage"] == stage
    }

    jurisdiction = everything[0]["jurisdiction"]
    r = client.get(url, params={"jurisdiction": jurisdiction, "limit": 500})
    assert {c["id"] for c in r.json()} == {
        c["id"] for c in everything if c["jurisdiction"] == jurisdiction
    }

    page1 = client.get(url, params={"limit": 5}).json()
    page2 = client.get(url, params={"limit": 5, "offset": 5}).json()
    assert page1 + page2 == everything[:10]


# --- simulation with a fee range (the engine supports it; the adapter does not use it yet) ---

def test_fee_range_gives_varying_fees():
    case = SimCase("c", 1.0, 2.0, 100_000.0, 200_000.0, 400_000.0)
    values = simulate_case(case, 5_000, np.random.default_rng(1), 0.12)
    assert (values > 0).all()
    assert values.max() <= 400_000.0  # discounting can only shrink a fee
    assert len(np.unique(values)) > 1  # fees really do vary


# --- synthetic data generator ---

def test_generate_cases_is_deterministic():
    counts = {"mass_tort": 5, "class_action": 2, "pi": 3}
    a = generate_cases(counts, seed=7)
    b = generate_cases(counts, seed=7)
    assert a == b
    assert len(a) == 10
    assert generate_cases(counts, seed=8) != a


def test_generated_fees_stay_inside_their_ranges():
    cases = generate_cases({"mass_tort": 50, "class_action": 20, "pi": 50}, seed=1)
    for c in cases:
        low, high = FEE_RANGES[c.case_type]
        assert low <= float(c.projected_fee) <= high
        assert c.filed_date <= ANCHOR_DATE


# --- report scripts: they run and print every firm ---

def test_value_report_prints_every_firm(capsys):
    from app import value_report

    value_report.main()
    out = capsys.readouterr().out
    for name in DEMO_FIRMS:
        assert name in out
    assert "3,227,534" in out  # Alpha's present value with net fees and maturity ($7,397,850 before)


def test_borrowing_report_prints_covenant_status(capsys):
    from app import borrowing_report

    borrowing_report.main()
    out = capsys.readouterr().out
    for name in DEMO_FIRMS:
        assert name in out
    assert "1.44x" in out  # Bravo's coverage ratio with net fees, the resized loan and maturity (2.67x before)


def test_simulation_report_prints_each_correlation_setting(capsys):
    from app import simulation_report

    simulation_report.main()
    out = capsys.readouterr().out
    for name in DEMO_FIRMS:
        assert name in out
    for label in ("independent", "moderate", "high"):
        assert label in out


# --- seed: safe to re-run ---

def test_rerunning_seed_changes_nothing(session):
    from app.seed import seed

    def counts():
        return (
            session.scalar(select(func.count()).select_from(Firm)),
            session.scalar(select(func.count()).select_from(Case)),
        )

    before = counts()
    seed()
    assert counts() == before


# Fingerprints of every field except mdl_docket for the three demo firms, taken from the
# generator before MDLs were added (Dec 15). Adding MDLs must not change a single case.
FINGERPRINTS = {
    "Demo Firm Alpha": "2067fb6395a3714e",
    "Demo Firm Bravo": "7e82c94bdab7873c",
    "Demo Firm Charlie": "f6587de9a6fc08db",
}


def test_adding_mdls_left_every_demo_case_unchanged():
    for name, profile in PROFILES.items():
        rows = [(c.case_type, c.stage, c.filed_date.isoformat(), str(c.projected_fee), c.jurisdiction)
                for c in generate_cases(profile["counts"], seed=profile["seed"])]
        assert hashlib.sha256(repr(rows).encode()).hexdigest()[:16] == FINGERPRINTS[name]


def test_mass_torts_get_an_mdl_and_other_cases_do_not():
    cases = generate_cases({"mass_tort": 400, "class_action": 20, "pi": 50}, seed=1)
    known = {d for d, _ in MDLS}
    assert all(c.mdl_docket in known for c in cases if c.case_type == "mass_tort")
    assert all(c.mdl_docket is None for c in cases if c.case_type != "mass_tort")
    in_mdl = sum(c.mdl_docket is not None for c in cases if c.case_type == "mass_tort") / 400
    assert 0.78 < in_mdl < 0.92  # about 85%: the weights leave 15% outside any MDL
    assert abs(sum(w for _, w in MDLS) - 1) < 1e-9
