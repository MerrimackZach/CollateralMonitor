from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from engine.curves import Curve
from engine.inputs import CaseInput


@dataclass(frozen=True)
class StageOutlook:
    probability: Decimal  # chance of a recovery (win or settlement)
    years_remaining: Decimal  # expected time until resolution
    # When set, timing follows this curve (a recalibrated version) instead of a lognormal
    # around years_remaining, and present value averages the discount over the curve.
    curve: Curve | None = None


class TransitionModel(Protocol):
    """Anything with an outlook() method can value cases.

    Swapping in a more refined model later means writing a new class like this
    one. The valuation code does not change.
    """

    def outlook(self, case: CaseInput) -> StageOutlook: ...


# Illustrative values from docs/assumptions.md
_PROBABILITY = {
    "mass_tort": {"filed": "0.55", "discovery": "0.65", "settlement_talks": "0.80"},
    "class_action": {"filed": "0.45", "discovery": "0.60", "settlement_talks": "0.75"},
    "pi": {"filed": "0.65", "discovery": "0.75", "settlement_talks": "0.88"},
}

_YEARS = {
    "mass_tort": {"filed": "5.0", "discovery": "3.5", "settlement_talks": "1.5"},
    "class_action": {"filed": "4.0", "discovery": "2.5", "settlement_talks": "1.0"},
    "pi": {"filed": "2.0", "discovery": "1.2", "settlement_talks": "0.5"},
}


class LookupTransitionModel:
    """Baseline model: probability and duration looked up by case type and stage.

    With no tables it uses the values above (assumption version 1). An assumption version
    passes its own tables, as text, so the figures stay exact decimals.
    """

    def __init__(
        self,
        probability: dict[str, dict[str, str]] | None = None,
        years: dict[str, dict[str, str]] | None = None,
    ):
        self.probability = probability or _PROBABILITY
        self.years = years or _YEARS

    def outlook(self, case: CaseInput) -> StageOutlook:
        try:
            return StageOutlook(
                probability=Decimal(self.probability[case.case_type][case.stage]),
                years_remaining=Decimal(self.years[case.case_type][case.stage]),
            )
        except KeyError:
            raise ValueError(
                f"No assumptions for {case.case_type!r} at stage {case.stage!r}"
            ) from None


class CurveTransitionModel:
    """A recalibrated version: a timing curve and a recovery chance per case type and stage.

    Built from an approved assumption version (docs/recalibration_plan.md). Cells it does not
    hold fall back to the baseline model, so a version can change some cells and not others.
    """

    def __init__(
        self,
        cells: dict[tuple[str, str], tuple[Curve, Decimal]],
        fallback: TransitionModel | None = None,
    ):
        self.cells = cells
        self.fallback = fallback or LookupTransitionModel()

    def outlook(self, case: CaseInput) -> StageOutlook:
        cell = self.cells.get((case.case_type, case.stage))
        if cell is None:
            return self.fallback.outlook(case)
        curve, probability = cell
        return StageOutlook(
            probability=probability,
            years_remaining=Decimal(str(round(curve.mean_years(), 4))),
            curve=curve,
        )
