"""Public-data validation, part 2 (docs/public_data_validation_plan_2.md).

Run from the repository root (after extract_idb.py):

    python validation/compare_part2.py

It covers Tests 3 to 6: the whole curve, fitted lognormal parameters,
later stages and narrowed recovery (Tests 5 and 6 live in stages_recovery.py). It reuses part 1's cohort, groups and Kaplan-Meier estimate
(compare_assumptions.py) and writes:

    docs/public_data_validation_2.md            the part-2 results so far
    validation/output/part2_stages.csv          Test 5, one row per case type and stage
    validation/output/part2_recovery.csv        Test 6, one row per case type
    validation/output/part2_fits.csv            one row per case type: Tests 3 and 4
    validation/output/part2_curves.csv          share open by age: public (with 95% band),
                                                model, and fitted lognormal, for charts
"""

from __future__ import annotations

import sys
from datetime import date
from math import exp, log, sqrt
from pathlib import Path

import compare_assumptions as ca
import numpy as np
import pandas as pd
import stages_recovery as sr
from scipy import optimize, stats

HERE = Path(__file__).resolve().parent
DOC = HERE.parent / "docs" / "public_data_validation_2.md"
FITS = HERE / "output" / "part2_fits.csv"
STAGES = HERE / "output" / "part2_stages.csv"
RECOVERY = HERE / "output" / "part2_recovery.csv"
CURVES = HERE / "output" / "part2_curves.csv"

WINDOW_MONTHS = 60.0  # Test 3 compares curves from 0 to 60 months
GRID = np.arange(0.0, WINDOW_MONTHS + 0.5, 0.5)  # chart points, every half month
Z95 = stats.norm.ppf(0.975)
MIN_MONTHS = 0.5 / ca.MONTH_DAYS  # half a day: a case filed and ended the same day

# Pass marks, from the plan
CURVE_GAP = 0.10
MEAN_RATIO = (0.5, 1.5)
SIGMA_POINTS = 0.25
SHAPE_GAP = 0.05


# ---------- Kaplan-Meier with confidence bands ----------

def km_with_band(months: pd.Series, ended: pd.Series) -> pd.DataFrame:
    """Part 1's Kaplan-Meier curve plus a 95% band (Greenwood's variance, on the
    log(-log) scale so the band stays between 0 and 1; the same method lifelines uses)."""
    data = pd.DataFrame({"months": months.astype(float), "ended": ended.astype(bool)}).dropna()
    at_risk = len(data)
    share, greenwood = 1.0, 0.0
    rows = [{"months": 0.0, "share_open": 1.0, "low": 1.0, "high": 1.0}]
    for t, group in data.groupby("months", sort=True):
        d = int(group["ended"].sum())
        if d:
            share *= 1 - d / at_risk
            if at_risk > d:
                greenwood += d / (at_risk * (at_risk - d))
            if 0 < share < 1:
                se = sqrt(greenwood) / abs(log(share))
                low = share ** exp(Z95 * se)
                high = share ** exp(-Z95 * se)
            else:
                low = high = share
            rows.append({"months": float(t), "share_open": share, "low": low, "high": high})
        at_risk -= len(group)
    return pd.DataFrame(rows)


def step_value(curve: pd.DataFrame, at: np.ndarray, column: str = "share_open") -> np.ndarray:
    """Value of a step curve at each time in `at` (the last step at or before it)."""
    idx = np.searchsorted(curve["months"].to_numpy(), at, side="right") - 1
    return curve[column].to_numpy()[idx]


# ---------- lognormal curves and fitting ----------

