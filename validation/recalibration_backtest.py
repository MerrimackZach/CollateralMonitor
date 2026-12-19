"""Recalibration, step 3: choose k, then test the blend once (docs/recalibration_plan.md).

Run from the repository root:

    python validation/recalibration_backtest.py --rehearsal    invented cases, written to a temporary folder
    python validation/recalibration_backtest.py                the one real run

1. Choose k: blend the public curves with today's assumptions at each k, using data to
   2023-09-30 and to 2024-09-30, and score cases open on those dates over the next 12 months.
   One k for timing and one for recovery, each the best average Brier score over the three
   case types (equal weight) and the two dates; near-ties go to the larger, more cautious k.
2. Tests 10 and 11: with k fixed, build the blend from data to 2025-09-30 and score it
   against today's stage model on the cases open that day. A case type passes when the
   95% range of the difference in Brier score is entirely below zero.

The real run writes:
    validation/output/recalibration_k.csv       every k's score, by date and case type
    validation/output/recalibration_scores.csv  Tests 10 and 11, and the extra results
    validation/output/recalibration_cells.csv   what the blend did to each cell
    docs/recalibration.md and docs/images/recalibration_k.png

It refuses to run a second time unless told --again: anything changed after the real run
belongs in a dated addendum. Details are settled in the plan's addendum 3.
"""

from __future__ import annotations

import argparse
import math
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import backtest as bt
import backtest_predictors as bp
import backtest_scoring as bs
import matplotlib
import numpy as np
import pandas as pd
import public_curves as pc

from engine.curves import credibility, curve_from_data

matplotlib.use("Agg")  # draw to files, with no window
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
K_VALUES = (0, 5, 10, 20, 40, 80, 160, math.inf)
NEAR_TIE = 0.01
CHOOSE_ON = (bp.SETTINGS[2], bp.SETTINGS[0])  # 2023-09-30 and 2024-09-30, 12 months ahead
TEST = bp.SETTINGS[3]  # 2025-09-30, 12 months ahead
ALSO_24 = bp.SETTINGS[1]  # 2024-09-30, 24 months ahead: reported, no pass mark
PARTS = {"timing": "ended", "recovery": "recovered"}
SCOPES = ("all", *bp.CASE_TYPES)
NAMES = {"stage": "Today's stage model", "blend": "Blend", "data_only": "Data only (k = 0)",
         "engine": "Comparable cases"}
TYPE_NAMES = {"all": "All cases", "mass_tort": "Mass torts", "pi": "Personal injury", "class_action": "Class actions"}


def k_label(k: float) -> str:
    return "never" if math.isinf(k) else str(int(k))


# ---------- the blend for each cell ----------

def blend_table(cells: dict, months: int, k_timing: float, k_recovery: float) -> pd.DataFrame:
    """For every case type and stage: today's figures, the public ones, the weights and the blend.

    A cell with no public data keeps today's figures (Z = 0). At Z = 0 the blend is exactly
    today's stage model, because it starts from the stage model's own numbers.
    """
    rows = []
    for case_type in bp.CASE_TYPES:
        for stage in pc.STAGES:
            original_ended, original_recovered = bp.stage_model(case_type, stage, months)
            cell = cells.get((case_type, stage))
            public_ended = public_recovered = None
            z_t = z_r = 0.0
            if cell is not None and len(cell.observed) > months:  # the data reaches the horizon
                public_ended = curve_from_data(cell.observed).end_within(months)
                z_t = credibility(cell.effective_groups, k_timing)
            if cell is not None and cell.recovery is not None:
                public_recovered = cell.recovery
                z_r = credibility(cell.recovery_groups, k_recovery)
            rows.append({
                "case_type": case_type, "stage": stage,
                "n_timing": cell.effective_groups if cell else 0.0, "z_timing": z_t,
                "original_ended": original_ended, "public_ended": public_ended,
                "ended": z_t * (public_ended or 0.0) + (1 - z_t) * original_ended,
                "n_recovery": cell.recovery_groups if cell else 0.0, "z_recovery": z_r,
                "original_recovered": original_recovered, "public_recovered": public_recovered,
                "recovered": z_r * (public_recovered or 0.0) + (1 - z_r) * original_recovered,
            })
    return pd.DataFrame(rows).set_index(["case_type", "stage"])


