"""Recalibration step 5: assumption versions as plain data (engine/assumptions.py)."""
import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.synthetic import PROFILES, generate_cases
from engine.assumptions import (
    CellAssumption,
    baseline_cells,
    cells_from_json,
    cells_to_json,
    model_from_cells,
)
from engine.curves import MONTHS, Curve
from engine.inputs import CaseInput
from engine.simulation import build_sim_cases
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

MIGRATION = Path(__file__).parents[1] / "migrations" / "versions" / "7b1e5d2c9a40_add_assumption_versions.py"


def demo_cases(name: str) -> list[CaseInput]:
    spec = PROFILES[name]
    return [CaseInput(c.case_type, c.stage, c.filed_date, c.projected_fee, c.jurisdiction, c.mdl_docket)
            for c in generate_cases(spec["counts"], spec["seed"])]


def test_version_1_values_every_demo_firm_exactly_as_today():
    version_1 = model_from_cells(baseline_cells())
    for name in PROFILES:
        cases = demo_cases(name)
        assert value_portfolio(cases, version_1) == value_portfolio(cases, LookupTransitionModel())
        assert build_sim_cases(cases, version_1) == build_sim_cases(cases, LookupTransitionModel())


def test_the_migration_stores_the_same_version_1():
    spec = importlib.util.spec_from_file_location("migration", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    stored = [CellAssumption(t, s, Decimal(p), Decimal(y)) for t, s, p, y in migration._VERSION_1]
    assert stored == baseline_cells()


def test_json_round_trip_keeps_every_digit():
    curve = Curve(tuple(1.0 if m < 7 else 0.123456 for m in range(MONTHS + 1)))
    cells = [*baseline_cells()[:8], CellAssumption("pi", "settlement_talks", Decimal("0.7141"), Decimal("2.0312"), curve)]
    assert cells_from_json(cells_to_json(cells)) == cells


def test_a_version_with_curves_uses_them_only_where_it_has_them():
    curve = Curve(tuple(1.0 if m < 12 else 0.0 for m in range(MONTHS + 1)))
    cells = [c if (c.case_type, c.stage) != ("pi", "filed")
             else CellAssumption("pi", "filed", Decimal("0.70"), Decimal("0.9583"), curve) for c in baseline_cells()]
    model = model_from_cells(cells)
    pi = model.outlook(CaseInput("pi", "filed", date(2025, 1, 1), Decimal(1), "NY"))
    assert pi.curve == curve and pi.probability == Decimal("0.70")
    other = CaseInput("mass_tort", "discovery", date(2025, 1, 1), Decimal(1), "NY")
    assert model.outlook(other) == LookupTransitionModel().outlook(other)


def test_a_version_can_change_a_figure_without_a_curve():
    cells = [CellAssumption(c.case_type, c.stage, Decimal("0.5"), c.years) for c in baseline_cells()]
    outlook = model_from_cells(cells).outlook(CaseInput("pi", "filed", date(2025, 1, 1), Decimal(1), "NY"))
    assert outlook.probability == Decimal("0.5") and outlook.years_remaining == Decimal("2.0") and outlook.curve is None
