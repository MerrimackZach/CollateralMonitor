"""The lending range: safe, middle and aggressive (recalibration step 5c).

docs/recalibration_plan.md, addenda 1, 2 and 5. Pure: assumptions in, assumptions out.

For each cell the candidates are the original assumption (version 1), the middle version
(the one in force, or a proposal being reviewed), and the low and high ends of the public
data (validation/public_ranges.py). Safe takes the lowest recovery and, month by month,
the slowest curve; aggressive the highest and the fastest. Middle is the version itself.

The slider moves the assumptions, not the dollars: position 0 is safe, 50 middle and 100
aggressive, and every position in between mixes the recovery chances and the curves.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import numpy as np

from engine.assumptions import CellAssumption
from engine.curves import Curve
from engine.review import timing_curve

POSITIONS = tuple(range(0, 101, 5))  # 21 slider steps, 5 points apart
MIDDLE = 50
PROBABILITY_PLACES = Decimal("0.0001")


@dataclass(frozen=True)
class PublicEnds:
    """The low and high ends of the court data for one cell. Any part can be missing."""

    recovery_low: Decimal | None
    recovery_high: Decimal | None
    fast: Curve | None  # 10th percentile of share still open, month by month
    slow: Curve | None  # 90th percentile


def ends_from_json(ranges: dict) -> dict[tuple[str, str], PublicEnds]:
    """validation/output/public_ranges.json, keyed by (case type, stage)."""
    def number(v):
        return None if v is None else Decimal(str(v))

    def curve(v):
        return None if v is None else Curve(tuple(float(x) for x in v))

    return {
        (c["case_type"], c["stage"]): PublicEnds(number(c["recovery_low"]), number(c["recovery_high"]),
                                                 curve(c["fast"]), curve(c["slow"]))
        for c in ranges["cells"]
    }


def _with(cell: CellAssumption, probability: Decimal, share_open: np.ndarray) -> CellAssumption:
    share = [float(v) for v in share_open]
    share[0] = 1.0  # a mix of curves that start at 1 starts at 1, whatever the rounding
    curve = Curve(tuple(share))
    return CellAssumption(cell.case_type, cell.stage, probability,
                          Decimal(str(round(curve.mean_years(), 4))), curve)


def range_cells(original: list[CellAssumption], middle: list[CellAssumption],
                ends: dict[tuple[str, str], PublicEnds]) -> tuple[list[CellAssumption], list[CellAssumption]]:
    """(safe, aggressive). A cell without public data ranges over the original and middle only."""
    base = {(c.case_type, c.stage): c for c in original}
    safe, aggressive = [], []
    for m in middle:
        key = (m.case_type, m.stage)
        e = ends.get(key, PublicEnds(None, None, None, None))
        o = base[key]
        chances = [o.probability, m.probability] + [p for p in (e.recovery_low, e.recovery_high) if p is not None]
        curves = np.array([timing_curve(o).share_open, timing_curve(m).share_open]
                          + [c.share_open for c in (e.fast, e.slow) if c is not None])
        safe.append(_with(m, min(chances), curves.max(axis=0)))  # most still open: slowest
        aggressive.append(_with(m, max(chances), curves.min(axis=0)))
    return safe, aggressive


def has_public_data(ends: dict[tuple[str, str], PublicEnds], cell: CellAssumption) -> bool:
    e = ends.get((cell.case_type, cell.stage))
    return e is not None and (e.recovery_low is not None or e.fast is not None)


def slider_cells(safe: list[CellAssumption], middle: list[CellAssumption], aggressive: list[CellAssumption],
                 position: int) -> list[CellAssumption]:
    """The assumptions at a slider position. 50 is the middle version itself, unchanged."""
    if not 0 <= position <= 100:
        raise ValueError("the slider runs from 0 to 100")
    if position == MIDDLE:
        return list(middle)
    if position == 0:
        return list(safe)
    if position == 100:
        return list(aggressive)
    lower, upper = (safe, middle) if position < MIDDLE else (middle, aggressive)
    t = Decimal(position % MIDDLE) / MIDDLE  # share of the way from lower to upper
    cells = []
    for a, b in zip(lower, upper):
        probability = (a.probability + (b.probability - a.probability) * t).quantize(PROBABILITY_PLACES)
        share = (1 - float(t)) * np.asarray(timing_curve(a).share_open) + float(t) * np.asarray(timing_curve(b).share_open)
        cells.append(_with(a, probability, share))
    return cells
