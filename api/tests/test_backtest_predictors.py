"""Tests for validation/backtest_predictors.py: the freeze step and the three predictors."""

import backtest_predictors as bp
import numpy as np
import pandas as pd
import pytest
from compare_assumptions import MONTH_DAYS

FREEZE = pd.Timestamp("2024-09-30")
YEAR = bp.Setting(FREEZE, 12, 0)
TWO_YEARS = bp.Setting(FREEZE, 24, 0)


def case(filed: str, end: str | None, outcome: str = "settled", recovered: int | None = 1, **other) -> dict:
    """One public case; end=None means still open on 2026-09-30."""
    filed_on, last = pd.Timestamp(filed), pd.Timestamp(end or "2026-09-30")
    resolved = int(end is not None and outcome != "transferred or remanded")
    return {"case_type": "pi", "nos": 350, "district": "71", "mdl_docket": None, "filed": filed_on,
            "followed_months": round((last - filed_on).days / MONTH_DAYS, 3), "resolved": resolved,
            "paper_closure": int(outcome == "stayed or statistically closed"),
            "recovered": recovered if resolved else None, "outcome": outcome if end else "still open", **other}


def table(*cases: dict) -> pd.DataFrame:
    return pd.DataFrame(list(cases)).astype({"nos": "Int64", "recovered": "Int64"})


def random_cases(n: int = 6_000, seed: int = 5) -> pd.DataFrame:
    """A made-up court file: big and small groups, missing fields, transfers and paper closures."""
    rng = np.random.default_rng(seed)
    start, last = pd.Timestamp("2021-10-01"), pd.Timestamp("2026-09-30")
    filed = start + pd.to_timedelta(rng.integers(0, (last - start).days + 1, n), unit="D")
    lasts = rng.exponential(700, n).astype(int)
    to_end = (last - filed).days.to_numpy()
    ended = lasts <= to_end
    kind = rng.choice(["settled", "voluntary dismissal", "transferred or remanded", "stayed or statistically closed"],
                      n, p=[0.5, 0.3, 0.1, 0.1])
    resolved = ended & (kind != "transferred or remanded")
    return pd.DataFrame({
        "case_type": rng.choice(["mass_tort", "pi", "class_action"], n, p=[0.6, 0.3, 0.1]),
        "nos": pd.array(rng.choice([350, 365, 367], n), dtype="Int64"),
        "district": rng.choice(["71", "02", "29"], n, p=[0.8, 0.15, 0.05]),
        "mdl_docket": rng.choice(np.array(["2885", "3060", None], dtype=object), n, p=[0.3, 0.05, 0.65]),
        "filed": filed,
        "followed_months": np.round(np.minimum(lasts, to_end) / MONTH_DAYS, 3),
        "resolved": resolved.astype(int),
        "paper_closure": (resolved & (kind == "stayed or statistically closed")).astype(int),
        "recovered": pd.array(np.where(resolved, rng.integers(0, 2, n), None), dtype="Int64"),
        "outcome": np.where(ended, kind, "still open"),
    })


# ---------- freezing ----------

def test_freeze_hides_the_future_and_keeps_the_past():
    public = table(
        case("2023-01-01", "2024-01-01"),  # ended before the freeze date: unchanged
        case("2023-01-01", "2025-03-01"),  # ended after it: open again
        case("2024-10-01", "2025-01-01"),  # filed after it: gone
        case("2023-01-01", "2025-03-01", "transferred or remanded"),  # moved after it: open again
    )
    frozen = bp.freeze(public, FREEZE)
    assert frozen.index.tolist() == [0, 1, 3]
    assert frozen["outcome"].tolist() == ["settled", "still open", "still open"]
    assert frozen["resolved"].tolist() == [1, 0, 0]
    assert frozen["recovered"].isna().tolist() == [False, True, True]
    days = (frozen["followed_months"] * MONTH_DAYS).round().tolist()
    assert days == [365, 638, 638]  # 2023-01-01 to 2024-01-01, and to the freeze date
    assert public.loc[1, "outcome"] == "settled"  # the original table is untouched


def test_a_case_that_ended_on_the_freeze_date_is_known_to_have_ended():
    frozen = bp.freeze(table(case("2023-01-01", "2024-09-30"), case("2023-01-01", "2024-10-01")), FREEZE)
    assert frozen["outcome"].tolist() == ["settled", "still open"]


@pytest.mark.parametrize(("setting", "first_filed"), [(YEAR, "2022-10-02"), (TWO_YEARS, "2023-10-02")])
def test_cases_to_predict_start_on_the_dates_in_the_plan(setting, first_filed):
    day = pd.Timestamp(first_filed)
    public = table(case(str((day - pd.Timedelta(days=1)).date()), None), case(first_filed, None),
                   case(first_filed, "2024-09-01"))  # the last one is no longer open
    assert bp.to_predict(bp.freeze(public, FREEZE), setting).index.tolist() == [1]


def test_settings_and_case_counts_match_the_plan():
    public = bp.load_public_cases(bp.PUBLIC_CASES)
    for s in bp.SETTINGS:
        assert len(bp.to_predict(bp.freeze(public, s.freeze), s)) == s.plan_cases
        assert s.window_end <= pd.Timestamp("2026-09-30")  # every outcome had time to happen


# ---------- the leak test ----------

