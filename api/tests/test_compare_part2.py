"""Tests for validation/compare_part2.py (Tests 3 and 4 of the part-2 plan)."""

from datetime import date
from math import exp, log

import compare_part2 as p2
import idb_analysis as ia
import numpy as np
import pandas as pd
import pytest


def censored_sample(mu: float, sigma: float, n: int, cutoff: float, seed: int = 1):
    """Lognormal durations (months), with every case past `cutoff` still open at the cutoff."""
    rng = np.random.default_rng(seed)
    t = rng.lognormal(mu, sigma, n)
    return pd.Series(np.minimum(t, cutoff)), pd.Series(t <= cutoff)


def test_fit_recovers_known_parameters_despite_open_cases():
    months, ended = censored_sample(log(18.0), 1.1, 20_000, cutoff=48.0)
    assert 0.1 < 1 - ended.mean() < 0.3  # a real share still open
    fit = p2.fit_lognormal(months, ended)
    assert fit["converged"]
    assert fit["mu"] == pytest.approx(log(18.0), abs=0.03)
    assert fit["sigma"] == pytest.approx(1.1, abs=0.03)
    assert fit["sigma_low"] < 1.1 < fit["sigma_high"]
    true_mean_years = exp(log(18.0) + 1.1**2 / 2) / 12
    assert fit["mean_years_low"] < true_mean_years < fit["mean_years_high"]


def test_ignoring_open_cases_would_be_biased():
    """Why censoring matters: treating open cases as ended at the cutoff understates the mean."""
    months, ended = censored_sample(log(30.0), 0.9, 10_000, cutoff=36.0)
    honest = p2.fit_lognormal(months, ended)["mean_years"]
    naive = p2.fit_lognormal(months, pd.Series(True, index=months.index))["mean_years"]
    assert naive < 0.8 * honest


def test_model_mu_gives_the_model_mean():
    mu = p2.model_mu(2.0)
    assert exp(mu + 0.5**2 / 2) == pytest.approx(24.0)  # mean 2 years = 24 months
    assert p2.lognormal_open(np.array([exp(mu)]), mu, 0.5)[0] == pytest.approx(0.5)  # median


def test_band_contains_the_curve_and_narrows_with_more_cases():
    small = p2.km_with_band(*censored_sample(2.5, 0.8, 200, cutoff=30.0))
    large = p2.km_with_band(*censored_sample(2.5, 0.8, 20_000, cutoff=30.0))
    for curve in (small, large):
        assert (curve["low"] <= curve["share_open"] + 1e-12).all()
        assert (curve["share_open"] <= curve["high"] + 1e-12).all()
        assert curve[["low", "high"]].stack().between(0, 1).all()

    def width(c: pd.DataFrame) -> float:
        at = np.array([12.0])
        return float((p2.step_value(c, at, "high") - p2.step_value(c, at, "low"))[0])

    assert width(large) < width(small) / 5


def test_band_and_fit_match_lifelines():
    lifelines = pytest.importorskip("lifelines")
    months, ended = censored_sample(2.7, 0.9, 3_000, cutoff=40.0, seed=3)
    months = months.round(1)  # ties, like real data

    ours = p2.km_with_band(months, ended).set_index("months")
    kmf = lifelines.KaplanMeierFitter().fit(months, event_observed=ended)
    ci = kmf.confidence_interval_
    times = ours.index[1:200]
    assert ours.loc[times, "low"].to_numpy() == pytest.approx(ci.loc[times].iloc[:, 0].to_numpy(), abs=1e-6)
    assert ours.loc[times, "high"].to_numpy() == pytest.approx(ci.loc[times].iloc[:, 1].to_numpy(), abs=1e-6)

    fit = p2.fit_lognormal(months, ended)
    lnf = lifelines.LogNormalFitter().fit(np.maximum(months, p2.MIN_MONTHS), event_observed=ended)
    assert fit["mu"] == pytest.approx(lnf.mu_, abs=1e-3)
    assert fit["sigma"] == pytest.approx(lnf.sigma_, abs=1e-3)