def blended(predictions: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """Each case's blended chances, looked up by its case type and stage."""
    keys = pd.MultiIndex.from_frame(predictions[["case_type", "stage"]])
    return table.loc[keys, ["ended", "recovered"]].set_axis(predictions.index)


# ---------- one freeze date's data ----------

@dataclass(frozen=True)
class Dated:
    setting: bp.Setting
    predictions: pd.DataFrame  # backtest_predictors.predict: stage model, engine, groups
    happened: pd.DataFrame  # backtest.outcomes: ended, moved or open
    cells: dict  # public_curves.public_cells, from data known on the freeze date


def gather(public: pd.DataFrame, setting: bp.Setting) -> Dated:
    frozen = bp.freeze(public, setting.freeze)
    predictions = bp.predict(frozen, setting)
    return Dated(setting, predictions, bt.outcomes(public, predictions.index, setting),
                 pc.public_cells(public, setting.freeze))


def scored(part: str, d: Dated) -> tuple[pd.Index, pd.Series]:
    """The cases a part is scored on, and what happened to them (1 or 0)."""
    if part == "timing":  # cases that moved court have no known ending
        keep = d.happened.index[d.happened["status"].ne("moved")]
        return keep, d.happened.loc[keep, "status"].eq("ended").astype(float)
    keep = d.happened.index[d.happened["status"].eq("ended")]
    return keep, d.happened.loc[keep, "recovered"].astype(float)


# ---------- step 1: choose k ----------

def k_scores(dates: list[Dated]) -> pd.DataFrame:
    """The Brier score of every k, for each part, date and case type."""
    rows = []
    for d in dates:
        for k in K_VALUES:
            chances = blended(d.predictions, blend_table(d.cells, d.setting.months, k, k))
            for part, column in PARTS.items():
                keep, y = scored(part, d)
                for case_type in bp.CASE_TYPES:
                    mine = keep[d.predictions.loc[keep, "case_type"].eq(case_type)]
                    if len(mine) == 0:  # nothing to score: left out of this date's average
                        continue
                    rows.append({"part": part, "k": k, "freeze": d.setting.freeze.date().isoformat(),
                                 "case_type": case_type, "cases": len(mine),
                                 "brier": bs.brier_score(chances.loc[mine, column], y[mine])})
    return pd.DataFrame(rows)


def average_by_k(scores: pd.DataFrame) -> pd.DataFrame:
    """Equal weight to each case type, then to each date."""
    by_date = scores.groupby(["part", "k", "freeze"])["brier"].mean()
    return by_date.groupby(["part", "k"]).mean().rename("average").reset_index()


def choose_k(averages: pd.DataFrame, part: str) -> float:
    """The best average score; among those within 1% of it, the largest k."""
    mine = averages[averages["part"].eq(part)]
    best = mine["average"].min()
    return float(mine.loc[mine["average"] <= best * (1 + NEAR_TIE), "k"].max())


# ---------- step 2: Tests 10 and 11 ----------

def test_scores(d: Dated, k_timing: float, k_recovery: float, label: str, marks: bool) -> list[dict]:
    """Blend, data only, and the engine against today's stage model, for all cases and each type."""
    choice = blended(d.predictions, blend_table(d.cells, d.setting.months, k_timing, k_recovery))
    data_only = blended(d.predictions, blend_table(d.cells, d.setting.months, 0, 0))
    rows = []
    for part, column in PARTS.items():
        keep, y = scored(part, d)
        p = d.predictions.loc[keep]
        predictors = {
            "stage": p[f"stage_{column}"],
            "blend": choice.loc[keep, column],
            "data_only": data_only.loc[keep, column],
            "engine": p[f"engine_{column}"].fillna(p[f"stage_{column}"]),
        }
        for scope in SCOPES:
            inside = keep if scope == "all" else keep[p["case_type"].eq(scope)]
            if len(inside) == 0 or p.loc[inside, "group"].nunique() < 2:
                continue
            compared = bs.compare_with_benchmark({n: s[inside] for n, s in predictors.items()}, y[inside],
                                                 p.loc[inside, "group"], benchmark="stage")
            for name, c in compared.items():
                gap = bs.calibration_gap(bs.calibration_table(predictors[name][inside], y[inside]))
                judged = marks and name == "blend" and scope != "all"
                rows.append({
                    "check": label, "test": "Test 10" if part == "timing" else "Test 11", "part": part,
                    "freeze": d.setting.freeze.date().isoformat(), "months": d.setting.months, "scope": scope,
                    "predictor": name, "cases": len(inside), "groups": p.loc[inside, "group"].nunique(),
                    "predicted": float(predictors[name][inside].mean()), "happened": float(y[inside].mean()),
                    "brier": c.brier, "brier_low": c.brier_range.low, "brier_high": c.brier_range.high,
                    "stage_brier": compared["stage"].brier, "difference": c.difference,
                    "difference_low": c.difference_range.low, "difference_high": c.difference_range.high,
                    "calibration_gap": gap,
                    "verdict": bs.beats_benchmark(c.difference_range) if judged else None,
                })
    return rows


def cell_rows(d: Dated, k_timing: float, k_recovery: float) -> pd.DataFrame:
    table = blend_table(d.cells, d.setting.months, k_timing, k_recovery).reset_index()
    counts = d.predictions.groupby(["case_type", "stage"]).size().rename("cases_scored")
    return table.merge(counts.reset_index(), on=["case_type", "stage"], how="left").fillna({"cases_scored": 0})


def run(public: pd.DataFrame, plan_check: bool) -> dict:
    """Every step. plan_check: stop if the test date's case count differs from the plan."""
    chosen_on = [gather(public, s) for s in CHOOSE_ON]
    print("  gathered the two dates for choosing k")
    ks = k_scores(chosen_on)
    averages = average_by_k(ks)
    k_timing, k_recovery = choose_k(averages, "timing"), choose_k(averages, "recovery")
    print(f"  chose k: timing {k_label(k_timing)}, recovery {k_label(k_recovery)}")

    test = gather(public, TEST)
    if plan_check and len(test.predictions) != TEST.plan_cases:
        raise AssertionError(f"{len(test.predictions):,} cases on {TEST.freeze.date()}, plan says {TEST.plan_cases:,}")
    scores = test_scores(test, k_timing, k_recovery, "headline", marks=True)
    scores += [r for r in test_scores(gather(public, ALSO_24), k_timing, k_recovery, "24 months from 2024", False)
               if r["part"] == "timing"]
    print("  scored Tests 10 and 11")
    return {"k": ks, "averages": averages, "k_timing": k_timing, "k_recovery": k_recovery,
            "scores": pd.DataFrame(scores), "cells": cell_rows(test, k_timing, k_recovery)}


# ---------- invented cases for the rehearsal ----------

def invented_cases(n: int = 60_000, seed: int = 11) -> pd.DataFrame:
    """A made-up court file in the real file's layout: nothing in it comes from real cases."""
    rng = np.random.default_rng(seed)
    start, last = pd.Timestamp("2021-10-01"), pd.Timestamp("2026-09-30")
    case_type = rng.choice(["mass_tort", "pi", "class_action"], n, p=[0.6, 0.3, 0.1])
    filed = start + pd.to_timedelta(rng.integers(0, (last - start).days + 1, n), unit="D")
    mean_days = np.select([case_type == "pi", case_type == "class_action"], [500, 650], 900)
    lasts = rng.exponential(mean_days).astype(int)
    to_end = (last - filed).days.to_numpy()
    ended = lasts <= to_end
    kind = rng.choice(["settled", "voluntary dismissal", "transferred or remanded"], n, p=[0.55, 0.35, 0.1])
    resolved = ended & (kind != "transferred or remanded")
    mdl = np.where(case_type == "mass_tort", rng.choice(["9001", "9002", "9003", "9004", "9005"], n,
                                                        p=[0.5, 0.2, 0.15, 0.1, 0.05]), None)
    return pd.DataFrame({
        "case_type": case_type,
        "nos": pd.array(rng.choice([350, 365, 367], n), dtype="Int64"),
        "district": rng.choice([f"{i:02d}" for i in range(1, 41)], n),
        "mdl_docket": pd.array(mdl, dtype=object),
        "filed": filed,
        "followed_months": np.round(np.minimum(lasts, to_end) / bp.MONTH_DAYS, 3),
        "resolved": resolved.astype(int),
        "paper_closure": np.zeros(n, dtype=int),
        "recovered": pd.array(np.where(resolved, rng.random(n) < 0.7, None), dtype="Int64"),
        "outcome": np.where(ended, kind, bp.STILL_OPEN),
    })


# ---------- the write-up ----------

def _pct(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{100 * x:.1f}%"


def k_chart(averages: pd.DataFrame, k_timing: float, k_recovery: float, path: Path, rehearsal: bool) -> None:
    """Average Brier score at each k, one panel per part, with the chosen k marked."""
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6))
    spots = list(range(len(K_VALUES)))
    for ax, (part, chosen) in zip(axes, (("timing", k_timing), ("recovery", k_recovery))):
        mine = averages[averages["part"].eq(part)].set_index("k").loc[list(K_VALUES), "average"]
        ax.plot(spots, mine.to_numpy(), color="#378add", linewidth=2, marker="o", markersize=5, zorder=3)
        pick = K_VALUES.index(chosen)
        ax.scatter([pick], [mine.iloc[pick]], s=120, facecolor="none", edgecolor="#c0504d", linewidth=2, zorder=4)
        ax.annotate(f"chosen: k = {k_label(chosen)}", (pick, mine.iloc[pick]), textcoords="offset points",
                    xytext=(0, 12), ha="center", fontsize=8.5, color="#c0504d")
        ax.set_xticks(spots, [k_label(k) for k in K_VALUES], fontsize=8)
        ax.set_title(f"{part.capitalize()}: lower is better", loc="left", fontsize=10, color="#333333")
        ax.set_xlabel("k: evidence needed for half weight on the data", fontsize=8.5, color="#333333")
        ax.grid(True, axis="y", color="#e3e6e8")
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.tick_params(labelsize=8, colors="#6b7075")
    axes[0].set_ylabel("Average Brier score", fontsize=8.5, color="#333333")
    fig.suptitle("Choosing k on 2023 and 2024 (data only on the left, today's model on the right)", x=0.01,
                 ha="left", fontsize=11.5, fontweight="bold", color="#333333")
    if rehearsal:
        fig.text(0.5, 0.5, "REHEARSAL: invented cases", fontsize=26, color="#999999", alpha=0.35, rotation=15,
                 ha="center", va="center")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)