def lognormal_open(months: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    """Share still open at each age for a lognormal with log-mean mu and spread sigma (months)."""
    months = np.maximum(np.asarray(months, dtype=float), 1e-12)
    return stats.norm.sf((np.log(months) - mu) / sigma)


def model_mu(mean_years: float, sigma: float = ca.SIGMA) -> float:
    """The model's lognormal log-mean in months: its mean is mean_years."""
    return log(12 * mean_years) - sigma**2 / 2


def fit_lognormal(months: pd.Series, ended: pd.Series) -> dict:
    """Maximum-likelihood lognormal for durations where some cases are still open.

    A case that ended contributes the density at its time; a case still open
    contributes the chance of lasting at least that long. Returns mu, sigma, the
    mean in years, and 95% confidence intervals from the curvature of the fit.
    """
    t = np.maximum(months.to_numpy(dtype=float), MIN_MONTHS)
    e = ended.to_numpy(dtype=bool)
    log_t = np.log(t)

    def neg_log_likelihood(params: np.ndarray) -> float:
        mu, log_sigma = params
        sigma = exp(log_sigma)
        z = (log_t - mu) / sigma
        events = stats.norm.logpdf(z[e]) - log_sigma - log_t[e]
        still_open = stats.norm.logsf(z[~e])
        return -(events.sum() + still_open.sum())

    start = np.array([log_t[e].mean() if e.any() else log_t.mean(), 0.0])
    result = optimize.minimize(neg_log_likelihood, start, method="Nelder-Mead",
                               options={"xatol": 1e-8, "fatol": 1e-8, "maxiter": 4000})
    mu, log_sigma = result.x
    try:
        cov = np.linalg.inv(_hessian(neg_log_likelihood, result.x))
    except np.linalg.LinAlgError:  # no curvature to measure (e.g. a group with no resolved cases)
        cov = np.full((2, 2), np.nan)
    with np.errstate(invalid="ignore"):  # a tiny group can give a useless curvature: its CI comes out blank
        se_mu, se_log_sigma = np.sqrt(np.diag(cov))
    sigma = exp(log_sigma)

    # mean (months) = exp(mu + sigma^2 / 2); its standard error by the delta method
    mean_months = exp(mu + sigma**2 / 2)
    grad = np.array([mean_months, mean_months * sigma**2])  # d mean / d (mu, log sigma)
    with np.errstate(invalid="ignore"):
        se_mean = float(np.sqrt(grad @ cov @ grad))
    return {
        "mu": mu, "sigma": sigma,
        "sigma_low": exp(log_sigma - Z95 * se_log_sigma), "sigma_high": exp(log_sigma + Z95 * se_log_sigma),
        "mean_years": mean_months / 12,
        "mean_years_low": (mean_months - Z95 * se_mean) / 12, "mean_years_high": (mean_months + Z95 * se_mean) / 12,
        "se_mu": se_mu, "converged": bool(result.success),
    }


def _hessian(f, x: np.ndarray, step: float = 1e-4) -> np.ndarray:
    """Second derivatives of f at x by central differences."""
    n = len(x)
    h = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            ei, ej = np.eye(n)[i] * step, np.eye(n)[j] * step
            h[i, j] = (f(x + ei + ej) - f(x + ei - ej) - f(x - ei + ej) + f(x - ei - ej)) / (4 * step**2)
    return h


def largest_gap(curve: pd.DataFrame, mu: float, sigma: float, window: float = WINDOW_MONTHS) -> float:
    """Largest vertical gap between a step curve and a lognormal within the window.

    A step curve jumps at each event time, so both the value just before and just
    after each jump are compared, plus the window's end.
    """
    inside = curve[curve["months"] <= window]
    times = inside["months"].to_numpy()
    after = inside["share_open"].to_numpy()
    before = np.concatenate([[1.0], after[:-1]])
    smooth = lognormal_open(times, mu, sigma)
    end_gap = abs(after[-1] - lognormal_open(np.array([window]), mu, sigma)[0])
    return float(max(np.abs(after - smooth).max(), np.abs(before - smooth).max(), end_gap))


# ---------- Tests 3 and 4 ----------

def evaluate(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tests 3 and 4 for every case type. Returns (fits, chart curves)."""
    cohort = ca.cohort(df)
    fits, charts = [], []
    for case_type, g in ca.groups(cohort).items():
        _, mean_years = ca.MODEL[case_type]
        curve = km_with_band(g["followed_months"], g["resolved"])
        m_mu = model_mu(mean_years)
        fit = fit_lognormal(g["followed_months"], g["resolved"])

        model_gap = largest_gap(curve, m_mu, ca.SIGMA)
        shape_gap = largest_gap(curve, fit["mu"], fit["sigma"])
        mean_ratio = mean_years / fit["mean_years"]
        open_at_end = float(step_value(curve, np.array([WINDOW_MONTHS]))[0])
        fits.append({
            "case_type": case_type, "cases": len(g), "resolved": int(g["resolved"].sum()),
            "open_at_60_months": round(open_at_end, 3),
            "model_curve_gap": round(model_gap, 3), "curve_pass": model_gap <= CURVE_GAP,
            "model_mean_years": mean_years,
            "fitted_mean_years": round(fit["mean_years"], 2),
            "fitted_mean_low": round(fit["mean_years_low"], 2), "fitted_mean_high": round(fit["mean_years_high"], 2),
            "mean_ratio": round(mean_ratio, 2), "mean_pass": MEAN_RATIO[0] <= mean_ratio <= MEAN_RATIO[1],
            "model_sigma": ca.SIGMA, "fitted_sigma": round(fit["sigma"], 3),
            "fitted_sigma_low": round(fit["sigma_low"], 3), "fitted_sigma_high": round(fit["sigma_high"], 3),
            "sigma_pass": abs(ca.SIGMA - fit["sigma"]) <= SIGMA_POINTS,
            "shape_gap": round(shape_gap, 3), "shape_ok": shape_gap <= SHAPE_GAP,
            "fit_converged": fit["converged"],
        })
        charts.append(pd.DataFrame({
            "case_type": case_type, "months": GRID,
            "public": step_value(curve, GRID), "public_low": step_value(curve, GRID, "low"),
            "public_high": step_value(curve, GRID, "high"),
            "model": lognormal_open(GRID, m_mu, ca.SIGMA),
            "fitted": lognormal_open(GRID, fit["mu"], fit["sigma"]),
        }))
    return pd.DataFrame(fits), pd.concat(charts, ignore_index=True)


# ---------- write-up ----------

def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _verdict(passed: bool) -> str:
    return "pass" if passed else "**miss**"


def write_markdown(fits: pd.DataFrame, path: Path = DOC, today: date | None = None,
                   extra: list[str] | None = None) -> None:
    lines = [
        "# Public-data validation, part 2: results",
        "",
        f"Generated by `python validation/compare_part2.py` on {(today or date.today()).isoformat()}, following "
        "`docs/public_data_validation_plan_2.md` (committed before this script). Same cohort and groups as part 1: "
        "federal cases filed from 2021-10-01, followed to 2026-09-30, transfers and remands censored.",
        "",
        "## Test 3: the whole curve",
        "",
        "| Case type | Cases (resolved) | Largest gap, model vs public (0 to 60 months) | Result | Still open at 60 months |",
        "|---|---|---|---|---|",
    ]
    for _, r in fits.iterrows():
        lines.append(f"| `{r['case_type']}` | {r['cases']:,} ({r['resolved']:,}) | {_pct(r['model_curve_gap'])} | "
                     f"{_verdict(r['curve_pass'])} | {_pct(r['open_at_60_months'])} |")
    lines += [
        "",
        f"Pass mark: largest gap {round(100 * CURVE_GAP)} percentage points or less. The public curves and their 95% "
        "bands are in `validation/output/part2_curves.csv`.",
        "",
        "## Test 4: fitted lognormal parameters",
        "",
        "| Case type | Model mean | Fitted mean (95% CI) | Ratio | Result | Model σ | Fitted σ (95% CI) | Result | "
        "Lognormal shape gap |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for _, r in fits.iterrows():
        shape = _pct(r["shape_gap"]) + ("" if r["shape_ok"] else " (poor fit)")
        caveat = "" if r["shape_ok"] else ", not meaningful: poor shape fit"
        lines.append(
            f"| `{r['case_type']}` | {r['model_mean_years']} y | {r['fitted_mean_years']} y "
            f"({r['fitted_mean_low']} to {r['fitted_mean_high']}{caveat}) | {r['mean_ratio']}x | "
            f"{_verdict(r['mean_pass'])} | "
            f"{r['model_sigma']} | {r['fitted_sigma']} ({r['fitted_sigma_low']} to {r['fitted_sigma_high']}) | "
            f"{_verdict(r['sigma_pass'])} | {shape} |"
        )
    poor = fits[~fits["shape_ok"]]["case_type"].tolist()
    lines += [
        "",
        f"Pass marks: model mean within ±50% of the fitted mean; model σ within ±{SIGMA_POINTS} of the fitted σ. "
        f"A shape gap above {_pct(SHAPE_GAP)} means a lognormal does not describe the group well, so its fitted "
        "parameters should be read with caution"
        + (f"; that applies to: {', '.join(f'`{t}`' for t in poor)}." if poor else "; every group is within it."),
        "",
        "The fitted mean extrapolates past the five-year window for groups with many cases still open at 60 months "
        "(last column of Test 3). The confidence intervals cover sampling noise only, not that extrapolation. "
        "When a lognormal fits poorly, its fitted mean is driven by the shape it forces onto the data, not by "
        "the cases, so it is reported but marked not meaningful.",
        "",
        *(extra or []),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main(slim: Path | None = None, today: date | None = None) -> int:
    import idb_analysis  # same folder

    slim = slim or idb_analysis.SOURCE
    if not slim.exists():
        print(f"{slim} not found: run validation/extract_idb.py first")
        return 1
    df = idb_analysis.load(slim)
    fits, charts = evaluate(df)
    cohort = ca.cohort(df)
    stages, recovery = sr.stage_tests(cohort), sr.recovery_tests(cohort)
    FITS.parent.mkdir(parents=True, exist_ok=True)
    fits.to_csv(FITS, index=False, lineterminator="\n")
    charts.round(4).to_csv(CURVES, index=False, lineterminator="\n")
    stages.to_csv(STAGES, index=False, lineterminator="\n")
    recovery.to_csv(RECOVERY, index=False, lineterminator="\n")
    write_markdown(fits, DOC, today=today, extra=sr.markdown(stages, recovery))
    print(fits.to_string(index=False))
    print(stages.to_string(index=False))
    print(recovery.to_string(index=False))
    print(f"\nwrote docs/{DOC.name}, {FITS.name}, {CURVES.name}, {STAGES.name}, {RECOVERY.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
