"""Tests for validation/compare_assumptions.py: the Kaplan-Meier estimate on a
hand-worked example, the model-side formulas, and the two tests on small IDB-shaped records."""

from datetime import date

import compare_assumptions as ca
import idb_analysis as ia
import pandas as pd
import pytest

from engine.simulation import DURATION_SIGMA
from engine.transition import _PROBABILITY, _YEARS


def test_model_values_match_the_engine():
    for case_type, (prob, years) in ca.MODEL.items():
        assert prob == float(_PROBABILITY[case_type]["filed"])
        assert years == float(_YEARS[case_type]["filed"])
    assert ca.SIGMA == DURATION_SIGMA


def test_model_side_formulas():
    assert ca.model_median_months(2.0) == pytest.approx(21.18, abs=0.01)  # 24 x e^-0.125
    assert ca.model_share_open(2.0) == pytest.approx(0.1443, abs=0.0005)
    assert ca.model_share_open(5.0) == pytest.approx(0.7798, abs=0.0005)


def test_kaplan_meier_hand_worked_example():
    # times 1, 2, 2, 3, 4 with the second 2 and the 4 still open (censored).
    curve = ca.kaplan_meier(pd.Series([1, 2, 2, 3, 4]), pd.Series([True, True, False, True, False]))
    assert curve["months"].tolist() == [0.0, 1.0, 2.0, 3.0]
    # 5 followed: 1 ends -> 0.8; 4 followed: 1 ends -> 0.6; 2 followed: 1 ends -> 0.3
    assert curve["share_open"].tolist() == pytest.approx([1.0, 0.8, 0.6, 0.3])
    assert ca.km_median(curve) == 3.0
    assert ca.km_share_open_at(curve, 2.5) == pytest.approx(0.6)
    assert ca.km_share_open_at(curve, 0.5) == 1.0


def test_kaplan_meier_median_not_reached():
    curve = ca.kaplan_meier(pd.Series([1, 5, 6]), pd.Series([True, False, False]))
    assert ca.km_median(curve) is None  # only a third ever end


