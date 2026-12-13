"""What-if valuations with public-data inputs (Track B, Analysis C).

The public figures come from the validation scripts' output files
(validation/output). See the second 2026-12-13 addendum in
docs/public_data_validation_plan_2.md for how each one is used.
"""
import csv
import math
import statistics
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.inputs import CaseInput
from engine.simulation import DURATION_SIGMA
from engine.transition import StageOutlook, TransitionModel
from engine.valuation import value_portfolio

ONE = Decimal(1)
YEARS_PLACES = Decimal("0.01")
SCALE_PLACES = Decimal("0.0001")
# A lognormal's mean is its median x e^(sigma^2 / 2). Keeping the model's sigma
# means a public median moves the level of the timing, not its spread.
MEDIAN_TO_MEAN = Decimal(str(math.exp(DURATION_SIGMA**2 / 2)))
CASE_TYPES = ("pi", "class_action", "mass_tort")


@dataclass(frozen=True)
class AdjustedTransitionModel:
    """Another model's outlook, with each case type's probabilities multiplied by a
    factor (capped at 100%) and, where given, its years replaced by stage."""

    base: TransitionModel
    probability_scale: dict[str, Decimal] = field(default_factory=dict)  # case type -> factor
    years: dict[str, dict[str, Decimal]] = field(default_factory=dict)  # case type -> stage -> years

    def outlook(self, case: CaseInput) -> StageOutlook:
        o = self.base.outlook(case)
        scale = self.probability_scale.get(case.case_type, ONE)
        return StageOutlook(
            probability=min(ONE, o.probability * scale),
            years_remaining=self.years.get(case.case_type, {}).get(case.stage, o.years_remaining),
        )


@dataclass(frozen=True)
class PublicInputs:
    recovery: dict[str, Decimal]  # case type -> Test 6 narrow estimate
    median_months: dict[str, dict[str, Decimal]]  # case type -> stage -> public median (months)
    typical_mdl_recovery: Decimal | None  # median across MDLs (Analysis B)


def _read(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: run the validation scripts first")
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def load_public_inputs(folder: Path) -> PublicInputs:
    """Read the registered public figures from validation/output."""
    recovery = {r["case_type"]: Decimal(r["narrow_estimate"])
                for r in _read(folder / "part2_recovery.csv") if r["narrow_estimate"]}
    medians: dict[str, dict[str, Decimal]] = {t: {} for t in CASE_TYPES}
    for r in _read(folder / "validation_results.csv"):  # Test 1: median from filing
        if r["public_median_months"]:
            medians[r["case_type"]]["filed"] = Decimal(r["public_median_months"])
    for r in _read(folder / "part2_stages.csv"):  # Test 5: remaining median at 12 and 24 months
        if r["public_median_months"]:
            medians[r["case_type"]][r["stage"]] = Decimal(r["public_median_months"])
    mdl_path = folder / "mdl_profiles.csv"
    mdl = [Decimal(r["narrow_recovery"]) for r in _read(mdl_path) if r["narrow_recovery"]] if mdl_path.exists() else []
    typical = Decimal(str(statistics.median(mdl))).quantize(Decimal("0.001")) if mdl else None
    return PublicInputs(recovery=recovery, median_months=medians, typical_mdl_recovery=typical)


def years_from_median(months: Decimal) -> Decimal:
    """A public median in months as the model's mean years (same spread as the model)."""
    return (months / 12 * MEDIAN_TO_MEAN).quantize(YEARS_PLACES)


def filed_probability(model: TransitionModel, case_type: str) -> Decimal:
    """The model's chance of recovery for a case of this type at filing."""
    probe = CaseInput(case_type=case_type, stage="filed", filed_date=date(2026, 1, 1),
                      projected_fee=Decimal(0), jurisdiction="")
    return model.outlook(probe).probability


def build_scenarios(inputs: PublicInputs, base: TransitionModel) -> dict[str, TransitionModel]:
    """The five scenarios of Analysis C, in report order.

    Recovery: each case type's probabilities at every stage are multiplied by
    public estimate / the model's probability at filing (the public data has no stages).
    """
    filed = {t: filed_probability(base, t) for t in CASE_TYPES}
    scale = {t: (inputs.recovery[t] / filed[t]).quantize(SCALE_PLACES)
             for t in inputs.recovery if t in filed}
    years = {t: {stage: years_from_median(m) for stage, m in stages.items()}
             for t, stages in inputs.median_months.items() if stages}
    scenarios: dict[str, TransitionModel] = {
        "Current model": base,
        "Public recovery": AdjustedTransitionModel(base, probability_scale=scale),
        "Public timing": AdjustedTransitionModel(base, years=years),
        "Public recovery and timing": AdjustedTransitionModel(base, probability_scale=scale, years=years),
    }
    if inputs.typical_mdl_recovery is not None:
        mdl_scale = (inputs.typical_mdl_recovery / filed["mass_tort"]).quantize(SCALE_PLACES)
        scenarios["Typical-MDL recovery for mass torts"] = AdjustedTransitionModel(
            base, probability_scale={"mass_tort": mdl_scale})
    return scenarios


@dataclass(frozen=True)
class ScenarioResult:
    scenario: str
    present_value: Decimal
    counted_value: Decimal
    borrowing_base: Decimal
    available_credit: Decimal
    shortfall: Decimal  # how far the loan exceeds the borrowing base (0 if it does not)
    coverage_ratio: Decimal | None
    coverage_breached: bool


def revalue(
    cases: list[CaseInput],
    scenarios: dict[str, TransitionModel],
    *,
    advance_rates: dict[str, Decimal],
    concentration_limits: dict[str, Decimal],
    commitment: Decimal,
    outstanding: Decimal,
    min_coverage_ratio: Decimal,
) -> list[ScenarioResult]:
    """One firm under every scenario, through the same valuation, borrowing base and
    covenant code the app uses."""
    results = []
    for name, model in scenarios.items():
        valuation = value_portfolio(cases, model)
        base = compute_borrowing_base(
            cases, valuation.case_valuations, advance_rates=advance_rates,
            concentration_limits=concentration_limits, commitment=commitment, outstanding=outstanding,
        )
        cov = check_covenants(base, outstanding=outstanding, min_coverage_ratio=min_coverage_ratio)
        results.append(ScenarioResult(
            scenario=name, present_value=base.total_present_value, counted_value=base.counted_value,
            borrowing_base=base.borrowing_base, available_credit=base.available_credit,
            shortfall=cov.borrowing_base_deficiency,
            coverage_ratio=cov.coverage_ratio, coverage_breached=cov.coverage_breached,
        ))
    return results
