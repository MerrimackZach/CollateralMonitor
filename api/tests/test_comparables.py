"""Tests for engine/comparables.py (comparable public cases, step 2). No database needed."""
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from engine.comparables import (
    CaseProfile,
    comparable_outlook,
    find_comparables,
    kaplan_meier,
    load_public_cases,
    lognormal_open,
    project,
    share_open_at,
)


def cases(n, case_type="pi", nos=350, district="71", mdl=None, months=24.0, resolved=1, recovered=1,
          outcome="settled", paper=0) -> pd.DataFrame:
    return pd.DataFrame({
        "case_type": case_type, "nos": pd.array([nos] * n, dtype="Int64"), "district": district,
        "mdl_docket": mdl, "followed_months": months, "resolved": resolved, "paper_closure": paper,
        "recovered": pd.array([recovered if resolved else None] * n, dtype="Int64"), "outcome": outcome,
    }, index=range(n))


def public(*frames) -> pd.DataFrame:
    return pd.concat(frames, ignore_index=True)


def test_kaplan_meier_with_censoring():
    # 4 cases: ended at 2 and 4, open at 3 and 5. At 2: 1 of 4 ends -> 0.75; at 4: 1 of 2 left -> 0.375.
    times, share = kaplan_meier(np.array([2, 3, 4, 5]), np.array([1, 0, 1, 0]))
    assert times.tolist() == [0, 2, 4] and share.tolist() == pytest.approx([1, 0.75, 0.375])
    assert share_open_at(times, share, 3.9) == 0.75 and share_open_at(times, share, 10) == 0.375
    assert kaplan_meier(np.array([1.0]), np.array([0]))[1].tolist() == [1.0]  # nothing ended


def test_backoff_from_mdl_to_case_type():
    data = public(cases(300, case_type="mass_tort", nos=365, district="29", mdl="2885"),
                  cases(50, nos=350, district="71"), cases(250, nos=350, district="02"), cases(100, nos=360))
    mdl = find_comparables(data, CaseProfile("mass_tort", 6, nos=365, district="29", mdl_docket="02885"))
    assert (mdl.level, mdl.description, len(mdl.cases)) == ("mdl", "cases in MDL 2885", 300)
    nos = find_comparables(data, CaseProfile("pi", 6, nos=350, district="71"))
    assert (nos.level, len(nos.cases)) == ("nos", 300)  # only 50 in court 71, so any court
    both = find_comparables(data, CaseProfile("pi", 6, nos=350, district="02"))
    assert (both.level, both.at_risk) == ("nos_court", 250)
    broad = find_comparables(data, CaseProfile("pi", 30, nos=350, district="02"))
    assert (broad.level, broad.at_risk) == ("case_type", 0)  # nobody was followed past 30 months


def test_projection_from_the_case_age():
    # 300 comparables: 100 end at 6 months, 100 at 18, 100 still open at 40.
    data = public(cases(100, months=6.0), cases(100, months=18.0, recovered=0, outcome="other dismissal"),
                  cases(100, months=40.0, resolved=0, outcome="still open"))
    case = CaseProfile("pi", 12.0)
    p = project(find_comparables(data, case, min_at_risk=150), case)
    assert (p.at_risk, p.ended_after) == (200, 100)  # those still open at 12 months
    assert p.median_months_left == 6.0  # half of them end 6 months later
    assert p.end_within == {12: 0.5, 24: 0.5, 36: None}  # follow-up goes 28 months past this age
    assert p.follow_up_months == 28.0 and p.curve[0] == (0.0, 1.0) and p.curve[6] == (6.0, 0.5)
    assert (p.recovery, p.recovery_cases) == (0.0, 100)  # only cases that ended after 12 months count
    assert p.outcomes == {"other dismissal": 1.0}
    assert p.age_percentile == 0.0  # every open comparable (40 months old) is older than this case
    assert project(find_comparables(data, CaseProfile("pi", 41.0)), CaseProfile("pi", 41.0)).age_percentile == 1.0


def test_paper_closures_can_be_left_out():
    data = public(cases(200, months=3.0), cases(200, months=1.0, outcome="stayed or statistically closed", paper=1,
                                                recovered=0))
    case = CaseProfile("pi", 0.5)
    counted = project(find_comparables(data, case), case)
    left_out = project(find_comparables(data, case), case, include_paper_closures=False)
    assert counted.ended_after == 400 and counted.recovery == 0.5
    assert left_out.ended_after == 200 and left_out.recovery == 1.0 and left_out.median_months_left == 2.5


def test_load_public_cases(tmp_path):
    with pytest.raises(FileNotFoundError, match="export_public_cases.py"):
        load_public_cases(tmp_path / "missing.csv.gz")
    path = tmp_path / "public_cases.csv.gz"
    pd.DataFrame({"case_type": ["mass_tort", "pi"], "nos": [365, 350], "district": ["3C", "71"],
                  "mdl_docket": ["2885", None], "origin": [13, 1], "pro_se": ["no", "yes"],
                  "filed": ["2022-01-03", "2023-05-01"], "followed_months": [12.5, 3.0], "resolved": [1, 0],
                  "paper_closure": [0, 0], "recovered": [1, None], "outcome": ["voluntary dismissal", "still open"]}
                 ).to_csv(path, index=False)
    loaded = load_public_cases(path)
    assert loaded.loc[0, "mdl_docket"] == "2885" and loaded.loc[0, "district"] == "3C"
    assert str(loaded["nos"].dtype) == "Int64" and pd.isna(loaded.loc[1, "recovered"])
    assert loaded["filed"].dt.year.tolist() == [2022, 2023]


def test_matches_the_validation_kaplan_meier():
    """The engine's curve is the one the validation reports used (validation/compare_assumptions.py)."""
    import compare_assumptions as ca

    rng = np.random.default_rng(7)
    months, ended = np.round(rng.exponential(20, 3000), 1), rng.random(3000) < 0.7
    times, share = kaplan_meier(months, ended)
    reference = ca.kaplan_meier(pd.Series(months), pd.Series(ended))
    for t in (1, 6, 12, 24, 36, 60):
        assert share_open_at(times, share, t) == pytest.approx(ca.km_share_open_at(reference, t), abs=1e-9)


def test_outlook_for_valuing_from_comparables():
    data = public(cases(100, months=6.0), cases(100, months=18.0), cases(100, months=40.0, resolved=0,
                                                                         outcome="still open"))
    case = CaseProfile("pi", 12.0)
    outlook, at_least = comparable_outlook(project(find_comparables(data, case, min_at_risk=150), case))
    assert (outlook.probability, outlook.years_remaining, at_least) == (Decimal("1"), Decimal("0.57"), False)
    old = CaseProfile("pi", 20.0)  # only the open cases are left: timing is a lower bound
    outlook, at_least = comparable_outlook(project(find_comparables(data, old), old)) or (None, None)
    assert outlook is None  # nobody ended after 20 months, so there is no recovery to value with
    stuck = public(cases(250, months=30.0, resolved=0, outcome="still open"), cases(50, months=25.0))
    outlook, at_least = comparable_outlook(project(find_comparables(stuck, CaseProfile("pi", 20.0)),
                                                   CaseProfile("pi", 20.0)))
    assert at_least and outlook.years_remaining == Decimal("0.94")  # the 10-month follow-up, as a minimum


def test_model_curve_matches_the_lognormal():
    assert lognormal_open(Decimal("2.0"), 0) == 1.0
    assert lognormal_open(Decimal("2.0"), 21.18) == pytest.approx(0.5, abs=0.001)  # the median of a 2-year mean
