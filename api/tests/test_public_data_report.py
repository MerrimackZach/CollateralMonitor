"""Tests for the public-data revaluation report (needs the seeded database)."""
from datetime import date
from decimal import Decimal

import app.public_data_report as report_module
from app.public_data_report import MODEL, build_report, firm_results, main
from engine.public_scenarios import PublicInputs, build_scenarios

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")
INPUTS = PublicInputs(
    recovery={"pi": Decimal("0.608"), "class_action": Decimal("0.421"), "mass_tort": Decimal("0.602")},
    median_months={"pi": {"filed": Decimal("12.3")}, "class_action": {}, "mass_tort": {"filed": Decimal("25.0")}},
    typical_mdl_recovery=Decimal("0.308"),
)


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def test_current_scenario_matches_the_api(client, session):
    scenarios = build_scenarios(INPUTS, MODEL)
    for name in DEMO_FIRMS:
        api = client.get(f"/firms/{firm_id_named(client, name)}/borrowing-base").json()
        current = firm_results(session, name, scenarios)[0]
        assert current.scenario == "Current model"
        assert current.present_value == Decimal(api["total_present_value"])
        assert current.counted_value == Decimal(api["counted_value"])


def test_report_has_every_demo_firm(session):
    report = build_report(session, INPUTS, as_of=date(2026, 12, 13))
    assert "on 2026-12-13" in report and "## Inputs" in report
    for name in DEMO_FIRMS:
        assert f"## {name}" in report
    assert report.count("| Typical-MDL recovery for mass torts |") >= len(DEMO_FIRMS)


def test_report_can_be_saved_to_a_file(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(report_module, "load_public_inputs", lambda folder: INPUTS)
    path = tmp_path / "public_data_revaluation.md"
    main(["--write", str(path)])
    assert path.read_text().startswith("# Public data: what the differences cost (Analysis C)")
    assert f"wrote {path}" in capsys.readouterr().out
