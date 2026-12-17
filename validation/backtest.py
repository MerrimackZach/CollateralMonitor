"""Backtest, step 4: score the predictions and write the results (docs/backtest_plan.md).

Run from the repository root:

    python validation/backtest.py --rehearsal    made-up outcomes, written to a temporary folder
    python validation/backtest.py                the one real run

The rehearsal gives every case a made-up ending, before and after each freeze date, so it
exercises every line on the full file without showing a real result. The real run writes:

    validation/output/backtest_scores.csv        every score, range and verdict
    validation/output/backtest_calibration.csv   predicted vs actual, bin by bin
    validation/output/backtest_coverage.csv      cases scored, left out and filled in
    docs/backtest.md and two charts in docs/images/

It refuses to run a second time unless told --again, because the plan allows one run:
anything changed after it belongs in a dated addendum.

Details the plan left open are settled in its addendum of 2026-12-16.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import backtest_predictors as bp
import backtest_report as report
import backtest_scoring as bs
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PREDICTORS = ("benchmark", "stage", "engine", "type_average")
JUDGED = ("stage", "engine")  # the two with pass marks
ENGINE_ONLY = "engine_answered_only"
SCOPES = ("all", *bp.CASE_TYPES)

YEAR, TWO_YEARS, REPEAT_2023, REPEAT_2025 = bp.SETTINGS
TESTS = {  # test: (what is asked, headline setting, repeats)
    "Test 7": ("ended", YEAR, (REPEAT_2023, REPEAT_2025)),
    "Test 8": ("ended", TWO_YEARS, ()),
    "Test 9": ("recovered", TWO_YEARS, (REPEAT_2023, REPEAT_2025)),
}


# ---------- what actually happened ----------

def outcomes(public: pd.DataFrame, cases: pd.Index, setting: bp.Setting) -> pd.DataFrame:
    """What happened to each case by the end of the window: ended, moved or open."""
    found = public.loc[cases]
    in_window = bp.end_dates(found) <= setting.window_end
    ended = in_window & found["resolved"].eq(1)
    moved = in_window & found["resolved"].eq(0) & found["outcome"].ne(bp.STILL_OPEN)
    status = pd.Series("open", index=cases).mask(ended, "ended").mask(moved, "moved")
    return pd.DataFrame({"status": status, "recovered": found["recovered"].astype(float).where(ended),
                         "paper_closure": ended & found["paper_closure"].eq(1)})


# ---------- turning a question into predictions and yes/no outcomes ----------

@dataclass(frozen=True)
class Question:
    """The cases that can be scored for one question, ready for backtest_scoring."""

    cases: pd.DataFrame  # case_type and group
    predicted: pd.DataFrame  # one column per predictor, engine gaps filled with the benchmark
    happened: pd.Series
    answered: pd.Series  # whether the engine had an answer of its own


def ask(kind: str, predictions: pd.DataFrame, happened: pd.DataFrame, moved: str = "leave out") -> Question:
    """kind: "ended", "recovered" (among cases that ended) or "recovery" (ended in a recovery, every case).

    moved: what to do with cases that went to another court: "leave out", "not ended" or "ended".
    """
    if kind == "recovered":
        keep = happened["status"].eq("ended")
        result = happened["recovered"]
    else:
        keep = happened["status"].ne("moved") if moved == "leave out" else pd.Series(True, index=happened.index)
        ended = happened["status"].eq("ended") | (happened["status"].eq("moved") & (moved == "ended"))
        result = (ended & happened["recovered"].eq(1) if kind == "recovery" else ended).astype(float)
    p = predictions[keep]

    def chance(predictor: str, about: str) -> pd.Series:
        return p[f"{predictor}_{about}"].fillna(p[f"benchmark_{about}"])

    parts = ("ended", "recovered") if kind == "recovery" else (kind,)
    predicted = pd.DataFrame({name: pd.concat([chance(name, part) for part in parts], axis=1).prod(axis=1)
                              for name in PREDICTORS})
    answered = p[[f"engine_{part}" for part in parts]].notna().all(axis=1)
    return Question(p[["case_type", "group"]], predicted, result[keep], answered)


# ---------- scoring ----------

def score(q: Question, label: dict) -> tuple[list[dict], list[dict]]:
    """(score rows, calibration rows) for all cases together and for each case type."""
    scores, calibration = [], []
    for scope in SCOPES:
        inside = q.cases.index if scope == "all" else q.cases.index[q.cases["case_type"].eq(scope)]
        answered = inside[q.answered[inside]]
        share = len(answered) / len(inside) if len(inside) else 0.0
        everyone = {name: q.predicted.loc[inside, name] for name in PREDICTORS}
        own_answers = {"benchmark": q.predicted.loc[answered, "benchmark"],
                       ENGINE_ONLY: q.predicted.loc[answered, "engine"]}
        for rows, predictions in ((inside, everyone), (answered, own_answers)):
            groups = q.cases.loc[rows, "group"]
            if groups.nunique() < 2:  # no 95% range is possible
                continue
            happened = q.happened[rows]
            compared = bs.compare_with_benchmark(predictions, happened, groups)
            for name, c in compared.items():
                if rows is answered and name == "benchmark":
                    continue  # only there to compare with
                table = bs.calibration_table(predictions[name], happened)
                gap = bs.calibration_gap(table)
                marked = name in JUDGED or name == ENGINE_ONLY
                scores.append({
                    **label, "scope": scope, "predictor": name, "cases": len(rows), "groups": groups.nunique(),
                    "happened": happened.mean(), "predicted": predictions[name].mean(),
                    "brier": c.brier, "brier_low": c.brier_range.low, "brier_high": c.brier_range.high,
                    "benchmark_brier": compared["benchmark"].brier, "difference": c.difference,
                    "difference_low": c.difference_range.low, "difference_high": c.difference_range.high,
                    "skill": c.skill, "log_loss": bs.log_loss(predictions[name], happened), "calibration_gap": gap,
                    "beats_benchmark": bs.beats_benchmark(c.difference_range) if marked else None,
                    "calibrated": bs.is_calibrated(gap) if marked else None,
                    "engine_answered": share,
                })
                calibration += [{**label, "scope": scope, "predictor": name, **b} for b in table.to_dict("records")]
    return scores, calibration


def evaluate(public_for: Callable[[bp.Setting], pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Every test, repeat and sensitivity check. Returns the three results tables."""
    scores, calibration, coverage = [], [], []

    def add(check: str, test: str, setting: bp.Setting, q: Question) -> None:
        label = {"check": check, "test": test, "freeze": setting.freeze.date().isoformat(), "months": setting.months}
        s, c = score(q, label)
        scores.extend(s)
        calibration.extend(c)

    for setting in bp.SETTINGS:
        public = public_for(setting)
        frozen = bp.freeze(public, setting.freeze)
        predictions = bp.predict(frozen, setting)
        if len(predictions) != setting.plan_cases:
            raise AssertionError(f"{len(predictions):,} cases to predict, but the plan says {setting.plan_cases:,}")
        bp.check_engine(frozen, setting, predictions)  # stops the run at any difference
        happened = outcomes(public, predictions.index, setting)
        largest = predictions.loc[predictions["case_type"].eq("mass_tort"), "mdl_docket"].value_counts().index[0]
        without_largest = predictions["mdl_docket"].ne(largest).fillna(True).astype(bool)

        for scope in SCOPES:
            here = predictions["case_type"].eq(scope) | (scope == "all")
            now, then = predictions[here], happened[here]
            done = then["status"].eq("ended")
            coverage.append({
                "freeze": setting.freeze.date().isoformat(), "months": setting.months, "scope": scope,
                "to_predict": len(now), "moved_court": int(then["status"].eq("moved").sum()),
                "ended": int(done.sum()), "still_open": int(then["status"].eq("open").sum()),
                "paper_closures": int(then["paper_closure"].sum()),
                "engine_answered_ending": int(now["engine_ended"].notna().sum()),
                "engine_answered_recovery": int(now.loc[done, "engine_recovered"].notna().sum()),
                "largest_mdl": largest, "in_largest_mdl": int(now["mdl_docket"].eq(largest).sum()),
            })

        for test, (kind, headline, repeats) in TESTS.items():
            if setting in repeats:
                add("repeat", test, setting, ask(kind, predictions, happened))
            if setting != headline:
                continue
            add("headline", test, setting, ask(kind, predictions, happened))
            if kind == "ended":
                for moved in ("not ended", "ended"):
                    add(f"transfers count as {moved}", test, setting, ask(kind, predictions, happened, moved))
            add("without the largest MDL", test, setting,
                ask(kind, predictions[without_largest], happened[without_largest]))
            no_paper = bp.predict(frozen, setting, paper_closures=False)
            real_endings = ~happened["paper_closure"]
            add("without paper closures", test, setting, ask(kind, no_paper[real_endings], happened[real_endings]))
            if test == "Test 9":
                add("ended in a recovery", test, setting, ask("recovery", predictions, happened))
        print(f"  scored {setting.freeze.date()}, {setting.months} months ahead")
    return {"scores": pd.DataFrame(scores), "calibration": pd.DataFrame(calibration),
            "coverage": pd.DataFrame(coverage)}


