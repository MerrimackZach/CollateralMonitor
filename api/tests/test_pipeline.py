"""Tests for the data pipeline (MDL tracker step 5): a fake JPML site and fake PDFs, no network."""
from datetime import date

import mdl_momentum as mm
import pandas as pd
import pytest

import app.pipeline as pipeline
import app.pipeline_routes as pipeline_routes
import app.public_data_pdf as pdf_module

COUNTS = """report_date,mdl,litigation,pending,total
2025-09-02,2738,Johnson & Johnson Talcum Powder Products Liability Litigation,60000,70000
2025-09-02,2741,Roundup Products Liability Litigation,4400,5100
2026-08-03,2738,Johnson & Johnson Talcum Powder Products Liability Litigation,68914,80000
2026-08-03,2741,Roundup Products Liability Litigation,3932,5300
"""
BASE = "https://www.jpml.uscourts.gov/sites/jpml/files/"
CURRENT = '<a href="/sites/jpml/files/Pending_MDL_Dockets_By_Actions_Pending-October-1-2026.pdf">Oct</a>'
ARCHIVE = (f'<a href="{BASE}Pending_MDL_Dockets_By_Actions_Pending-September-1-2026.pdf">Sep</a>'
           f'<a href="{BASE}Pending_MDL_Dockets_By_Actions_Pending-August-3-2026.pdf">Aug</a>')


def report_lines(day: date, talc: int, roundup: int, summary_pending: int | None = None) -> list[str]:
    """The text of a small JPML report, as jpml_parse reads it: two MDL rows and the summary lines."""
    big_pending = summary_pending if summary_pending is not None else talc + roundup
    return [
        f"Report Date: {day.month}/{day.day}/{day.year}",
        f"NJ Michael A. Shipp (U.S. District Judge) MDL -2738   IN RE: Johnson & Johnson Talcum Powder "
        f"Products Liability Litigation {talc:,} 81,000",
        f"CAN Vince Chhabria (U.S. District Judge) MDL -2741   IN RE: Roundup Products Liability Litigation "
        f"{roundup:,} 5,320",
        f"2 MDLs with 1,000 or more Pending Actions 10.00% {big_pending:,} 90.00%",
        "2 MDLs with 1,000 or more Actions 20.00% 86,320 95.00%",
    ]


class FakeSite:
    """Serves the two report pages and the PDFs; records what was asked for."""

    def __init__(self, current=CURRENT, archive=ARCHIVE, fail=False):
        self.pages = {pipeline.PAGES[0]: current, pipeline.PAGES[1]: archive}
        self.fail, self.asked = fail, []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if self.fail:
            raise OSError("network unreachable")
        return self.pages[url].encode() if url in self.pages else b"%PDF-fake"


def reader(bad: bool = False):
    def read(path):
        day = date.fromisoformat(path.stem.removeprefix("jpml_"))
        talc = 69500 if day.month == 9 else 70100
        roundup = 3900 if day.month == 9 else 4300  # October: Roundup stops shrinking
        return report_lines(day, talc, roundup, summary_pending=1 if bad else None)
    return read


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "jpml_mdl_counts.csv").write_text(COUNTS)
    table, series = mm.momentum(mm.load_counts(output / "jpml_mdl_counts.csv"), ["2738", "2741"])
    table.to_csv(output / "mdl_momentum.csv", index=False)  # the committed results, before any refresh
    series.to_csv(output / "mdl_momentum_series.csv", index=False)
    monkeypatch.setattr(pdf_module, "OUTPUT", output)
    monkeypatch.setattr(pipeline, "LIVE_DIR", tmp_path / "live")
    monkeypatch.setitem(pipeline._state, "status", "idle")
    return tmp_path


def test_find_reports_reads_absolute_relative_and_suffixed_links():
    html = (CURRENT + ARCHIVE
            + '<a href="/files/pending_mdl_dockets_by_actions_pending-Jul-15-2022_0.pdf">x</a>'
            + '<a href="/files/Pending_MDL_Dockets_By_Actions_Pending-Smarch-1-2026.pdf">bad month</a>')
    found = pipeline.find_reports(html)
    assert sorted(found) == [date(2022, 7, 15), date(2026, 8, 3), date(2026, 9, 1), date(2026, 10, 1)]
    assert found[date(2026, 10, 1)] == BASE + "Pending_MDL_Dockets_By_Actions_Pending-October-1-2026.pdf"


def test_refresh_adds_the_new_reports(folders):
    site = FakeSite()
    state = pipeline.run_refresh(get=site, read_lines=reader())
    assert (state["status"], state["progress"]) == ("done", 1.0)
    assert state["new_reports"] == ["2026-09-01", "2026-10-01"]
    assert state["message"] == "Added 2 reports, newest Oct 1, 2026"
    live = folders / "live"
    assert sorted(p.name for p in (live / "raw").iterdir()) == ["jpml_2026-09-01.pdf", "jpml_2026-10-01.pdf"]
    counts = pd.read_csv(live / "jpml_mdl_counts.csv", dtype={"mdl": str})
    assert sorted(counts["report_date"].unique()) == ["2025-09-02", "2026-08-03", "2026-09-01", "2026-10-01"]
    momentum = pd.read_csv(live / "mdl_momentum.csv", dtype={"mdl": str}).set_index("mdl")
    assert momentum.loc["2738", "pending"] == 70100 and momentum.loc["2738", "report_date"] == "2026-10-01"
    assert pipeline.read_saved()["latest_report"] == "2026-10-01"
    assert pipeline.counts_path() == live / "jpml_mdl_counts.csv"  # the tracker now reads the live copy
    assert pd.read_csv(folders / "output" / "jpml_mdl_counts.csv")["report_date"].nunique() == 2  # untouched