def decisions(scores: pd.DataFrame) -> dict[str, dict[str, str]]:
    """For each case type and part: the verdict that decides whether it may be recalibrated."""
    judged = scores[scores["verdict"].notna()]
    return {t: {part: judged.loc[judged["scope"].eq(t) & judged["part"].eq(part), "verdict"].iloc[0]
                for part in PARTS if (judged["scope"].eq(t) & judged["part"].eq(part)).any()}
            for t in bp.CASE_TYPES}


def write_markdown(result: dict, path: Path, today: date, rehearsal: bool) -> None:
    scores, cells, averages = result["scores"], result["cells"], result["averages"]
    k_t, k_r = result["k_timing"], result["k_recovery"]
    head = scores[scores["check"].eq("headline")]
    lines = ["# Recalibration: choosing k and testing the blend", ""]
    if rehearsal:
        lines += ["**REHEARSAL. Every case below is invented.**", ""]
    lines += [f"Generated by `python validation/recalibration_backtest.py` on {today.isoformat()}, following "
              "`docs/recalibration_plan.md` and its addenda, all committed before this code ran.", "",
              "## Decisions", "",
              "| Case type | Timing (Test 10) | Recovery (Test 11) |", "|---|---|---|"]
    word = {"pass": "**recalibrate**", "tie": "keep today's figures (tie)", "miss": "keep today's figures (miss)"}
    for t, parts in decisions(scores).items():
        lines.append(f"| {TYPE_NAMES[t]} | {word.get(parts.get('timing'), 'not tested')} | "
                     f"{word.get(parts.get('recovery'), 'not tested')} |")
    lines += ["", "A case type is recalibrated only where the blend beat today's model: the 95% range of the "
              "difference in Brier score was entirely below zero. Nothing changes in the app until a person "
              "approves a new assumption version (steps 4 to 6).", "",
              "## Choosing k", "",
              f"Chosen on data to 2023-09-30 and 2024-09-30: **k = {k_label(k_t)} for timing** and "
              f"**k = {k_label(k_r)} for recovery**. Scores are averaged with equal weight over the three case types, "
              "then over the two dates; among values within 1% of the best, the largest k wins.", "",
              "![Average Brier score at each k](images/recalibration_k.png)", "",
              "| k | Timing | Recovery |", "|---|---|---|"]
    table = averages.pivot(index="k", columns="part", values="average")
    for k in K_VALUES:
        lines.append(f"| {k_label(k)} | {table.loc[k, 'timing']:.4f} | {table.loc[k, 'recovery']:.4f} |")
    for test, question in (("Test 10", "Does the case end within 12 months?"),
                           ("Test 11", "Does a case that ended within 12 months recover?")):
        lines += ["", f"## {test}: {question[0].lower()}{question[1:]}", "",
                  "Cases open on 2025-09-30, blend built from data to that day. The difference is against today's "
                  "stage model; below zero is better.", "",
                  "| Group | Predictor | Cases | Predicted / happened | Brier (95% range) | Difference (95% range) | "
                  "Calibration gap | Verdict |", "|---|---|---|---|---|---|---|---|"]
        for _, r in head[head["test"].eq(test)].iterrows():
            diff = "" if r["predictor"] == "stage" else (
                f"{r['difference']:+.4f} ({r['difference_low']:+.4f} to {r['difference_high']:+.4f})")
            verdict = f"**{r['verdict']}**" if isinstance(r["verdict"], str) else ""
            lines.append(f"| {TYPE_NAMES[r['scope']]} | {NAMES[r['predictor']]} | {r['cases']:,} | "
                         f"{_pct(r['predicted'])} / {_pct(r['happened'])} | {r['brier']:.4f} ({r['brier_low']:.4f} "
                         f"to {r['brier_high']:.4f}) | {diff} | {100 * r['calibration_gap']:.1f} pts | {verdict} |")
    extra = scores[scores["check"].eq("24 months from 2024")]
    lines += ["", "## Also reported: 24 months from 2024-09-30", "",
              "Test 10 only checks the first 12 months of each curve, so this shows the next 12. No pass mark.", "",
              "| Group | Predictor | Cases | Predicted / happened | Brier | Difference from today's model |",
              "|---|---|---|---|---|---|"]
    for _, r in extra.iterrows():
        diff = "" if r["predictor"] == "stage" else f"{r['difference']:+.4f}"
        lines.append(f"| {TYPE_NAMES[r['scope']]} | {NAMES[r['predictor']]} | {r['cases']:,} | "
                     f"{_pct(r['predicted'])} / {_pct(r['happened'])} | {r['brier']:.4f} | {diff} |")
    lines += ["", "## What the blend did to each cell", "",
              "Data to 2025-09-30. *n* is the effective number of groups, and Z the weight on the data.", "",
              "| Case type | Stage | Cases scored | Ends within 12 months: today / data / blend (n, Z) | "
              "Recovery: today / data / blend (n, Z) |", "|---|---|---|---|---|"]
    for _, c in cells.iterrows():
        lines.append(
            f"| {TYPE_NAMES[c['case_type']]} | {c['stage']} | {int(c['cases_scored']):,} | "
            f"{_pct(c['original_ended'])} / {_pct(c['public_ended'])} / {_pct(c['ended'])} "
            f"({c['n_timing']:.1f}, {c['z_timing']:.2f}) | {_pct(c['original_recovered'])} / "
            f"{_pct(c['public_recovered'])} / {_pct(c['recovered'])} ({c['n_recovery']:.1f}, {c['z_recovery']:.2f}) |")
    lines += ["", "## Reading these results", "",
              "- **Public cases are not funder-vetted cases.** A pass means the blend predicted federal cases better, "
              "not that it is right for a funded portfolio.",
              "- Age stands in for stage. Recovery is a stand-in too: the data does not record who was paid.",
              "- The same cases appear at several dates, and the backtest's results were known when the plan was "
              "written, so this is a check, not independent proof.",
              "- The 95% ranges redraw whole MDLs and courts, so a few large MDLs make them wide.",
              "- Nothing in the app has changed. Steps 4 to 6 build assumption versions, the before-and-after view "
              "and approval.", "",
              "Every score is in `validation/output/recalibration_scores.csv`; every k's score by date and case type "
              "in `recalibration_k.csv`.", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def verdict_lines(scores: pd.DataFrame) -> list[str]:
    out = []
    for t, parts in decisions(scores).items():
        for part, v in parts.items():
            r = scores[scores["check"].eq("headline") & scores["scope"].eq(t) & scores["part"].eq(part)
                       & scores["predictor"].eq("blend")].iloc[0]
            out.append(f"- {TYPE_NAMES[t]}, {part}: {v} (Brier {r['brier']:.4f} against today's "
                       f"{r['stage_brier']:.4f}; predicted {_pct(r['predicted'])}, happened {_pct(r['happened'])})")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Choose k and test the blend (docs/recalibration_plan.md).")
    parser.add_argument("--rehearsal", action="store_true", help="use invented cases and a temporary folder")
    parser.add_argument("--again", action="store_true", help="allow another real run (needs a dated addendum)")
    args = parser.parse_args(argv)

    root = Path(tempfile.gettempdir()) / "recalibration_rehearsal" if args.rehearsal else HERE.parent
    doc = root / "docs" / "recalibration.md"
    if doc.exists() and not args.rehearsal and not args.again:
        print(f"{doc} already exists. The plan allows one real run; to run again, record why in a dated "
              "addendum and add --again.")
        return 1
    if args.rehearsal:
        print("REHEARSAL: every case is invented")
        result = run(invented_cases(), plan_check=False)
    else:
        print("real run")
        result = run(bp.load_public_cases(bp.PUBLIC_CASES), plan_check=True)

    output, images = root / "validation" / "output", root / "docs" / "images"
    for folder in (output, images):
        folder.mkdir(parents=True, exist_ok=True)
    for name in ("k", "scores", "cells"):
        result[name].to_csv(output / f"recalibration_{name}.csv", index=False, lineterminator="\n",
                            float_format="%.6g")
    k_chart(result["averages"], result["k_timing"], result["k_recovery"], images / "recalibration_k.png",
            args.rehearsal)
    write_markdown(result, doc, date.today(), args.rehearsal)
    print("\n" + "\n".join(verdict_lines(result["scores"])))
    print(f"\nwrote {doc}, a chart and 3 files" + (" (made-up results)" if args.rehearsal else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