# ---------- running it ----------

def make_believe(public: pd.DataFrame, seed: int = 1) -> pd.DataFrame:
    """The cases with a made-up ending for every one that is over, for the rehearsal.

    Dates stay real, so the case counts still match the plan. scramble_future() then
    also replaces the dates after each freeze date. The past must be faked too: the
    benchmark's average for a later freeze date is the result of an earlier one.
    """
    rng = np.random.default_rng(seed)
    fake = public.copy()
    over = fake["outcome"].ne(bp.STILL_OPEN)
    n = int(over.sum())
    resolved = rng.integers(0, 2, n)
    fake.loc[over, "resolved"] = resolved
    fake.loc[over, "paper_closure"] = resolved * rng.integers(0, 2, n)
    fake.loc[over, "recovered"] = pd.array(np.where(resolved == 1, rng.integers(0, 2, n), None), dtype="Int64")
    fake.loc[over, "outcome"] = np.where(resolved == 1, "settled", "transferred or remanded")
    return fake


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score the backtest (docs/backtest_plan.md).")
    parser.add_argument("--rehearsal", action="store_true", help="use made-up outcomes and a temporary folder")
    parser.add_argument("--again", action="store_true", help="allow another real run (needs a dated addendum)")
    args = parser.parse_args(argv)

    root = Path(tempfile.gettempdir()) / "backtest_rehearsal" if args.rehearsal else HERE.parent
    doc = root / "docs" / "backtest.md"
    if doc.exists() and not args.rehearsal and not args.again:
        print(f"{doc} already exists. The plan allows one real run; to run again, record why in a dated "
              "addendum and add --again.")
        return 1

    public = bp.load_public_cases(bp.PUBLIC_CASES)
    if args.rehearsal:
        print("REHEARSAL: every outcome is made up")
        fake = make_believe(public)
        tables = evaluate(lambda setting: bp.scramble_future(fake, setting.freeze))
    else:
        print("real run")
        tables = evaluate(lambda setting: public)

    output, images = root / "validation" / "output", root / "docs" / "images"
    for folder in (output, images):
        folder.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(output / f"backtest_{name}.csv", index=False, lineterminator="\n", float_format="%.6g")
    report.calibration_chart(tables["calibration"], images / "backtest_calibration.png", args.rehearsal)
    report.difference_chart(tables["scores"], images / "backtest_difference.png", args.rehearsal)
    report.write_markdown(tables, doc, date.today(), args.rehearsal)
    if args.rehearsal:
        print(f"rehearsal finished; made-up results are in {root}")
    else:
        print("\n" + "\n".join(report.verdict_lines(tables["scores"])))
        print("\nwrote docs/backtest.md, 2 charts in docs/images/ and 3 files in validation/output/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