def test_nothing_after_the_freeze_date_changes_a_prediction():
    public = random_cases()
    real = bp.predict(bp.freeze(public, FREEZE), YEAR)
    for seed in (1, 2, 3):
        fake = bp.scramble_future(public, FREEZE, seed)
        pd.testing.assert_frame_equal(real, bp.predict(bp.freeze(fake, FREEZE), YEAR), check_exact=True)


def test_the_leak_test_would_catch_a_leak():
    """Skip the freeze step on purpose: the same scramble must now change the benchmark."""
    public = random_cases()
    leaky = bp.look_back_average(public, YEAR)
    assert leaky != bp.look_back_average(bp.scramble_future(public, FREEZE, 1), YEAR)


# ---------- the predictors ----------

def test_stage_model_gives_the_figures_in_the_plan():
    plan = {  # type, stage: ends within 12 months, within 24 months, recovery
        ("mass_tort", "filed"): (0.001, 0.057, 0.55), ("mass_tort", "discovery"): (0.012, 0.192, 0.65),
        ("mass_tort", "settlement_talks"): (0.287, 0.795, 0.80),
        ("class_action", "filed"): (0.006, 0.128, 0.45), ("class_action", "discovery"): (0.057, 0.422, 0.60),
        ("class_action", "settlement_talks"): (0.599, 0.949, 0.75),
        ("pi", "filed"): (0.128, 0.599, 0.65), ("pi", "discovery"): (0.454, 0.898, 0.75),
        ("pi", "settlement_talks"): (0.949, 0.999, 0.88),
    }
    for (case_type, stage), (one, two, recovery) in plan.items():
        assert bp.stage_model(case_type, stage, 12) == pytest.approx((one, recovery), abs=0.0006)
        assert bp.stage_model(case_type, stage, 24) == pytest.approx((two, recovery), abs=0.0006)


def test_age_stands_in_for_stage():
    ages = pd.Series([0, 11.99, 12, 23.99, 24, 40])
    assert bp.stage_for_age(ages).tolist() == ["filed"] * 2 + ["discovery"] * 2 + ["settlement_talks"] * 2


def test_look_back_average_by_hand():
    frozen = bp.freeze(table(
        case("2023-01-01", "2024-01-01", recovered=1),  # open on 2023-09-30, ended by 2024-09-30
        case("2023-01-01", "2024-02-01", recovered=0),
        case("2023-01-01", "2024-03-01", "stayed or statistically closed", recovered=0),
        case("2023-01-01", "2024-01-01", "transferred or remanded"),  # moved: left out
        case("2023-01-01", "2025-01-01"),  # ended too late: still open then
        case("2023-01-01", "2023-06-01"),  # already over on 2023-09-30
        case("2023-12-01", "2024-01-01"),  # not filed yet on 2023-09-30
    ), FREEZE)
    average = bp.look_back_average(frozen, YEAR)
    assert average.cases == 4 and average.ended == pytest.approx(3 / 4) and average.recovered == pytest.approx(1 / 3)
    no_paper = bp.look_back_average(frozen, YEAR, paper_closures=False)
    assert no_paper.cases == 3 and no_paper.ended == pytest.approx(2 / 3) and no_paper.recovered == pytest.approx(1 / 2)


@pytest.mark.parametrize("setting", [YEAR, TWO_YEARS])
@pytest.mark.parametrize("paper_closures", [True, False])
def test_batch_engine_equals_the_original(setting, paper_closures):
    frozen = bp.freeze(random_cases(), FREEZE)
    predictions = bp.predict(frozen, setting, paper_closures)
    assert predictions["engine_level"].nunique() >= 3  # the sample really uses different match levels
    assert bp.check_engine(frozen, setting, predictions, sample=150, paper_closures=paper_closures) == 150


def test_engine_check_stops_on_a_wrong_number():
    frozen = bp.freeze(random_cases(), FREEZE)
    wrong = bp.predict(frozen, YEAR)
    wrong["engine_ended"] += 0.0001
    with pytest.raises(AssertionError, match="batch engine gave"):
        bp.check_engine(frozen, YEAR, wrong, sample=5)


def test_engine_has_no_answer_for_a_young_mdl():
    """An MDL whose oldest cases are 7 months old cannot show what happens over the next 12 months."""
    mdl = {"mdl_docket": "3999", "case_type": "mass_tort"}
    older = [case("2024-03-01", None, **mdl) for _ in range(250)]
    newest = bp.predict(bp.freeze(table(*older, case("2024-04-01", None, **mdl)), FREEZE), YEAR).iloc[-1]
    assert newest["engine_level"] == "mdl"  # 250 older cases are enough to match on
    assert pd.isna(newest["engine_ended"]) and pd.isna(newest["engine_recovered"])


def test_predictions_are_one_row_per_case_with_a_bootstrap_group():
    predictions = bp.predict(bp.freeze(random_cases(), FREEZE), YEAR)
    assert predictions.index.is_unique
    assert predictions["group"].notna().all()
    in_mdl = predictions["mdl_docket"].notna()
    assert predictions.loc[in_mdl, "group"].str.startswith("MDL ").all()
    assert predictions.loc[~in_mdl, "group"].str.startswith("court ").all()
    assert predictions["benchmark_ended"].nunique() == 1  # one number for every case
    assert predictions.groupby("case_type")["type_average_ended"].nunique().eq(1).all()
