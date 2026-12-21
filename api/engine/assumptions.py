"""Assumption versions as plain data (recalibration step 5, docs/recalibration_plan.md).

A version holds one cell per case type and stage: a recovery chance, an expected time,
and, if recalibrated, a timing curve. This file turns a version into a TransitionModel
and back into JSON. No database here: app/assumptions.py stores the versions.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from engine.curves import Curve
from engine.transition import (
    _PROBABILITY,
    _YEARS,
    CurveTransitionModel,
    LookupTransitionModel,
    TransitionModel,
)


@dataclass(frozen=True)
class CellAssumption:
    case_type: str
    stage: str
    probability: Decimal  # chance of a recovery
    years: Decimal  # expected time left; with a curve, the curve's own average
    curve: Curve | None = None  # None: today's lognormal around `years`, discounted at `years`


def baseline_cells() -> list[CellAssumption]:
    """Version 1: the illustrative assumptions in docs/assumptions.md."""
    return [
        CellAssumption(case_type, stage, Decimal(_PROBABILITY[case_type][stage]), Decimal(_YEARS[case_type][stage]))
        for case_type in _PROBABILITY
        for stage in _PROBABILITY[case_type]
    ]


def model_from_cells(cells: list[CellAssumption]) -> TransitionModel:
    """The TransitionModel a version describes. Cells without a curve value exactly as today."""
    probability: dict[str, dict[str, str]] = {}
    years: dict[str, dict[str, str]] = {}
    for c in cells:
        probability.setdefault(c.case_type, {})[c.stage] = str(c.probability)
        years.setdefault(c.case_type, {})[c.stage] = str(c.years)
    table = LookupTransitionModel(probability, years)
    curved = {(c.case_type, c.stage): (c.curve, c.probability) for c in cells if c.curve is not None}
    return CurveTransitionModel(curved, fallback=table) if curved else table


def cells_to_json(cells: list[CellAssumption]) -> list[dict]:
    """Decimals as text, so nothing is rounded on the way into the database and back."""
    return [
        {"case_type": c.case_type, "stage": c.stage, "probability": str(c.probability), "years": str(c.years),
         "curve": None if c.curve is None else list(c.curve.share_open)}
        for c in cells
    ]


def cells_from_json(rows: list[dict]) -> list[CellAssumption]:
    return [
        CellAssumption(
            r["case_type"], r["stage"], Decimal(r["probability"]), Decimal(r["years"]),
            None if r.get("curve") is None else Curve(tuple(float(v) for v in r["curve"])),
        )
        for r in rows
    ]
