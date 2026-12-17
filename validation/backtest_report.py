"""Backtest, step 4: the write-up and charts for validation/backtest.py.

Everything here displays numbers it is given; nothing is calculated beyond rounding.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")  # draw to files, with no window
import matplotlib.pyplot as plt  # noqa: E402

NAMES = {"benchmark": "Benchmark", "stage": "Stage model", "engine": "Comparable cases",
         "type_average": "One average per type", "engine_answered_only": "Comparable cases, own answers only"}
JUDGED = ("stage", "engine")
SCOPE_NAMES = {"all": "All cases", "mass_tort": "Mass torts", "pi": "Personal injury", "class_action": "Class actions"}
QUESTIONS = {"Test 7": "Ends within 12 months", "Test 8": "Ends within 24 months",
             "Test 9": "Recovers, if it ends within 24 months"}
COLOR = {"stage": "#C0504D", "engine": "#2a78d6", "benchmark": "#8A8F94"}
SHAPE = {"stage": "D", "engine": "o", "benchmark": "s"}
INK, MUTED, GRID = "#333333", "#6B7075", "#E3E6E8"
MIN_COVERAGE = 0.5


# ---------- small formatters ----------

def _pct(x: float, digits: int = 1) -> str:
    return "n/a" if pd.isna(x) else f"{100 * x:.{digits}f}%"


def _range(low: float, high: float) -> str:
    return f"{low:+.4f} to {high:+.4f}"


def _verdict(v: str) -> str:
    return "**miss**" if v == "miss" else v


# ---------- reading the scores table ----------

def rows(scores: pd.DataFrame, check: str, test: str, predictor: str, scope: str = "all") -> pd.DataFrame:
    return scores[scores["check"].eq(check) & scores["test"].eq(test) & scores["predictor"].eq(predictor)
                  & scores["scope"].eq(scope)]


def not_stable(scores: pd.DataFrame, test: str, predictor: str) -> list[str]:
    """Repeat dates whose benchmark verdict differs from the headline's."""
    headline = rows(scores, "headline", test, predictor).iloc[0]
    repeats = rows(scores, "repeat", test, predictor)
    return repeats.loc[repeats["beats_benchmark"].ne(headline["beats_benchmark"]), "freeze"].tolist()


def not_robust(scores: pd.DataFrame, test: str, predictor: str, mark: str) -> list[str]:
    """Sensitivity checks that change a headline verdict."""
    headline = rows(scores, "headline", test, predictor).iloc[0]
    checks = scores[scores["test"].eq(test) & scores["predictor"].eq(predictor) & scores["scope"].eq("all")
                    & ~scores["check"].isin(["headline", "repeat"])]
    return checks.loc[checks[mark].ne(headline[mark]), "check"].tolist()


def verdict_lines(scores: pd.DataFrame) -> list[str]:
    """One plain sentence per test and predictor, naming every case type where it does not win."""
    lines = []
    for test in QUESTIONS:
        for predictor in JUDGED:
            r = rows(scores, "headline", test, predictor).iloc[0]
            result = {"pass": "beats the benchmark", "tie": "ties the benchmark",
                      "miss": "does worse than the benchmark"}[r["beats_benchmark"]]
            by_type = scores[scores["check"].eq("headline") & scores["test"].eq(test)
                             & scores["predictor"].eq(predictor) & scores["scope"].ne("all")]
            others = [f"{SCOPE_NAMES[t['scope']].lower()} ({t['beats_benchmark']})" for _, t in by_type.iterrows()
                      if t["beats_benchmark"] != r["beats_benchmark"]]
            line = (f"- {test}, {NAMES[predictor].lower()}: {result} (Brier {r['brier']:.4f} against "
                    f"{r['benchmark_brier']:.4f}) and is {'' if r['calibrated'] == 'pass' else 'not '}calibrated "
                    f"(gap {100 * r['calibration_gap']:.1f} points). It predicted {_pct(r['predicted'])} on average; "
                    f"{_pct(r['happened'])} happened.")
            if others:
                line += f" Different by type: {', '.join(others)}."
            if predictor == "engine" and r["engine_answered"] < MIN_COVERAGE:
                line += f" Limited coverage: it answered only {_pct(r['engine_answered'], 0)} of cases itself."
            for mark, what in (("beats_benchmark", "benchmark verdict"), ("calibrated", "calibration verdict")):
                if changed := not_robust(scores, test, predictor, mark):
                    names = ", ".join(f'"{check}"' for check in changed)
                    line += f" The {what} is not robust: it changes under {names}."
            if dates := not_stable(scores, test, predictor):
                line += f" Not stable over time: the benchmark verdict differs from {' and '.join(dates)}."
            lines.append(line)
    return lines


