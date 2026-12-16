"""Tests for GET /public/mdl-tracker (MDL tracker step 3; needs the seeded database)."""
import os
from decimal import Decimal

import pytest

import app.pipeline as pipeline
import app.public_data_pdf as pdf_module

ROWS = """mdl,litigation,report_date,pending,total,share_pending,year_ago_date,pending_year_ago,change,change_pct,label,lane,first_listed,in_first_report
2738,Johnson & Johnson Talcum Powder Products Liability Litigation,2026-08-03,1300,1700,0.7647,2025-09-02,1000,300,0.3,Fast,Growing,2022-05-16,True
9999,Made-Up Widget Products Liability Litigation,2026-08-03,800,800,1.0,2025-09-02,,,,New,Emerging,2026-08-03,False
3060,Hair Relaxer Marketing and Products Liability Litigation,2026-08-03,600,700,0.8571,2025-09-02,550,50,0.0909,Flat,Mature,2023-03-16,False
"""
SERIES = """mdl,report_date,pending
2738,2025-09-02,1000
2738,2026-08-03,1300
3060,2025-09-02,550
3060,2026-08-03,600
9999,2026-08-03,800
"""
PROFILES = """mdl,litigation,court,cases,resolved,median_months,open_at_36_months,narrow_recovery,paper_closures,main_ending,main_ending_share,jpml_date,jpml_resolved_share
2738,Talc,3 D. New Jersey,5000,400,,0.95,0.06,0.1,settled,0.5,2026-08-03,0.2
"""


@pytest.fixture
def output(monkeypatch, tmp_path):
    (tmp_path / "mdl_momentum.csv").write_text(ROWS)
    (tmp_path / "mdl_momentum_series.csv").write_text(SERIES)
    (tmp_path / "mdl_profiles.csv").write_text(PROFILES)
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path)
    monkeypatch.setattr(pipeline, "LIVE_DIR", tmp_path / "live")  # ignore any real refresh
    return tmp_path


def firm_id(client, name):
    return next(f["id"] for f in client.get("/firms").json() if f["name"] == name)


def test_tracker_without_a_firm(client, output):
    body = client.get("/public/mdl-tracker").json()
    assert (body["latest_report"], body["year_ago_report"]) == ("2026-08-03", "2025-09-02")
    assert body["report_dates"] == ["2025-09-02", "2026-08-03"]
    assert (body["mdls_tracked"], body["pending_total"], body["change_total"]) == (3, 2700, 350)
    assert body["firm_id"] is None and body["firm_share_in_mdls"] is None
    talc, widget, hair = body["rows"]
    assert talc["short_name"] == "Johnson & Johnson Talcum Powder"
    assert (talc["court"], talc["recovery"], talc["recovery_cases"]) == ("3 D. New Jersey", 0.06, 400)
    assert talc["series"] == [1000, 1300]
    assert widget["series"] == [None, 800]  # not listed a year earlier
    assert widget["change"] is None and widget["recovery"] is None and widget["court"] is None
    assert (hair["label"], hair["lane"]) == ("Flat", "Mature")
    assert all(r["firm_cases"] == 0 and r["firm_share"] == 0 for r in body["rows"])
    assert body["plan"] == "docs/mdl_tracker_plan.md"


def test_firm_exposure_adds_up(client, output):
    fid = firm_id(client, "Demo Firm Bravo")
    body = client.get("/public/mdl-tracker", params={"firm_id": fid}).json()
    total = Decimal(client.get(f"/firms/{fid}/valuation").json()["total_present_value"])
    assert Decimal(body["firm_value_total"]) == total
    rows = {r["mdl"]: r for r in body["rows"]}
    assert rows["2738"]["firm_cases"] == 45 and rows["3060"]["firm_cases"] == 34  # from the seeded MDLs
    assert rows["9999"]["firm_cases"] == 0
    tracked = sum(r["firm_share"] for r in body["rows"])
    assert tracked + body["firm_share_untracked"] == pytest.approx(body["firm_share_in_mdls"])
    assert 0 < body["firm_share_in_mdls"] < 1  # mass torts in MDLs, not the whole firm
    for r in body["rows"]:
        assert r["firm_share"] == pytest.approx(float(Decimal(r["firm_value"]) / total))


def test_a_rewritten_file_is_picked_up(client, output):
    assert client.get("/public/mdl-tracker").json()["rows"][0]["pending"] == 1300
    path = output / "mdl_momentum.csv"
    path.write_text(ROWS.replace(",1300,1700,", ",1400,1800,"))
    stamp = path.stat().st_mtime + 10
    os.utime(path, (stamp, stamp))  # a new modification time, as a refresh would give
    assert client.get("/public/mdl-tracker").json()["rows"][0]["pending"] == 1400


def test_missing_files_and_unknown_firm(client, output, monkeypatch, tmp_path_factory):
    assert client.get("/public/mdl-tracker", params={"firm_id": 999999}).status_code == 404
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path_factory.mktemp("empty"))
    reply = client.get("/public/mdl-tracker")
    assert reply.status_code == 503 and "mdl_momentum.py" in reply.json()["detail"]