def record(**overrides) -> dict:
    """A resolved personal-injury case, filed 2022-01-03, settled 365 days later."""
    base = {"DISTRICT": "71", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
            "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    return {**base, **overrides}


def frame(rows: list[dict]) -> pd.DataFrame:
    return ia.clean(pd.DataFrame(rows).replace("", None))


def test_cohort_censors_open_and_transferred_cases_and_drops_older_filings():
    c = ca.cohort(frame([
        record(),
        record(STATUSCD="S", DISP="-8.0", TERMDATE="1900-01-01", TDATEUSE=""),  # still open
        record(DISP="10.0", TERMDATE="2022-01-24"),  # MDL transfer after 21 days
        record(FILEDATE="2021-09-30", TERMDATE="2022-09-30"),  # filed before fiscal 2022
        record(NOS="530.0"),  # outside C-5 scope
    ]))
    assert len(c) == 3
    assert c["resolved"].tolist() == [True, False, False]
    assert c["followed_months"].iloc[1] == pytest.approx((ca.AS_OF - pd.Timestamp("2022-01-03")).days / ca.MONTH_DAYS)
    assert c["followed_months"].iloc[2] == pytest.approx(21 / ca.MONTH_DAYS)


def test_groups_follow_the_plan():
    c = ca.cohort(frame([
        record(),  # pi
        record(CLASSACT="1.0", NOS="190.0"),  # class action
        record(NOS="365.0", ORIGIN="13.0"),  # mass tort
        record(NOS="365.0"),  # product liability outside an MDL: no group
        record(ORIGIN="6.0"),  # personal injury inside an MDL: no group
    ]))
    sizes = {k: len(v) for k, v in ca.groups(c).items()}
    assert sizes == {"pi": 1, "class_action": 1, "mass_tort": 1}


def test_recovery_range_low_and_high():
    c = ca.cohort(frame([
        record(DISP="13.0"),  # settled: low
        record(DISP="6.0", JUDGMENT="1.0"),  # judgment for plaintiff: low
        record(DISP="12.0"),  # voluntary dismissal: high only
        record(DISP="6.0", JUDGMENT="2.0"),  # judgment for defendant: neither
        record(DISP="10.0"),  # transferred: left out
    ]))
    low, high, n = ca.recovery_range(c)
    assert (low, high, n) == (0.5, 0.75, 4)


def test_evaluate_passes_and_misses():
    # 20 pi cases: half settle at 12 months, half still open at follow-up -> median 12 months.
    rows = [record(TERMDATE="2023-01-03") for _ in range(10)]
    rows += [record(STATUSCD="S", DISP="-8.0", TERMDATE="1900-01-01", TDATEUSE="") for _ in range(10)]
    results, curves, notes = ca.evaluate(frame(rows))
    pi = results.set_index("case_type").loc["pi"]
    assert pi["public_median_months"] == pytest.approx(12.0, abs=0.1)
    assert pi["median_ratio"] == pytest.approx(21.2 / 12.0, abs=0.02)
    assert not pi["median_pass"]  # 1.77x is outside 0.5x to 1.5x
    assert pi["public_open_3y"] == 0.5 and not pi["open_3y_pass"]  # model 14.4% vs 50%
    assert (pi["public_recovery_low"], pi["public_recovery_high"]) == (1.0, 1.0)
    assert not pi["recovery_pass"]  # 65% is below 100% - 5 points
    assert set(curves["case_type"]) == {"pi", "class_action", "mass_tort"}

    text_lines = ca.describe_misses(results)
    assert any("`pi` median: the model is slower" in line for line in text_lines)
    assert any("`pi` recovery: the model's 65.0% is below" in line for line in text_lines)


def test_unmeasurable_median_passes_only_if_the_model_is_also_beyond_it(tmp_path):
    rows = [record(NOS="365.0", ORIGIN="13.0", STATUSCD="S", DISP="-8.0", TERMDATE="1900-01-01", TDATEUSE="")
            for _ in range(5)]  # nothing ended: follow-up about 56.9 months, model median 52.9
    results, _, notes = ca.evaluate(frame(rows))
    mt = results.set_index("case_type").loc["mass_tort"]
    assert mt["public_median_months"] is None or pd.isna(mt["public_median_months"])
    assert not mt["median_pass"]
    assert notes["mass_tort_top_mdls"] == {"(no docket number)": 1.0}
    ca.write_markdown(results, notes, tmp_path / "doc.md", today=date(2026, 12, 11))
    text = (tmp_path / "doc.md").read_text()
    assert "| `mass_tort` | 5 (0) | 52.9 mo | > 56.9 mo | n/a | **miss** |" in text
    assert "nan" not in text
    assert "| `mass_tort` | 0 | 55.0% | n/a | not measurable |" in text
    assert "public median is beyond 56.9 months" in text


def test_markdown_and_main(tmp_path, monkeypatch, capsys):
    rows = [record(TERMDATE="2023-01-03") for _ in range(10)]
    rows += [record(STATUSCD="S", DISP="-8.0", TERMDATE="1900-01-01", TDATEUSE="") for _ in range(10)]
    slim = tmp_path / "slim.csv.gz"
    pd.DataFrame(rows).to_csv(slim, index=False)
    for name, value in {"DOC": "doc.md", "RESULTS": "results.csv", "CURVES": "curves.csv"}.items():
        monkeypatch.setattr(ca, name, tmp_path / value)

    assert ca.main(tmp_path / "missing.csv.gz") == 1
    assert ca.main(slim, today=date(2026, 12, 11)) == 0
    text = (tmp_path / "doc.md").read_text()
    assert "on 2026-12-11" in text and "## Misses, with size and direction" in text
    assert "| `pi` | 20 (10) | 21.2 mo | 12.0 mo | 1.77x | **miss** |" in text
    assert len(pd.read_csv(tmp_path / "results.csv")) == 3
    assert "wrote docs/doc.md" in capsys.readouterr().out