def test_step_value_and_largest_gap():
    curve = pd.DataFrame({"months": [0.0, 10.0, 20.0], "share_open": [1.0, 0.6, 0.2]})
    assert p2.step_value(curve, np.array([0.0, 9.9, 10.0, 25.0])).tolist() == [1.0, 1.0, 0.6, 0.2]
    # A lognormal far to the right stays near 1, so the biggest gap is 1 - 0.2 at the end.
    assert p2.largest_gap(curve, mu=10.0, sigma=0.5, window=30.0) == pytest.approx(0.8, abs=1e-6)
    # Just before the first drop the step curve is still 1.0: the gap there counts too.
    gap = p2.largest_gap(curve, mu=log(10.0), sigma=0.01, window=10.0)
    assert gap == pytest.approx(0.5, abs=0.01)  # at 10 months: just before the drop, 1.0 vs smooth 0.5


def record(**overrides) -> dict:
    base = {"DISTRICT": "71", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
            "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    return {**base, **overrides}


def synthetic_records(n: int = 600, seed: int = 5) -> list[dict]:
    """PI cases filed 2022-01-03 with lognormal durations; those past 2026-09-30 still open."""
    rng = np.random.default_rng(seed)
    filed = pd.Timestamp("2022-01-03")
    rows = []
    for days in rng.lognormal(log(400), 0.9, n).round():
        end = filed + pd.Timedelta(days=int(max(days, 1)))
        if end <= pd.Timestamp("2026-09-30"):
            rows.append(record(TERMDATE=end.date().isoformat(), TDATEUSE=end.replace(day=1).date().isoformat()))
        else:
            rows.append(record(STATUSCD="S", DISP="-8.0", TERMDATE="1900-01-01", TDATEUSE=""))
    rows.append(record(NOS="365.0", ORIGIN="13.0"))  # one mass-tort and one class-action case so every
    rows.append(record(NOS="190.0", CLASSACT="1.0"))  # group exists
    return rows


def synthetic_idb(n: int = 600, seed: int = 5) -> pd.DataFrame:
    return ia.clean(pd.DataFrame(synthetic_records(n, seed)).replace("", None))


def test_evaluate_on_synthetic_cases():
    fits, charts = p2.evaluate(synthetic_idb())
    pi = fits.set_index("case_type").loc["pi"]
    assert pi["fitted_sigma"] == pytest.approx(0.9, abs=0.1)
    assert pi["fitted_mean_years"] == pytest.approx(400 * exp(0.9**2 / 2) / 365.25, rel=0.15)
    assert pi["shape_ok"]  # the data really is lognormal
    assert not pi["sigma_pass"]  # 0.9 is more than 0.25 from the model's 0.5
    assert set(charts["case_type"]) == {"pi", "class_action", "mass_tort"}
    assert charts.groupby("case_type")["months"].count().eq(len(p2.GRID)).all()
    assert charts["public_low"].le(charts["public"] + 1e-9).all()


def test_markdown_and_main(tmp_path, monkeypatch, capsys):
    slim = tmp_path / "slim.csv.gz"
    pd.DataFrame(synthetic_records(300)).to_csv(slim, index=False)
    for name, value in {"DOC": "doc.md", "FITS": "fits.csv", "CURVES": "curves.csv",
                        "STAGES": "stages.csv", "RECOVERY": "recovery.csv"}.items():
        monkeypatch.setattr(p2, name, tmp_path / value)

    assert p2.main(tmp_path / "missing.csv.gz") == 1
    assert p2.main(slim, today=date(2026, 12, 11)) == 0
    text = (tmp_path / "doc.md").read_text()
    assert "on 2026-12-11" in text and "## Test 3: the whole curve" in text and "## Test 4" in text
    assert "| `pi` | 300 (" in text
    assert len(pd.read_csv(tmp_path / "fits.csv")) == 3
    assert len(pd.read_csv(tmp_path / "curves.csv")) == 3 * len(p2.GRID)
    assert len(pd.read_csv(tmp_path / "stages.csv")) == 6 and len(pd.read_csv(tmp_path / "recovery.csv")) == 3
    assert "## Test 5: later stages" in text and "## Test 6: recovery, narrowed" in text
    assert "wrote docs/doc.md" in capsys.readouterr().out
