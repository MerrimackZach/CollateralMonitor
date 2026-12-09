"""Tests for the convergence study (engine only, no database)."""
import pytest

from engine.convergence import convergence_rows
from engine.simulation import SimCase

# A small made-up portfolio: 20 cases, half in one correlated group.
CASES = [
    SimCase(
        case_id=str(i),
        win_prob=0.6,
        mean_years=2.0,
        fee_low=50_000,
        fee_mode=100_000,
        fee_high=150_000,
        group="mass_tort" if i % 2 else "pi",
    )
    for i in range(20)
]
SETTINGS = dict(
    annual_discount_rate=0.12,
    outstanding_balance=600_000,
    min_coverage_ratio=1.5,
    correlations={"mass_tort": 0.6},
)


def run(sizes=(1_000, 50_000), seeds=(1, 2, 3, 4, 5)):
    return convergence_rows(CASES, sizes=sizes, seeds=seeds, **SETTINGS)


def test_one_row_per_size_in_order():
    rows = run()
    assert [r.n_scenarios for r in rows] == [1_000, 50_000]
    assert all(r.n_seeds == 5 for r in rows)


def test_rows_are_internally_consistent():
    for r in run():
        assert r.p10_low <= r.p10_mean <= r.p10_high
        assert r.breach_low <= r.breach_mean <= r.breach_high
        assert r.half_width >= 0
        assert r.seconds_per_run > 0


def test_results_settle_as_scenarios_grow():
    small, large = run()
    # The spread across seeds and one run's interval both shrink with more
    # scenarios: 50 times the scenarios should cut them by about 7 (the
    # square root of 50).
    assert (large.p10_high - large.p10_low) < (small.p10_high - small.p10_low)
    assert (large.breach_high - large.breach_low) < (
        small.breach_high - small.breach_low
    )
    assert large.half_width == pytest.approx(small.half_width / 50**0.5, rel=0.3)


def test_same_seeds_give_the_same_rows():
    first, second = run(sizes=(2_000,)), run(sizes=(2_000,))
    assert first[0].p10_mean == second[0].p10_mean
    assert first[0].breach_mean == second[0].breach_mean


def test_empty_sizes_or_seeds_are_rejected():
    with pytest.raises(ValueError):
        run(sizes=())
    with pytest.raises(ValueError):
        run(seeds=())


# --- the report script (needs the seeded database) ---


def test_report_has_a_table_for_every_demo_firm(session):
    from app.convergence_report import build_report

    report = build_report(session, sizes=(200, 400), seeds=(1, 2))
    for name in ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie"):
        assert f"## {name}" in report
    assert report.count("| 200 |") == 3  # one row per firm at each size
    assert report.count("| 400 |") == 3
    assert "one-sided" in report  # the zero-count note in "How to read it"


def test_report_can_be_saved_to_a_file(tmp_path, capsys):
    from app.convergence_report import main

    path = tmp_path / "convergence.md"
    main(["--write", str(path)], sizes=(200,), seeds=(1,))
    assert path.read_text().startswith("# Convergence study")
    assert f"wrote {path}" in capsys.readouterr().out
