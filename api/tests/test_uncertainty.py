"""Tests for the sampling-noise measures (engine only, no database)."""
import numpy as np
import pytest

from engine.uncertainty import estimate, standard_error, wilson_interval


def test_standard_error_hand_checked():
    # Bravo, high correlation: 1.61% shortfall in 10,000 scenarios.
    # sqrt(0.0161 x 0.9839 / 10,000) = sqrt(0.000001584) = 0.001259
    assert standard_error(0.0161, 10_000) == pytest.approx(0.0012586, abs=1e-7)


def test_standard_error_shrinks_with_the_square_root_of_n():
    # 100 times the scenarios gives one tenth of the noise.
    small = standard_error(0.05, 1_000)
    large = standard_error(0.05, 100_000)
    assert large == pytest.approx(small / 10)


def test_wilson_interval_textbook_value():
    # 50 of 100: the published Wilson interval is 40.4% to 59.6%.
    low, high = wilson_interval(0.5, 100)
    assert low == pytest.approx(0.4038, abs=1e-4)
    assert high == pytest.approx(0.5962, abs=1e-4)


def test_zero_count_still_has_an_upper_bound():
    # No scenario fell short in 10,000. The standard error is 0, but the
    # interval still allows up to about 0.038%, not "exactly zero".
    assert standard_error(0.0, 10_000) == 0.0
    low, high = wilson_interval(0.0, 10_000)
    assert low == 0.0
    assert high == pytest.approx(0.000384, abs=1e-6)


def test_interval_contains_the_estimate_and_stays_in_bounds():
    for p in (0.0, 0.0002, 0.0161, 0.5, 0.9, 1.0):
        low, high = wilson_interval(p, 10_000)
        assert 0.0 <= low <= p <= high <= 1.0


def test_estimate_bundles_everything():
    e = estimate(0.0161, 10_000)
    assert e.estimate == 0.0161
    assert e.standard_error == pytest.approx(0.0012586, abs=1e-7)
    assert e.low == pytest.approx(0.01381, abs=1e-5)
    assert e.high == pytest.approx(0.01876, abs=1e-5)


def test_intervals_cover_the_truth_about_95_percent_of_the_time():
    # Pretend the true shortfall probability is 2%. Run 2,000 imaginary
    # simulations of 10,000 scenarios each and count how often the interval
    # around each simulated figure contains the true 2%.
    rng = np.random.default_rng(7)
    true_p, n, trials = 0.02, 10_000, 2_000
    counts = rng.binomial(n, true_p, size=trials)
    covered = 0
    for count in counts:
        low, high = wilson_interval(count / n, n)
        covered += low <= true_p <= high
    assert 0.93 <= covered / trials <= 0.97


@pytest.mark.parametrize("p, n", [(0.5, 0), (0.5, -10), (-0.1, 100), (1.2, 100)])
def test_bad_inputs_are_rejected(p, n):
    with pytest.raises(ValueError):
        standard_error(p, n)
    with pytest.raises(ValueError):
        wilson_interval(p, n)
