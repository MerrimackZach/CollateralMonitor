"""Tests for the covenant breach probability and the histogram."""
import pytest

from engine.simulation import SimCase, simulate_portfolio


def make_case(win_prob, fee=1_000_000, years=2.0):
    return SimCase("c1", win_prob, years, fee, fee, fee)


def test_histogram_accounts_for_every_scenario():
    cases = [make_case(0.6), make_case(0.4)]
    r = simulate_portfolio(cases, 5000, 3, 0.12, 100_000, n_bins=20)
    assert sum(r.bin_counts) == 5000
    assert len(r.bin_edges) == len(r.bin_counts) + 1 == 21
    assert list(r.bin_edges) == sorted(r.bin_edges)


def test_breach_probability_is_at_least_shortfall():
    cases = [make_case(0.5) for _ in range(5)]
    r = simulate_portfolio(
        cases, 10_000, 7, 0.12, 1_000_000, min_coverage_ratio=1.5
    )
    assert r.covenant_line == 1_500_000
    assert r.covenant_breach_probability >= r.shortfall_probability
    assert 0 < r.covenant_breach_probability < 1


def test_certain_losses_always_breach_and_certain_wins_never_do():
    losing = simulate_portfolio(
        [make_case(0.0)], 1000, 1, 0.12, 100, min_coverage_ratio=1.5
    )
    winning = simulate_portfolio(
        [make_case(1.0), make_case(1.0)], 1000, 1, 0.12, 100_000, min_coverage_ratio=1.5
    )
    assert losing.covenant_breach_probability == 1.0
    assert winning.covenant_breach_probability == 0.0


def test_no_balance_means_no_covenant():
    r = simulate_portfolio(
        [make_case(0.5)], 1000, 1, 0.12, 0.0, min_coverage_ratio=1.5
    )
    assert r.covenant_line == 0
    assert r.covenant_breach_probability == 0.0


def test_same_seed_gives_identical_histogram_and_breach():
    cases = [make_case(0.6), make_case(0.4)]
    a = simulate_portfolio(cases, 5000, 42, 0.12, 500_000, min_coverage_ratio=1.5)
    b = simulate_portfolio(cases, 5000, 42, 0.12, 500_000, min_coverage_ratio=1.5)
    assert a == b


def test_a_line_at_the_median_breaches_half_the_time():
    cases = [make_case(0.5) for _ in range(4)]
    first = simulate_portfolio(cases, 10_000, 5, 0.12, 1.0)
    # Same seed, same draws. Choose the balance so the line sits at the median.
    second = simulate_portfolio(
        cases, 10_000, 5, 0.12, first.p50 / 1.5, min_coverage_ratio=1.5
    )
    assert second.covenant_line == pytest.approx(first.p50)
    assert second.covenant_breach_probability == pytest.approx(0.5, abs=0.001)


def test_api_reports_covenant_and_histogram(client):
    firms = client.get("/firms").json()
    bravo = next(f["id"] for f in firms if f["name"] == "Demo Firm Bravo")
    params = {"mass_tort_correlation": 0.3, "class_action_correlation": 0.2}
    body = client.get(f"/firms/{bravo}/simulation", params=params).json()
    assert body["min_coverage_ratio"] == 1.5
    assert body["covenant_line"] == pytest.approx(3_135_000)  # 1.5 x the resized $2.09M balance
    assert sum(body["bin_counts"]) == 10_000
    assert len(body["bin_edges"]) == len(body["bin_counts"]) + 1
    assert body["covenant_breach_probability"] >= body["shortfall_probability"]