"""Tests for validation/mdl_profiles.py (Analysis B of the part-2 plan)."""

from datetime import date

import idb_analysis as ia
import mdl_profiles as mp
import pandas as pd
import pytest


def record(**overrides) -> dict:
    """A product-liability case filed straight into MDL 2885 on 2022-01-03, still pending."""
    base = {"DISTRICT": "29", "NOS": "365.0", "ORIGIN": "13.0", "CLASSACT": "-8.0", "DISP": "-8.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "2885", "STATUSCD": "S", "FILEDATE": "2022-01-03",
            "TERMDATE": "1900-01-01", "TDATEUSE": ""}
    return {**base, **overrides}


def ended(days: int, disp: str, **overrides) -> dict:
    end = pd.Timestamp("2022-01-03") + pd.Timedelta(days=days)
    return record(STATUSCD="L", DISP=disp, TERMDATE=end.date().isoformat(),
                  TDATEUSE=end.replace(day=1).date().isoformat(), **overrides)


def cases() -> pd.DataFrame:
    rows = (
        [ended(365, "12.0") for _ in range(3)]  # 2885: three late voluntary dismissals at a year
        + [ended(30, "18.0")]  # and one paper closure
        + [record(DISTRICT="12", MDLDOCK="02738") for _ in range(3)]  # 2738: three cases, all still open
        + [record(MDLDOCK="3140")]  # a one-case MDL: below the threshold
        + [record(ORIGIN="6.0", MDLDOCK="-8")]  # in an MDL by origin, no docket number
    )
    return ia.clean(pd.DataFrame(rows).replace("", None))


JPML = pd.DataFrame({"litigation": ["3M Earplug", "Talc"], "jpml_date": ["2026-08-03", "2026-08-03"],
                     "jpml_pending": [100, 900], "jpml_total": [1000, 1000]}, index=["2885", "2738"])


def test_typical_counts_unreached_medians_as_slowest():
    assert mp.typical(pd.Series([10.0, None, 30.0])) == 30.0
    assert mp.typical(pd.Series([None, None, 5.0])) is None
    assert mp.typical(pd.Series([10.0, 20.0])) == 20.0  # median_high: the slower middle MDL, not an average
    assert mp.typical(pd.Series([], dtype=float)) is None


def test_jpml_latest_report_per_mdl(tmp_path):
    assert mp.jpml_latest(tmp_path / "missing.csv").empty
    path = tmp_path / "jpml.csv"
    pd.DataFrame({"report_date": ["2026-08-03", "2025-01-02"], "mdl": ["2885", "02885"],
                  "litigation": ["IN RE: 3M Earplug", "IN RE: 3M"], "pending": [10, 50], "total": [100, 90]}
                 ).to_csv(path, index=False)
    latest = mp.jpml_latest(path)
    assert latest.loc["2885", "litigation"] == "IN RE: 3M Earplug" and latest.loc["2885", "jpml_pending"] == 10


def test_evaluate_profiles_each_mdl():
    profiles, curves, summary = mp.evaluate(cases(), jpml=JPML, min_cases=3, names={"12": "D. New Jersey"})
    p = profiles.set_index("mdl")
    assert list(p.index) == ["2885", "2738"]  # biggest first; 3140 has too few cases
    earplug, talc = p.loc["2885"], p.loc["2738"]
    assert (earplug["litigation"], earplug["cases"], earplug["resolved"]) == ("3M Earplug", 4, 4)
    assert earplug["median_months"] == pytest.approx(12.0, abs=0.05)
    assert (earplug["narrow_recovery"], earplug["paper_closures"]) == (0.75, 0.25)
    assert (earplug["main_ending"], earplug["main_ending_share"]) == ("voluntary dismissal", 0.75)
    assert earplug["jpml_resolved_share"] == 0.9
    assert pd.isna(talc["median_months"]) and talc["open_at_36_months"] == 1.0 and talc["resolved"] == 0
    assert talc["court"] == "12 D. New Jersey" and earplug["court"] == "district 29"  # no name given for 29
    assert summary["no_docket"] == 1 and summary["smaller_mdls"] == 1 and summary["mdls"] == 2
    assert summary["typical"]["median_months"] is None  # of two MDLs, the slower one never reached half
    assert set(curves["mdl"]) == {"2885", "2738"} and len(curves) == 2 * len(mp.CURVE_MONTHS)
    assert curves[curves["mdl"].eq("2738")]["share_open"].eq(1.0).all()


def test_markdown_and_main(tmp_path, monkeypatch, capsys):
    slim = tmp_path / "slim.csv.gz"
    raw = [ended(365, "13.0", MDLDOCK="2885") for _ in range(600)]
    pd.DataFrame(raw).to_csv(slim, index=False)
    for name, value in {"DOC": "doc.md", "PROFILES": "profiles.csv", "CURVES": "curves.csv",
                        "JPML": "missing_jpml.csv"}.items():
        monkeypatch.setattr(mp, name, tmp_path / value)
    assert mp.main(tmp_path / "missing.csv.gz") == 1
    assert mp.main(slim, today=date(2026, 12, 13)) == 0
    text = (tmp_path / "doc.md").read_text()
    assert "on 2026-12-13" in text and "## The typical MDL" in text
    assert "| Median months to resolution | 12.0 | 12.0 | 52.9 |" in text
    assert "| 2885 | not in the JPML reports |" in text and "nan" not in text
    out = capsys.readouterr().out
    assert "MDL names will be missing" in out and "wrote docs/doc.md" in out
