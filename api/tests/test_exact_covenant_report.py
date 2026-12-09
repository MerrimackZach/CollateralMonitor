"""Tests for the exact covenant report (needs the seeded database)."""
from decimal import Decimal

from app.exact_covenant_report import build_report, compare_firm, main

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def test_exact_is_never_below_the_lower_bound(session):
    for name in DEMO_FIRMS:
        firm = compare_firm(session, name, n_scenarios=2_000)
        assert [r.setting for r in firm.rows] == ["Independent", "Moderate", "High"]
        for r in firm.rows:
            assert r.exact >= r.lower_bound


def test_todays_counted_value_matches_the_api(client, session):
    # The report's "today" figures must be the borrowing base the API reports.
    for name in DEMO_FIRMS:
        api = client.get(f"/firms/{firm_id_named(client, name)}/borrowing-base").json()
        firm = compare_firm(session, name, n_scenarios=200)
        assert firm.counted_value == Decimal(api["counted_value"])
        assert firm.present_value == Decimal(api["total_present_value"])


def test_report_has_a_table_for_every_demo_firm(session):
    report = build_report(session, n_scenarios=500)
    for name in DEMO_FIRMS:
        assert f"## {name}" in report
    assert report.count("| High |") == 3


def test_report_can_be_saved_to_a_file(tmp_path, capsys):
    path = tmp_path / "exact_covenant.md"
    main(["--write", str(path)], n_scenarios=200)
    assert path.read_text().startswith("# Exact covenant test")
    assert f"wrote {path}" in capsys.readouterr().out
