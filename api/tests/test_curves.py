"""Tests for engine/curves.py (timing curves and credibility weighting), checked by hand."""
import math

import pytest

from engine.curves import (
    MONTHS,
    Curve,
    blend,
    blend_curves,
    credibility,
    curve_from_data,
    effective_groups,
    lognormal_curve,
)
from engine.simulation import DURATION_SIGMA


def flat(share: float) -> Curve:
    """Everyone decides in month 1: this share stays open for good."""
    return Curve((1.0, *[share] * MONTHS))


# ---------- curves ----------

def test_lognormal_curve_matches_the_model():
    curve = lognormal_curve(2.0, DURATION_SIGMA)  # a newly filed personal-injury case
    assert curve.end_within(12) == pytest.approx(0.128, abs=0.0006)  # the figures in docs/backtest_plan.md
    assert curve.end_within(24) == pytest.approx(0.599, abs=0.0006)
    assert curve.median_months() == 22  # the median is 21.2 months, so month 22 is the first past it


def test_tail_continues_at_the_last_years_average_rate():
    # 12 months of data in which half the cases end: each later year also halves what is left.
    data = [0.5 ** (m / 12) for m in range(13)]
    curve = curve_from_data(data)
    assert curve.share_open[:13] == pytest.approx(data)
    assert curve.share_open[24] == pytest.approx(0.25)
    assert curve.share_open[36] == pytest.approx(0.125)


def test_tail_uses_only_the_last_twelve_months():
    # A fast first year (to 40% open), then a slow second one (to 36%): the tail keeps the slow pace.
    data = [1 - 0.05 * m for m in range(13)] + [0.4 - 0.04 * m / 12 for m in range(1, 13)]
    assert curve_from_data(data).share_open[36] == pytest.approx(0.36 * 0.9)


def test_a_slower_tail_leaves_more_open_but_keeps_the_data():
    data = [0.5 ** (m / 12) for m in range(13)]
    normal, slow = curve_from_data(data), curve_from_data(data, tail_speed=0.5)
    assert slow.share_open[:13] == normal.share_open[:13]
    monthly = 1 - 0.5 ** (1 / 12)  # 5.6% of what is left ends each month; the slow tail halves that
    assert slow.share_open[13] == pytest.approx(0.5 * (1 - monthly / 2))
    assert slow.share_open[60] > normal.share_open[60]


def test_tail_edge_cases():
    all_ended = curve_from_data([1 - m / 12 for m in range(13)])
    assert all_ended.share_open[12:] == (0.0,) * (MONTHS - 11)
    none_ended = curve_from_data([1.0] * 13)
    assert none_ended.end_within(MONTHS) == 0 and none_ended.median_months() is None
    with pytest.raises(ValueError, match="12 months"):
        curve_from_data([1.0] * 12)


@pytest.mark.parametrize("points", [
    (1.0,) * 10,  # too short
    (0.9,) * (MONTHS + 1),  # does not start at 1
    (1.0, 0.5, *[0.6] * (MONTHS - 1)),  # rises
    (1.0, *[-0.1] * MONTHS),  # below 0
    (1.0, *[float("nan")] * MONTHS),
])
def test_impossible_curves_are_refused(points):
    with pytest.raises(ValueError):
        Curve(points)


# ---------- evidence and weight ----------

def test_effective_groups_by_hand():
    assert effective_groups("abcdefghij") == pytest.approx(10)  # ten equal groups
    one_giant = ["giant"] * 1000 + [g for g in "abcdefghi" for _ in range(10)]
    assert effective_groups(one_giant) == pytest.approx(1090**2 / (1000**2 + 9 * 10**2))  # about 1.19
    assert effective_groups(["a"] * 500) == 1  # many cases, one group: one piece of evidence
    assert effective_groups([]) == 0


def test_more_cases_in_the_same_groups_add_no_evidence():
    assert effective_groups("aabbcc" * 1000) == pytest.approx(effective_groups("abc"))


def test_credibility_by_hand():
    assert credibility(15, 10) == 0.6  # the example in the plan
    assert credibility(10, 10) == 0.5  # k is the evidence needed for half weight
    assert credibility(5, 0) == 1  # k = 0 trusts the data fully
    assert credibility(0, 0) == 0  # no data never moves anything
    assert credibility(1000, math.inf) == 0  # "never"
    with pytest.raises(ValueError):
        credibility(-1, 10)


def test_blend_matches_the_example_in_the_plan():
    assert blend(0.45, 0.99, 0.6) == pytest.approx(0.666)
    assert blend_curves(flat(0.45), flat(0.99), 0.6).share_open[12] == pytest.approx(0.666)
    with pytest.raises(ValueError):
        blend(0.5, 0.5, 1.1)


def test_blending_at_the_ends_returns_the_inputs():
    public, original = curve_from_data([0.5 ** (m / 12) for m in range(13)]), lognormal_curve(4.0, DURATION_SIGMA)
    assert blend_curves(public, original, 0).share_open == pytest.approx(original.share_open)
    assert blend_curves(public, original, 1).share_open == pytest.approx(public.share_open)
