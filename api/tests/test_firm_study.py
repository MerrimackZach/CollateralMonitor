"""Synthetic firm study (app/firm_study.py, docs/firm_study_plan.md): the firms are built as the plan says."""
from collections import Counter
from decimal import Decimal

import pytest

from app import firm_study as fs
from app.synthetic import JURISDICTIONS
from engine.borrowing_base import compute_borrowing_base
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

MODEL = LookupTransitionModel()
ALL = [fs.draw(i) for i in range(fs.N_FIRMS)]
FEE_SHARES = {Decimal(1), Decimal("0.6667"), Decimal("0.5"), Decimal("0.4")}


def test_draws_follow_the_plan():
    for i, d in enumerate(ALL):
        assert fs.MIN_CASES <= d.n_cases <= fs.MAX_CASES
        assert 0 <= d.class_actions <= fs.MAX_CLASS_ACTIONS
        assert d.class_actions + d.mass_torts + d.personal_injury == d.n_cases
        assert min(d.mass_torts, d.personal_injury) >= 0
        assert d.home_state == JURISDICTIONS[i % 8]
        assert fs.HOME_SHARE[0] <= d.home_share <= fs.HOME_SHARE[1]
        assert fs.MATURITY_MONTHS[0] <= d.maturity_months <= fs.MATURITY_MONTHS[1]
        assert fs.UTILIZATION[0] <= d.utilization <= fs.UTILIZATION[1]
    none = sum(d.class_actions == 0 for d in ALL) / len(ALL)
    assert 0.22 < none < 0.38  # 30% planned
    sizes = sorted(d.n_cases for d in ALL)
    assert sizes[len(sizes) // 2] < 150  # log-uniform: the median firm is small (exact median ~110)


def test_same_firm_every_time():
    assert fs.draw(7) == fs.draw(7) and fs.draw(7) != fs.draw(8)
    a, b = fs.build(7, MODEL), fs.build(7, MODEL)
    assert a.cases == b.cases and a.terms == b.terms


def test_cases_as_drawn():
    for i in (0, 3, 12, 29):
        firm = fs.build(i, MODEL)
        d = firm.draws
        counts = Counter(c.case_type for c in firm.cases)
        assert counts["class_action"] == d.class_actions and counts["mass_tort"] == d.mass_torts
        assert counts["pi"] == d.personal_injury
        assert {c.months_to_maturity for c in firm.cases} == {d.maturity_months}
        assert {c.fee_share for c in firm.cases} <= FEE_SHARES
        for c in firm.cases:
            assert c.common_benefit_share == (Decimal("0.20") if c.mdl_docket else 0)
            assert c.jurisdiction in JURISDICTIONS


def test_home_state_concentration():
    """A case is home with chance h, plus 1 in 8 of the rest: about h + (1 - h) / 8."""
    big = [i for i, d in enumerate(ALL) if d.n_cases >= 300][:5]
    for i in big:
        firm = fs.build(i, MODEL)
        h = firm.draws.home_share
        home = sum(c.jurisdiction == firm.draws.home_state for c in firm.cases) / len(firm.cases)
        assert home == pytest.approx(h + (1 - h) / 8, abs=0.08)


def test_loan_sized_on_todays_borrowing_base():
    for i in (0, 5, 18, 29):
        firm = fs.build(i, MODEL)
        t = firm.terms
        vals = value_portfolio(firm.cases, MODEL).case_valuations
        bb = compute_borrowing_base(firm.cases, vals, advance_rates=t.advance_rates,
                                    concentration_limits=t.concentration_limits, commitment=t.commitment,
                                    outstanding=t.outstanding).borrowing_base
        assert t.outstanding % 1000 == 0 and t.commitment % 1000 == 0
        assert abs(t.outstanding - bb * Decimal(str(firm.draws.utilization))) <= 500
        assert t.commitment >= t.outstanding
        assert abs(t.commitment - t.outstanding / Decimal("0.7")) <= 500
        assert t.min_coverage_ratio == Decimal("1.50")


def test_firm_0_pinned():
    """Worked out once with the engine; a change in the generator or the engine shows up here."""
    row = fs.measure(fs.build(0, MODEL), MODEL)
    assert (row.n_cases, row.loan, row.coverage_ratio) == (92, 891_000.0, 2.29)
    assert row.present_value == 3_652_210.17 and row.borrowing_base == 913_786.92
    assert row.breach == 0.0071 and row.breach_ranges == 0.05
    assert row.covenant_level == "ok" and not row.watch
    assert row.top_state_share == pytest.approx(0.690239, abs=1e-6)


def test_every_firm_starts_inside_its_borrowing_base():
    for i in range(12):
        row = fs.measure(fs.build(i, MODEL), MODEL, n_scenarios=1_000)
        assert row.loan <= row.borrowing_base + 500
        assert row.coverage_ratio >= 1.5
        assert row.covenant_level in ("ok", "watch")
        assert row.class_action_share + row.mass_tort_share + row.pi_share == pytest.approx(1.0)
        assert row.watch == (row.breach_high >= 0.05)


def test_csv_round_trip(tmp_path):
    rows = fs.run_study(3, n_scenarios=500)
    path = tmp_path / "firms.csv"
    fs.write_rows(rows, path)
    back = fs.read_rows(path)
    assert [r.firm for r in back] == [0, 1, 2]
    for a, b in zip(rows, back):
        assert b.watch == a.watch and b.covenant_level == a.covenant_level and b.n_cases == a.n_cases
        assert b.breach == pytest.approx(a.breach, abs=1e-6) and b.loan == pytest.approx(a.loan)


def test_command_line(tmp_path, capsys):
    out = tmp_path / "firms.csv"
    fs.main(["--firms", "2", "--out", str(out)])
    assert out.exists() and "2 firms" in capsys.readouterr().out
