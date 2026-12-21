"""Recalibration, step 5: build the proposed assumption version (docs/recalibration_plan.md).

Run from the repository root:

    python validation/recalibration_proposal.py

It writes validation/output/recalibration_proposal.json, which the app stores as a proposed
version (python -m app.assumptions propose ...). Nothing in the app changes until a person
approves it.

What changes follows step 3's decisions (validation/output/recalibration_scores.csv) and k
(recalibration_k.csv): a case type that passed Test 10 gets blended timing curves for every
stage, and one that passed Test 11 a blended recovery chance. Everything else keeps
version 1's figures. Blends always start from version 1, never from a later version.
"""
from __future__ import annotations

import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

import backtest_predictors as bp
import pandas as pd
import public_curves as pc
import recalibration_backtest as rb

from engine.assumptions import CellAssumption, baseline_cells, cells_to_json
from engine.curves import (
    Curve,
    blend_curves,
    credibility,
    curve_from_data,
    lognormal_curve,
)
from engine.simulation import DURATION_SIGMA

OUTPUT = Path(__file__).resolve().parent / "output"
PROPOSAL = OUTPUT / "recalibration_proposal.json"
DIGITS = 6  # curve points are rounded to this many decimals: rounding keeps a curve from ever rising


def rounded(curve: Curve) -> Curve:
    return Curve(tuple(round(v, DIGITS) for v in curve.share_open))


def step3_choices(output: Path = OUTPUT) -> tuple[float, float, dict[str, dict[str, str]]]:
    """k for timing and recovery, and each case type's verdicts, from step 3's committed results."""
    averages = rb.average_by_k(pd.read_csv(output / "recalibration_k.csv"))
    decisions = rb.decisions(pd.read_csv(output / "recalibration_scores.csv"))
    return rb.choose_k(averages, "timing"), rb.choose_k(averages, "recovery"), decisions


def build(public: pd.DataFrame, data_end: pd.Timestamp, k_timing: float, k_recovery: float,
          decisions: dict[str, dict[str, str]]) -> dict:
    """The proposal: every cell's new figures, and how each was reached."""
    cells = pc.public_cells(public, data_end)
    rows = []
    for base in baseline_cells():
        cell = cells.get((base.case_type, base.stage))
        verdicts = decisions.get(base.case_type, {})
        detail: dict = {"timing_changed": False, "recovery_changed": False}
        curve, probability, years = None, base.probability, base.years
        if cell is not None:
            public_curve = curve_from_data(cell.observed) if len(cell.observed) > 12 else None
            data_months = len(cell.observed) - 1
            detail |= {
                "cases": cell.cases, "data_months": data_months,
                "n_timing": round(cell.effective_groups, 2), "n_recovery": round(cell.recovery_groups, 2),
                "public_recovery": None if cell.recovery is None else round(cell.recovery, 4),
                "public_ended_12": None if public_curve is None else round(public_curve.end_within(12), 4),
                "public_ended_24": None if public_curve is None or data_months < 24
                else round(public_curve.end_within(24), 4),
                "open_at_data_end": round(cell.observed[-1], 4),  # what the assumed tail has to carry
            }
            if verdicts.get("timing") == "pass" and public_curve is not None:
                z = credibility(cell.effective_groups, k_timing)
                original = lognormal_curve(float(base.years), DURATION_SIGMA)
                curve = rounded(blend_curves(public_curve, original, z))
                years = Decimal(str(round(curve.mean_years(), 4)))
                # The same blend with the data's assumed tail at half speed (addendum 4)
                half = rounded(blend_curves(curve_from_data(cell.observed, tail_speed=0.5), original, z))
                detail |= {"timing_changed": True, "z_timing": round(z, 4), "curve_half_tail": list(half.share_open)}
            if verdicts.get("recovery") == "pass" and cell.recovery is not None:
                z = credibility(cell.recovery_groups, k_recovery)
                probability = Decimal(str(round(z * cell.recovery + (1 - z) * float(base.probability), 4)))
                detail |= {"recovery_changed": True, "z_recovery": round(z, 4)}
        new = CellAssumption(base.case_type, base.stage, probability, years, curve)
        rows.append({**cells_to_json([new])[0], "detail": detail})
    return {
        "description": f"Recalibrated from federal court data to {data_end.date()}",
        "data_end": data_end.date().isoformat(),
        "k_timing": rb.k_label(k_timing), "k_recovery": rb.k_label(k_recovery),
        "decisions": decisions,
        "cells": rows,
    }


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    k_timing, k_recovery, decisions = step3_choices()
    proposal = build(bp.load_public_cases(bp.PUBLIC_CASES), pc.DATA_END, k_timing, k_recovery, decisions)
    proposal["source_sha256"] = file_sha256(bp.PUBLIC_CASES)
    PROPOSAL.write_text(json.dumps(proposal, indent=1) + "\n")
    print(f"k: timing {proposal['k_timing']}, recovery {proposal['k_recovery']}")
    print(f"{'case type':13}{'stage':17}{'recovery':>18}{'ends in 12 months':>22}{'expected years':>17}")
    base = {(c.case_type, c.stage): c for c in baseline_cells()}
    for row in proposal["cells"]:
        old = base[(row["case_type"], row["stage"])]
        new_12 = (1 - row["curve"][12]) if row["curve"] else bp.stage_model(row["case_type"], row["stage"], 12)[0]
        old_12 = bp.stage_model(row["case_type"], row["stage"], 12)[0]
        print(f"{row['case_type']:13}{row['stage']:17}{float(old.probability):>9.1%} -> {float(row['probability']):<6.1%}"
              f"{old_12:>12.1%} -> {new_12:<7.1%}{float(old.years):>8.2f} -> {float(row['years']):.2f}")
    print(f"wrote {PROPOSAL.relative_to(OUTPUT.parent.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
