"""Each firm's lending range: safe, middle and aggressive, and the slider (recalibration step 5c).

docs/recalibration_plan.md, addenda 1, 2 and 5. The middle is the version in force and
sets the official limit. Safe and aggressive guide the decision and never set a limit.

The dashboard (step 6) will show this. Until then, the other pages still use version 1
directly, so the middle here matches them only while version 1 is in force.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path

from fastapi import APIRouter, HTTPException
from sqlalchemy.orm import Session

from app import assumptions
from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.deps import SessionDep, get_firm_or_404
from app.services import load_case_inputs, load_facility_terms
from engine import lending_range as lr
from engine import review as rv
from engine.assumptions import CellAssumption, baseline_cells, cells_from_json
from engine.inputs import CaseInput
from engine.monitoring import covenant_status

# validation/public_ranges.py's output. PUBLIC_DATA_DIR moves it, as in docker-compose.yml.
OUTPUT = Path(os.getenv("PUBLIC_DATA_DIR") or Path(__file__).resolve().parents[2] / "validation" / "output")
RANGES = OUTPUT / "public_ranges.json"

AGGRESSIVE_NOTE = "For information only: the aggressive case never sets a limit."
SLIDER_NOTE = ("What-if only: positions other than 50 change nothing, and the official figure is the middle. "
               "A position is a share of the way between the assumptions, not a probability.")
POSITION_STATUS_NOTE = "Covenant status at slider positions leaves out the simulated breach check, to stay quick."

router = APIRouter(prefix="/firms/{firm_id}", tags=["lending range"])


@cache
def public_ends() -> dict[tuple[str, str], lr.PublicEnds]:
    if not RANGES.exists():
        raise FileNotFoundError(f"{RANGES.name} not found: run python validation/public_ranges.py")
    return lr.ends_from_json(json.loads(RANGES.read_text()))


@dataclass(frozen=True)
class CellRange:
    case_type: str
    stage: str
    public_data: bool  # False: this cell's range covers only the original and the middle
    recovery: tuple[Decimal, Decimal, Decimal]  # safe, middle, aggressive
    ended_12: tuple[float, float, float]  # share ending within 12 months: safe, middle, aggressive


@dataclass(frozen=True)
class Position:
    position: int  # 0 safe, 50 middle, 100 aggressive
    borrowing_base: Decimal
    available_credit: Decimal
    shortfall: Decimal  # how far the loan is above the borrowing base
    coverage_ratio: Decimal | None
    covenant_level: str  # without the simulated breach check
    official: bool  # True only at 50


@dataclass(frozen=True)
class LendingRange:
    firm_id: int
    version: int  # the middle
    outstanding: Decimal
    safe: rv.FirmFigures
    middle: rv.FirmFigures
    aggressive: rv.FirmFigures
    watch: bool  # the loan is above the safe borrowing base
    in_order: bool  # safe <= middle <= aggressive; the caps can rarely break this, and then the screen says so
    cells: list[CellRange]
    positions: list[Position]
    aggressive_note: str = AGGRESSIVE_NOTE
    slider_note: str = SLIDER_NOTE
    position_status_note: str = POSITION_STATUS_NOTE


def ranges_for(middle: list[CellAssumption]) -> tuple[list[CellAssumption], list[CellAssumption]]:
    return lr.range_cells(baseline_cells(), middle, public_ends())


def _position(cases: list[CaseInput], cells: list[CellAssumption], terms, position: int) -> Position:
    base, cov = rv.borrowing_base(cases, cells, terms)
    status = covenant_status(
        counted_value=base.counted_value, outstanding=terms.outstanding,
        min_coverage_ratio=terms.min_coverage_ratio, coverage_breached=cov.coverage_breached,
        borrowing_base_deficiency=cov.borrowing_base_deficiency, breach_range_high=None,
    )
    return Position(position, base.borrowing_base, base.available_credit, cov.borrowing_base_deficiency,
                    cov.coverage_ratio, status.level, position == lr.MIDDLE)


def lending_range(session: Session, firm_name: str, firm_id: int) -> LendingRange:
    version = assumptions.in_force(session)
    middle = cells_from_json(version.cells)
    safe, aggressive = ranges_for(middle)
    cases = load_case_inputs(session, firm_name)
    terms = load_facility_terms(session, firm_name)
    sim = {"correlations": ALERT_CORRELATIONS, "n_scenarios": ALERT_SCENARIOS, "seed": ALERT_SEED}
    figures = [rv.firm_figures(cases, c, terms, **sim) for c in (safe, middle, aggressive)]
    ends = public_ends()
    cells = [
        CellRange(m.case_type, m.stage, lr.has_public_data(ends, m), (s.probability, m.probability, a.probability),
                  tuple(round(rv.timing_curve(c).end_within(12), 4) for c in (s, m, a)))
        for s, m, a in zip(safe, middle, aggressive)
    ]
    positions = [_position(cases, lr.slider_cells(safe, middle, aggressive, p), terms, p) for p in lr.POSITIONS]
    bases = [f.borrowing_base for f in figures]
    return LendingRange(
        firm_id=firm_id, version=version.id, outstanding=terms.outstanding,
        safe=figures[0], middle=figures[1], aggressive=figures[2],
        watch=terms.outstanding > figures[0].borrowing_base,
        in_order=bases == sorted(bases), cells=cells, positions=positions,
    )


@router.get("/lending-range", response_model=LendingRange)
def get_lending_range(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    try:
        return lending_range(session, firm.name, firm.id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except ValueError as exc:  # the firm has no facility
        raise HTTPException(status_code=409, detail=str(exc)) from None