# ---------- charts ----------

def _clean(ax) -> None:
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8, length=0)


def _save(fig, path: Path, rehearsal: bool) -> None:
    if rehearsal:
        fig.text(0.5, 0.5, "REHEARSAL: made-up outcomes", fontsize=30, color="#999999", alpha=0.35, rotation=20,
                 ha="center", va="center")
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)


def calibration_chart(calibration: pd.DataFrame, path: Path, rehearsal: bool = False) -> None:
    """Predicted against actual: one column per test, one row per predictor. Dot area shows the bin's cases."""
    shown = calibration[calibration["check"].eq("headline") & calibration["scope"].eq("all")]
    fig, axes = plt.subplots(2, 3, figsize=(10, 7.2), sharex=True, sharey=True)
    for column, (test, question) in enumerate(QUESTIONS.items()):
        here = shown[shown["test"].eq(test)]
        for row, predictor in enumerate(JUDGED):
            ax = axes[row, column]
            _clean(ax)
            ax.plot([0, 100], [0, 100], color=MUTED, linewidth=1.5, dashes=(4, 2.7), zorder=2)
            for name in ("benchmark", predictor):
                bins = here[here["predictor"].eq(name)]
                size = 45 + 500 * bins["cases"] / bins["cases"].sum() if name != "benchmark" else 60
                ax.scatter(100 * bins["predicted"], 100 * bins["actual"], s=size, color=COLOR[name],
                           marker=SHAPE[name], edgecolor="white", linewidth=1.5, zorder=4 if name == "benchmark" else 3)
            ax.set(xlim=(-9, 109), ylim=(-9, 109), xticks=range(0, 101, 25), yticks=range(0, 101, 25))
            ax.xaxis.set_major_formatter("{x:.0f}%")
            ax.yaxis.set_major_formatter("{x:.0f}%")
            if row == 0:
                ax.set_title(f"{test}: {question[0].lower()}{question[1:]}", fontsize=9.5, color=INK, loc="left")
            else:
                ax.set_xlabel("Predicted chance", fontsize=9, color=INK)
            if column == 0:
                ax.set_ylabel(f"{NAMES[predictor]}\nShare that happened", fontsize=9, color=INK)
    axes[0, 0].text(8, 95, "above the line: happened\nmore often than predicted", fontsize=7.5, color=MUTED, va="top")
    fig.suptitle("Did the predicted chances match what happened?", x=0.015, ha="left", fontsize=13, color=INK,
                 fontweight="bold")
    _legend(fig, ("stage", "engine", "benchmark"), "Dashed line: perfect calibration. Bigger dots hold more cases.")
    fig.tight_layout(rect=(0, 0.06, 1, 0.97))
    _save(fig, path, rehearsal)


