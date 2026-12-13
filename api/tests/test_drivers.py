"""Tests for validation/drivers.py (Analysis A of the part-2 plan)."""

from datetime import date

import compare_assumptions as ca
import drivers as dr
import idb_analysis as ia
import numpy as np
import pandas as pd
import pytest
import stages_recovery as sr


def record(**overrides) -> dict:
    """A settled personal-injury case filed 2022-01-03, ended a year later."""
    base = {"DISTRICT": "71", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
            "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    return {**base, **overrides}


def ended_after(days: int, **overrides) -> dict:
    end = pd.Timestamp("2022-01-03") + pd.Timedelta(days=days)
    return record(TERMDATE=end.date().isoformat(), TDATEUSE=end.replace(day=1).date().isoformat(), **overrides)


def pi_group(rows: list[dict]) -> pd.DataFrame:
    return ca.groups(ca.cohort(ia.clean(pd.DataFrame(rows))))["pi"]


def test_district_names_file(tmp_path):
    assert dr.district_names(tmp_path / "missing.csv") == {}
    (tmp_path / "names.csv").write_text("code,name\n3C,S.D. Florida\n07,E.D. New York\n")
    assert dr.district_names(tmp_path / "names.csv") == {"3C": "S.D. Florida", "07": "E.D. New York"}


def test_merge_small_levels():
    levels = pd.Series(["a"] * 5 + ["b"] * 2 + ["c"])
    assert dr.merge_small(levels, min_cases=3).tolist() == ["a"] * 5 + ["other"] * 3


def test_factor_labels():
    g = pi_group([
        record(NOS="350.0", ORIGIN="1.0", PROSE="0.0"),
        record(NOS="362.0", ORIGIN="2.0", PROSE="1.0", FILEDATE="2022-10-05"),
        record(NOS="360.0", ORIGIN="9.0", PROSE="-8.0"),
        record(ORIGIN="4.0", PROSE="3.0"),
    ])
    f = dr.factors(g, min_cases=1, names={"71": "N.D. California"})
    assert f["nos"].tolist() == ["350 motor vehicle", "362 medical malpractice", "360 other personal injury",
                                 "350 motor vehicle"]
    assert f["origin"].tolist() == ["original filing", "removed from state court", "reopened", "reopened"]
    assert f["pro_se"].tolist() == ["no", "yes", "unknown", "yes"]
    assert f["fy_filed"].tolist() == ["FY2022", "FY2023", "FY2022", "FY2022"]
    assert f["district"].eq("71 N.D. California").all()
    assert dr.factors(g, min_cases=1, names={})["district"].eq("district 71").all()  # no names file yet


def test_only_the_busiest_courts_keep_their_own_level():
    rows = [record(DISTRICT=f"{d:02d}") for d in range(12) for _ in range(12 - d)]  # court 00 busiest
    f = dr.factors(pi_group(rows), min_cases=1, names={})
    assert f["district"].nunique() == dr.TOP_DISTRICTS + 1
    assert set(f[f["district"].eq("other")].index) == set(pi_group(rows).index[-3:])  # courts 10 and 11


def test_narrow_recovery_matches_test_6():
    rows = [
        ended_after(400, DISP="13.0"), ended_after(60, DISP="12.0"), ended_after(400, DISP="12.0"),
        ended_after(400, DISP="6.0", JUDGMENT="2.0"), ended_after(400, DISP="6.0", JUDGMENT="1.0"),
    ]
    g = pi_group(rows)
    assert dr.narrow_recovered(g[g["resolved"]]).tolist() == [True, False, True, False, True]
    test6 = sr.recovery_tests(ca.cohort(ia.clean(pd.DataFrame(rows)))).set_index("case_type")
    assert dr.narrow_recovered(g[g["resolved"]]).mean() == pytest.approx(test6.loc["pi", "narrow_estimate"])


def test_level_table():
    rows = ([ended_after(round(6 * ca.MONTH_DAYS), NOS="350.0") for _ in range(4)]
            + [ended_after(round(30 * ca.MONTH_DAYS), NOS="362.0", DISP="12.0") for _ in range(4)])
    g = pi_group(rows)
    table = dr.level_table("pi", g, dr.factors(g, min_cases=1)).set_index(["factor", "level"])
    fast, slow = table.loc[("nos", "350 motor vehicle")], table.loc[("nos", "362 medical malpractice")]
    assert (fast["cases"], fast["median_months"], fast["narrow_recovery"]) == (4, 6.0, 1.0)
    assert (slow["median_months"], slow["share_voluntary_dismissal"], slow["share_settled"]) == (30.0, 1.0, 0.0)
    assert slow["open_at_36_months"] == 0.0 and table.loc[("pro_se", "no"), "cases"] == 8
    assert "share_transferred_or_remanded" not in table.columns


def test_design_uses_the_biggest_level_as_reference():
    f = pd.DataFrame({factor: ["x"] * 4 for factor in dr.FACTORS})
    f["nos"] = ["other", "other", "other", "a"]  # "other" is never the reference
    f["district"] = ["b", "b", "c", "c"]
    x, refs = dr.design(f)
    assert refs == {"nos": "a", "district": "b"}  # single-level factors are left out
    assert list(x.columns) == ["nos=other", "district=c"]
    assert x["district=c"].tolist() == [0.0, 0.0, 1.0, 1.0]
    f["fy_filed"] = ["FY2024", "FY2024", "FY2024", "FY2022"]
    assert dr.design(f)[1]["fy_filed"] == "FY2022"  # years compare with the first year


def test_cox_recovers_a_known_hazard_ratio():
    pytest.importorskip("lifelines")
    rng = np.random.default_rng(3)
    n = 4_000
    fast = rng.random(n) < 0.5
    t = rng.exponential(np.where(fast, 10.0, 20.0))  # "fast" cases resolve twice as quickly
    g = pd.DataFrame({"followed_months": np.minimum(t, 40.0), "resolved": t <= 40.0})
    f = pd.DataFrame({factor: "x" for factor in dr.FACTORS}, index=g.index)
    f["origin"] = np.where(fast, "fast", "slow")
    ratios = dr.cox("pi", g, f).set_index("level")
    ref = ratios[ratios["reference"]].index[0]
    other = "fast" if ref == "slow" else "slow"
    expected = 2.0 if ref == "slow" else 0.5
    assert ratios.loc[other, "hazard_ratio"] == pytest.approx(expected, rel=0.1)
    assert ratios.loc[other, "ratio_low"] < expected < ratios.loc[other, "ratio_high"]
    assert ratios.loc[other, "penalizer"] == 0.0


def test_markdown(tmp_path):
    levels = pd.DataFrame([
        {"case_type": "pi", "factor": "nos", "level": "350 motor vehicle", "cases": 900, "median_months": 9.24,
         "open_at_36_months": 0.05, "narrow_recovery": 0.6},
        {"case_type": "pi", "factor": "district", "level": "district 71", "cases": 600, "median_months": None,
         "open_at_36_months": 0.7, "narrow_recovery": None},
        {"case_type": "pi", "factor": "district", "level": "district 02", "cases": 300, "median_months": 8.0,
         "open_at_36_months": 0.1, "narrow_recovery": 0.5},
    ])
    ratios = pd.DataFrame([
        {"case_type": "pi", "factor": "district", "level": "district 71", "hazard_ratio": 1.0, "ratio_low": None,
         "ratio_high": None, "reference": True, "penalizer": None},
        {"case_type": "pi", "factor": "district", "level": "district 02", "hazard_ratio": 1.8, "ratio_low": 1.5,
         "ratio_high": 2.1, "reference": False, "penalizer": 0.0},
    ], columns=dr.COX_COLUMNS)
    dr.write_markdown(levels, ratios, path=tmp_path / "doc.md", today=date(2026, 12, 13))
    text = (tmp_path / "doc.md").read_text()
    assert "## `pi` (900 cases)" in text
    assert "- Court: **district 02** resolves faster than district 71 (hazard ratio 1.80 (1.50 to 2.10))." in text
    assert "| Court | district 71 | 600 | not reached | 70.0% | n/a | 1 (reference) |" in text
    assert "| Nature of suit | 350 motor vehicle | 900 | 9.2 | 5.0% | 60.0% | not in model |" in text


def test_main_without_cox_factors(tmp_path, monkeypatch, capsys):
    """With every level under the merge threshold, no factor varies, so no Cox model is fitted."""
    slim = tmp_path / "slim.csv.gz"
    pd.DataFrame([ended_after(300 + i) for i in range(30)]).to_csv(slim, index=False)
    for name, value in {"DOC": "doc.md", "LEVELS": "levels.csv", "COX": "cox.csv"}.items():
        monkeypatch.setattr(dr, name, tmp_path / value)
    assert dr.main(tmp_path / "missing.csv.gz") == 1
    assert dr.main(slim, today=date(2026, 12, 13)) == 0
    text = (tmp_path / "doc.md").read_text()
    assert "on 2026-12-13" in text and "## `pi` (30 cases)" in text
    levels = pd.read_csv(tmp_path / "levels.csv")
    assert set(levels["level"]) == {"other"} and len(levels) == 5  # pi: one row per factor
    assert "wrote docs/doc.md" in capsys.readouterr().out