def test_refresh_lists_label_changes_and_remembers_the_run(folders):
    state = pipeline.run_refresh(get=FakeSite(), read_lines=reader())
    # Talc stays Growing; Roundup goes from -10.6% (Shrinking) to -2.3% over the year (Flat)
    assert state["changes"] == [{"mdl": "2741", "name": "Roundup", "label_from": "Shrinking", "label_to": "Flat",
                                 "lane_from": "Winding down", "lane_to": "Mature"}]
    last = pipeline.read_saved()["last_run"]
    assert (last["status"], last["new_reports"], last["changes"]) == ("done", ["2026-09-01", "2026-10-01"],
                                                                     state["changes"])
    again = pipeline.run_refresh(get=FakeSite(), read_lines=reader())  # nothing new the second time
    assert again["changes"] == [] and pipeline.read_saved()["last_run"]["new_reports"] == []


def test_a_failed_run_is_remembered_but_last_checked_stays(folders):
    pipeline.run_refresh(get=FakeSite(current="", archive=""), read_lines=reader())  # a good check
    checked = pipeline.read_saved()["checked_at"]
    pipeline.run_refresh(get=FakeSite(fail=True), read_lines=reader())
    saved = pipeline.read_saved()
    assert saved["last_run"]["status"] == "error" and "network unreachable" in saved["last_run"]["message"]
    assert saved["checked_at"] == checked  # "last checked" means the last check that worked


def test_no_new_report_downloads_nothing(folders):
    only_sep = f'<a href="{BASE}Pending_MDL_Dockets_By_Actions_Pending-September-1-2026.pdf">Sep</a>'
    state = pipeline.run_refresh(get=FakeSite(current=only_sep, archive=""), read_lines=reader())
    assert state["new_reports"] == ["2026-09-01"]
    site = FakeSite(current=only_sep, archive="")  # the same pages again: nothing new
    state = pipeline.run_refresh(get=site, read_lines=reader())
    assert (state["status"], state["new_reports"]) == ("done", [])
    assert state["message"] == "No new report since Sep 1, 2026"
    assert not any(u.endswith(".pdf") for u in site.asked)


def test_a_report_that_fails_its_own_check_writes_nothing(folders):
    state = pipeline.run_refresh(get=FakeSite(), read_lines=reader(bad=True))
    assert state["status"] == "error" and "report says" in state["error"]
    assert not (folders / "live" / "jpml_mdl_counts.csv").exists()
    assert not (folders / "live" / "mdl_momentum.csv").exists()


def test_a_network_failure_is_reported_and_keeps_the_old_data(folders):
    state = pipeline.run_refresh(get=FakeSite(fail=True), read_lines=reader())
    assert state["status"] == "error" and "network unreachable" in state["message"]
    assert pipeline.counts_path() == folders / "output" / "jpml_mdl_counts.csv"


@pytest.mark.parametrize("age, status", [(44, "fresh"), (45, "aging"), (89, "aging"), (90, "stale")])
def test_freshness_follows_the_publishing_cadence(age, status):
    today = date(2026, 12, 16)
    fill, got = pipeline.freshness(date.fromordinal(today.toordinal() - age), "monthly", today)
    assert got == status and 0 < fill <= 1
    assert pipeline.freshness(None, None, today) == (1.0, "reference")


def test_endpoints_run_a_refresh_and_the_tracker_follows(client, monkeypatch, folders):
    monkeypatch.setattr(pipeline_routes, "BACKGROUND", False)
    monkeypatch.setattr(pipeline, "fetch", FakeSite())
    monkeypatch.setattr(pipeline, "READ_LINES", reader())
    body = client.get("/public/pipeline").json()
    by_id = {s["id"]: s for s in body["sources"]}
    assert list(by_id) == ["jpml", "idb", "tables", "courts", "demo"]
    assert by_id["jpml"]["count"] == "2 reports" and by_id["jpml"]["as_of"] == "2026-08-03"
    assert by_id["demo"]["count"] == "693 cases" and by_id["demo"]["detail"] == "3 firms"
    assert body["refresh"]["status"] == "idle"

    reply = client.post("/public/pipeline/refresh")
    assert reply.status_code == 202 and reply.json()["status"] == "done"
    assert reply.json()["latest_report"] == "2026-10-01"
    last = client.get("/public/pipeline").json()["refresh"]["last_run"]
    assert last["new_reports"] == ["2026-09-01", "2026-10-01"] and last["changes"][0]["mdl"] == "2741"
    assert client.get("/public/pipeline").json()["sources"][0]["count"] == "4 reports"
    tracker = client.get("/public/mdl-tracker").json()
    assert tracker["data_source"] == "live" and tracker["latest_report"] == "2026-10-01"