def difference_chart(scores: pd.DataFrame, path: Path, rehearsal: bool = False) -> None:
    """Brier score minus the benchmark's, with its 95% range, for all cases and each case type."""
    fig, axes = plt.subplots(1, 3, figsize=(10, 4.2), sharey=True)
    for ax, (test, question) in zip(axes, QUESTIONS.items()):
        _clean(ax)
        ax.grid(False, axis="y")
        ax.axvline(0, color=MUTED, linewidth=1.5, dashes=(4, 2.7), zorder=2)
        for predictor, shift in (("stage", -0.16), ("engine", 0.16)):
            for i, scope in enumerate(SCOPE_NAMES):
                found = rows(scores, "headline", test, predictor, scope)
                if found.empty:
                    continue
                r = found.iloc[0]
                ax.plot([r["difference_low"], r["difference_high"]], [i + shift] * 2, color=COLOR[predictor],
                        linewidth=2, solid_capstyle="round", zorder=3)
                ax.scatter(r["difference"], i + shift, s=38, color=COLOR[predictor], marker=SHAPE[predictor],
                           edgecolor="white", linewidth=0.6, zorder=4)
        ax.set_title(f"{test}: {question[0].lower()}{question[1:]}", fontsize=9.5, color=INK, loc="left")
        ax.set_xlabel("← better than benchmark   worse →", fontsize=8.5, color=INK)
        ax.margins(x=0.12)
        ax.locator_params(axis="x", nbins=5)
    axes[0].set_yticks(range(len(SCOPE_NAMES)), SCOPE_NAMES.values(), fontsize=9, color=INK)
    axes[0].set_ylim(len(SCOPE_NAMES) - 0.5, -0.5)
    fig.suptitle("Is it better than one average for every case? Brier score minus the benchmark's", x=0.015, ha="left",
                 fontsize=13, color=INK, fontweight="bold")
    _legend(fig, ("stage", "engine"), "Dashed line: the benchmark. Bars: 95% range; a bar touching the line is a tie.")
    fig.tight_layout(rect=(0, 0.09, 1, 0.97))
    _save(fig, path, rehearsal)


def _legend(fig, names: tuple[str, ...], note: str) -> None:
    marks = [plt.Line2D([], [], linestyle="", marker=SHAPE[n], color=COLOR[n], markersize=7) for n in names]
    fig.legend(marks, [NAMES[n] for n in names], loc="lower left", bbox_to_anchor=(0.01, 0.0), ncols=len(names),
               frameon=False, fontsize=9, labelcolor=INK, handletextpad=0.2)
    fig.text(0.985, 0.025, note, fontsize=8.5, color=MUTED, ha="right", va="center")


# ---------- the document ----------

def _score_table(found: pd.DataFrame, first: str, label) -> list[str]:
    """A markdown table of score rows; label(row) fills the first column."""
    lines = [f"| {first} | Predictor | Cases | Predicted / happened | Brier (95% range) | Difference from benchmark "
             "(95% range) | Skill | Log loss | Beats benchmark | Calibration gap | Calibrated |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in found.iterrows():
        marked = isinstance(r["beats_benchmark"], str)
        base = r["predictor"] == "benchmark"
        difference = "" if base else f"{r['difference']:+.4f} ({_range(r['difference_low'], r['difference_high'])})"
        skill = "" if base or pd.isna(r["skill"]) else f"{r['skill']:+.2f}"
        lines.append(
            f"| {label(r)} | {NAMES[r['predictor']]} | {r['cases']:,} | "
            f"{_pct(r['predicted'])} / {_pct(r['happened'])} | "
            f"{r['brier']:.4f} ({r['brier_low']:.4f} to {r['brier_high']:.4f}) | {difference} | {skill} | "
            f"{r['log_loss']:.3f} | {_verdict(r['beats_benchmark']) if marked else ''} | "
            f"{100 * r['calibration_gap']:.1f} pts | {_verdict(r['calibrated']) if marked else ''} |"
        )
    return lines


def write_markdown(tables: dict[str, pd.DataFrame], path: Path, today: date, rehearsal: bool = False) -> None:
    scores, coverage = tables["scores"], tables["coverage"]
    headline = scores[scores["check"].eq("headline")]
    lines = ["# Backtest: results", ""]
    if rehearsal:
        lines += ["**REHEARSAL. Every outcome below is made up.**", ""]
    lines += [
        f"Generated by `python validation/backtest.py` on {today.isoformat()}, following `docs/backtest_plan.md` "
        "(committed before any backtest code; its addendum was added before this run). Each predictor saw only what "
        "was known on the freeze date and was scored on what happened next. Pass marks: the 95% range of the "
        "difference in Brier score is entirely below zero, and the calibration gap is 10 points or less.",
        "", "## Verdicts", "", *verdict_lines(scores), "",
        "![Predicted chances against what happened](images/backtest_calibration.png)", "",
        "![Brier score minus the benchmark's](images/backtest_difference.png)", "",
    ]
    for test, question in QUESTIONS.items():
        found = headline[headline["test"].eq(test)]
        r = found.iloc[0]
        lines += [f"## {test}: {question[0].lower()}{question[1:]}", "",
                  f"Freeze date {r['freeze']}, {r['months']} months ahead.", "",
                  *_score_table(found, "Group", lambda row: SCOPE_NAMES[row["scope"]]), ""]
    judged = scores["predictor"].isin(["benchmark", *JUDGED]) & scores["scope"].eq("all")
    lines += ["## Repeats at other freeze dates", "", "All cases together, 12 months ahead.", "",
              *_score_table(scores[scores["check"].eq("repeat") & judged].sort_values("test", kind="stable"),
                            "Test, freeze date", lambda row: f"{row['test']}, {row['freeze']}"), "",
              "## Sensitivity checks", "",
              "All cases together, at the headline setting. These sit beside the headline and never replace it.", "",
              *_score_table(scores[~scores["check"].isin(["headline", "repeat"]) & judged]
                            .sort_values("test", kind="stable"),
                            "Test, check", lambda row: f"{row['test']}, {row['check']}"), "",
              "## Cases scored, left out and filled in", "",
              "| Freeze date, horizon | Group | To predict | Moved court (left out) | Ended | Still open | "
              "Paper closures among ended | Engine answered: ending | Engine answered: recovery |",
              "|---|---|---|---|---|---|---|---|---|"]
    for _, c in coverage.iterrows():
        recovery = c["engine_answered_recovery"] / c["ended"] if c["ended"] else float("nan")
        lines.append(
            f"| {c['freeze']}, {c['months']} months | {SCOPE_NAMES[c['scope']]} | {c['to_predict']:,} | "
            f"{c['moved_court']:,} ({_pct(c['moved_court'] / c['to_predict'])}) | {c['ended']:,} | "
            f"{c['still_open']:,} | {c['paper_closures']:,} | "
            f"{_pct(c['engine_answered_ending'] / c['to_predict'])} | {_pct(recovery)} |")
    largest = coverage[coverage["scope"].eq("mass_tort")]
    lines += [
        "", "Where the engine had no answer, the benchmark's number was used. Largest mass-tort MDL being predicted: "
        + "; ".join(f"{c['freeze']} ({c['months']} months), MDL {c['largest_mdl']}, "
                    f"{_pct(c['in_largest_mdl'] / c['to_predict'], 0)} of mass torts" for _, c in largest.iterrows())
        + ".", "",
        "## Reading these results", "",
        "- **Public cases are not funder-vetted cases.** A lender funds cases it judged strong, so funded cases should "
        "recover more often and may take a different time to end. A pass means useful on federal cases in these "
        "years, not right for a funded portfolio.",
        "- Age stands in for stage (under 12 months filed, under 24 discovery, then settlement talks), so a miss can "
        "come from the stage model or from that stand-in. Test 8 only covers cases at the filed stage.",
        "- Recovery is a stand-in too: the data does not record who was paid. Test 9 covers only cases that ended "
        "within the window.",
        "- Nature of suit, MDL and class-action flags are as last recorded, which could slightly favor the "
        "comparable cases.",
        "- Federal courts only, cases filed from October 2021. The freeze dates share many of the same cases, so the "
        "repeats are a check, not independent proof.",
        "- The 95% ranges redraw whole MDLs and courts. They do not cover uncertainty in the benchmark's own average.",
        "- No assumption is changed here. Recalibration has its own plan.", "",
        "Every score, including each repeat and check by case type, is in `validation/output/backtest_scores.csv`.", "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
