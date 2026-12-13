"""Part 2, Analysis A: what drives duration and outcome (docs/public_data_validation_plan_2.md).

Run from the repository root (after extract_idb.py):

    python validation/drivers.py

Within each group (pi, class_action, mass_tort; same cohort as Tests 1 to 6),
cases are broken down by five factors: nature of suit, how the case arrived
(ORIGIN), court, fiscal year of filing and whether a party had no lawyer.
For each level: cases, Kaplan-Meier median, share open at 3 years and the
narrow recovery estimate from Test 6. Then one Cox proportional-hazards model
per group with all five factors together. Writes:
    docs/public_data_drivers.md                 the results, one table per group
    validation/output/drivers_levels.csv        one row per group, factor and level
    validation/output/drivers_cox.csv           hazard ratios with 95% confidence intervals

The Cox model needs lifelines (api/requirements.txt). It takes a minute or two
on the full file.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import compare_assumptions as ca
import idb_analysis as ia
import numpy as np
import pandas as pd
import stages_recovery as sr

HERE = Path(__file__).resolve().parent
DOC = HERE.parent / "docs" / "public_data_drivers.md"
LEVELS = HERE / "output" / "drivers_levels.csv"
COX = HERE / "output" / "drivers_cox.csv"
DISTRICT_NAMES = HERE / "district_names.csv"  # from district_names.py

FACTORS = {  # column: heading in the write-up
    "nos": "Nature of suit",
    "origin": "How the case arrived",
    "district": "Court",
    "fy_filed": "Fiscal year filed",
    "pro_se": "A party without a lawyer",
}
MIN_LEVEL = 200  # levels with fewer cases are merged into "other" (the plan)
TOP_DISTRICTS = 10
OPEN_AT_MONTHS = 36.0
OTHER = "other"
SHORTEST = 0.5 / ca.MONTH_DAYS  # half a day: a case ending the day it was filed still has a duration
PENALIZERS = (0.0, 0.01)  # try an unpenalized fit first; a tiny penalty only if it fails to converge
COX_COLUMNS = ["case_type", "factor", "level", "hazard_ratio", "ratio_low", "ratio_high", "reference", "penalizer"]

# ORIGIN codes in the IDB codebook. 8 to 12 are second to sixth reopenings.
ORIGIN_LABELS = {
    1: "original filing",
    2: "removed from state court",
    3: "remanded from appeals court",
    4: "reopened",
    5: "transferred from another district",
    6: "MDL transfer",
    7: "appeal from magistrate judge",
    13: "MDL direct filing",
}
REOPENED = {8, 9, 10, 11, 12}

# Nature-of-suit names (civil cover sheet, form JS 44) for the codes these groups use most.
NOS_LABELS = {
    110: "insurance", 190: "other contract", 195: "contract product liability", 245: "tort product liability",
    310: "airplane", 315: "airplane product liability", 320: "assault, libel and slander",
    330: "federal employers' liability", 340: "marine", 345: "marine product liability", 350: "motor vehicle",
    355: "motor vehicle product liability", 360: "other personal injury", 362: "medical malpractice",
    365: "personal injury product liability", 367: "health care and pharmaceutical product liability",
    368: "asbestos product liability", 370: "other fraud", 371: "truth in lending",
    380: "other personal property damage", 385: "property damage product liability", 440: "other civil rights",
    442: "employment discrimination", 480: "consumer credit", 485: "telephone consumer protection",
    710: "Fair Labor Standards Act", 720: "labor relations", 790: "other labor litigation", 791: "ERISA",
    850: "securities", 890: "other statutory actions", 410: "antitrust",
    445: "disability rights (employment)", 446: "disability rights (other)",
}


# ---------- factors ----------

def _label_codes(codes: pd.Series, labels: dict[int, str], prefix: str, show_code: bool = True) -> pd.Series:
    def label(code) -> str:
        if pd.isna(code):
            return "unknown"
        code = int(code)
        if code not in labels:
            return f"{prefix} {code}"
        return f"{code} {labels[code]}" if show_code else labels[code]
    return codes.map(label)


def district_names(path: Path = DISTRICT_NAMES) -> dict[str, str]:
    """Court code -> name ("3C" -> "S.D. Florida"); empty if district_names.py has not been run."""
    if not path.exists():
        return {}
    return dict(pd.read_csv(path, dtype=str).itertuples(index=False, name=None))


def merge_small(levels: pd.Series, min_cases: int = MIN_LEVEL) -> pd.Series:
    """Levels with fewer than `min_cases` cases become "other"."""
    counts = levels.value_counts()
    small = counts.index[counts < min_cases]
    return levels.where(~levels.isin(small), OTHER)


def factors(g: pd.DataFrame, min_cases: int = MIN_LEVEL, names: dict[str, str] | None = None) -> pd.DataFrame:
    """The five factors for each case in a group, as text labels, small levels merged."""
    names = district_names() if names is None else names
    f = pd.DataFrame(index=g.index)
    f["nos"] = _label_codes(g["nos"], NOS_LABELS, "NOS")
    origin = g["origin"].where(~g["origin"].isin(REOPENED), 4)  # every reopening counts as "reopened"
    f["origin"] = _label_codes(origin, ORIGIN_LABELS, "ORIGIN", show_code=False)
    district = g["district"].fillna("unknown")
    top = district.value_counts().index[:TOP_DISTRICTS]
    label = district.map(lambda d: f"{d} {names[d]}" if d in names else f"district {d}")
    f["district"] = label.where(district.isin(top), OTHER)
    f["fy_filed"] = "FY" + ia.fiscal_year(g["filed"]).astype(str)
    pro_se = pd.Series("unknown", index=g.index)
    pro_se[g["prose"].isin([0]).to_numpy(dtype=bool)] = "no"
    pro_se[g["prose"].isin([1, 2, 3]).to_numpy(dtype=bool)] = "yes"
    f["pro_se"] = pro_se
    for col in FACTORS:
        f[col] = merge_small(f[col], min_cases)
    return f


def ordered_levels(f: pd.DataFrame, factor: str) -> list[str]:
    """Most cases first (fiscal years in order); "other" last."""
    counts = f[factor].value_counts()
    levels = sorted(counts.index) if factor == "fy_filed" else list(counts.index)
    return [lv for lv in levels if lv != OTHER] + ([OTHER] if OTHER in counts.index else [])


# ---------- one row per level ----------

def narrow_recovered(done: pd.DataFrame) -> pd.Series:
    """Test 6's narrow estimate, case by case: settled, consent judgment, plaintiff judgment,
    or a voluntary dismissal more than 180 days after filing."""
    low = done["disp"].isin(ca.LOW_DISP) | done["judgment"].isin(ca.PLAINTIFF_JUDGMENT)
    late = done["disp"].isin([ca.VOLUNTARY]) & (done["months"] > sr.LATE_DAYS / ca.MONTH_DAYS)
    return (low | late).astype(bool)


def level_table(case_type: str, g: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for factor in FACTORS:
        for level in ordered_levels(f, factor):
            sub = g[f[factor].eq(level)]
            done = sub[sub["resolved"]]
            curve = ca.kaplan_meier(sub["followed_months"], sub["resolved"])
            median = ca.km_median(curve)
            row = {
                "case_type": case_type, "factor": factor, "level": level,
                "cases": len(sub), "resolved": len(done),
                "median_months": None if median is None else round(median, 1),
                "open_at_36_months": round(ca.km_share_open_at(curve, OPEN_AT_MONTHS), 3),
                "narrow_recovery": round(float(narrow_recovered(done).mean()), 3) if len(done) else None,
            }
            for outcome in ia.OUTCOMES:  # outcome shares among resolved cases
                if outcome != "transferred or remanded":  # never "resolved" (censored instead)
                    key = "share_" + outcome.replace(" ", "_")
                    row[key] = round(float(done["outcome"].eq(outcome).mean()), 3) if len(done) else None
            rows.append(row)
    return pd.DataFrame(rows)


# ---------- Cox model ----------

def design(f: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """One 0/1 column per level, leaving out each factor's reference level.

    The reference is the level with the most cases, or the earliest fiscal year
    ("other" never is). A factor with a single level carries no information and is left out.
    """
    columns, references = {}, {}
    for factor in FACTORS:
        levels = [lv for lv in f[factor].value_counts().index if lv != OTHER]
        if f[factor].nunique() < 2 or not levels:
            continue
        if factor == "fy_filed":
            levels = sorted(levels)
        references[factor] = levels[0]
        for level in f[factor].unique():
            if level != levels[0]:
                columns[f"{factor}={level}"] = f[factor].eq(level).astype(float)
    return pd.DataFrame(columns, index=f.index), references


def cox(case_type: str, g: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    """Hazard ratios for every level against its factor's reference, all factors together."""
    x, references = design(f)
    rows = [{"case_type": case_type, "factor": factor, "level": level, "hazard_ratio": 1.0,
             "ratio_low": None, "ratio_high": None, "reference": True, "penalizer": None}
            for factor, level in references.items()]
    if x.empty:
        return pd.DataFrame(rows, columns=COX_COLUMNS)
    from lifelines import CoxPHFitter
    from lifelines.exceptions import ConvergenceError

    data = x.assign(T=g["followed_months"].clip(lower=SHORTEST).astype(float), E=g["resolved"].astype(int))
    fit, used, error = None, None, None
    for penalizer in PENALIZERS:
        try:
            fit = CoxPHFitter(penalizer=penalizer).fit(data, duration_col="T", event_col="E")
            used = penalizer
            break
        except ConvergenceError as exc:
            error = exc
    if fit is None:
        raise error
    for name, r in fit.summary.iterrows():
        factor, level = str(name).split("=", 1)
        rows.append({"case_type": case_type, "factor": factor, "level": level,
                     "hazard_ratio": round(float(r["exp(coef)"]), 3),
                     "ratio_low": round(float(r["exp(coef) lower 95%"]), 3),
                     "ratio_high": round(float(r["exp(coef) upper 95%"]), 3),
                     "reference": False, "penalizer": used})
    return pd.DataFrame(rows, columns=COX_COLUMNS)


# ---------- write-up ----------

def _missing(x) -> bool:
    return x is None or pd.isna(x)


def _pct(x) -> str:
    return "n/a" if _missing(x) else f"{100 * x:.1f}%"


def _ratio(r) -> str:
    if r is None:
        return "not in model"
    if r["reference"]:
        return "1 (reference)"
    return f"{r['hazard_ratio']:.2f} ({r['ratio_low']:.2f} to {r['ratio_high']:.2f})"


def largest_effects(ratios: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    """The levels furthest from their reference whose interval excludes 1, "other" left out."""
    clear = ratios[~ratios["reference"] & ratios["level"].ne(OTHER)]
    clear = clear[(clear["ratio_low"] > 1) | (clear["ratio_high"] < 1)]
    distance = np.log(clear["hazard_ratio"].astype(float)).abs()
    return clear.loc[distance.sort_values(ascending=False).index[:n]]


def write_markdown(levels: pd.DataFrame, ratios: pd.DataFrame, path: Path = DOC, today: date | None = None) -> None:
    today = today or date.today()
    lines = [
        "# Public-data validation, part 2: what drives duration and outcome (Analysis A)",
        "",
        f"Generated by `python validation/drivers.py` on {today.isoformat()}, following Analysis A in "
        "`docs/public_data_validation_plan_2.md`. Same cohort and groups as Tests 1 to 6: federal cases filed from "
        "2021-10-01, followed to 2026-09-30, transfers and remands censored. Descriptive: no pass marks.",
        "",
        "How to read the tables:",
        "",
        "- **Median months** and **open at 3 years** come from each level's own Kaplan-Meier curve. \"Not reached\" "
        "means fewer than half of those cases had resolved by the end of the window.",
        "- **Narrow recovery** is Test 6's estimate among that level's resolved cases.",
        "- **Hazard ratio** comes from one Cox model per group with all five factors together. Above 1 means cases "
        "at that level resolve faster than the reference level of the same factor, holding the other four fixed; "
        "below 1 means slower. 2.00 means about twice the chance of resolving in any given month. The ratio is an "
        "average over the case's life (the model assumes it does not change with age).",
        f"- Levels with fewer than {MIN_LEVEL} cases are merged into \"other\". Courts outside each group's "
        f"{TOP_DISTRICTS} busiest are \"other\" too. Courts are shown by IDB district code and name "
        "(from the FJC codebook).",
        "- Later filing years have had less time to finish: the Kaplan-Meier figures and the Cox model account for "
        "that (open cases count as \"at least this long\"), but their estimates rest on the early part of a case's "
        "life.",
        "- These are associations in federal data, not causes: a court that looks slow may simply get harder cases.",
        "",
    ]
    for case_type in levels["case_type"].unique():
        lv = levels[levels["case_type"].eq(case_type)]
        rt = ratios[ratios["case_type"].eq(case_type)]
        lookup = {(r["factor"], r["level"]): r for _, r in rt.iterrows()}
        total = int(lv[lv["factor"].eq("nos")]["cases"].sum())
        lines += [
            f"## `{case_type}` ({total:,} cases)",
            "",
        ]
        effects = largest_effects(rt) if len(rt) else rt
        if len(effects):
            lines.append("Largest effects (95% interval clear of 1):")
            lines.append("")
            for _, r in effects.iterrows():
                faster = "faster" if r["hazard_ratio"] > 1 else "slower"
                ref = rt[rt["factor"].eq(r["factor"]) & rt["reference"]]["level"].iloc[0]
                lines.append(f"- {FACTORS[r['factor']]}: **{r['level']}** resolves {faster} than {ref} "
                             f"(hazard ratio {_ratio(r)}).")
            lines.append("")
        penalized = rt["penalizer"].dropna()
        if len(penalized) and penalized.iloc[0] > 0:
            lines += [f"The Cox model needed a small penalty ({penalized.iloc[0]}) to converge.", ""]
        lines += [
            "| Factor | Level | Cases | Median months | Open at 3 years | Narrow recovery | Hazard ratio (95% CI) |",
            "|---|---|---|---|---|---|---|",
        ]
        for _, r in lv.iterrows():
            median = "not reached" if _missing(r["median_months"]) else f"{r['median_months']:.1f}"
            lines.append(
                f"| {FACTORS[r['factor']]} | {r['level']} | {r['cases']:,} | {median} | "
                f"{_pct(r['open_at_36_months'])} | {_pct(r['narrow_recovery'])} | "
                f"{_ratio(lookup.get((r['factor'], r['level'])))} |"
            )
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def evaluate(df: pd.DataFrame, min_cases: int = MIN_LEVEL) -> tuple[pd.DataFrame, pd.DataFrame]:
    levels, ratios = [], []
    for case_type, g in ca.groups(ca.cohort(df)).items():
        f = factors(g, min_cases)
        levels.append(level_table(case_type, g, f))
        print(f"fitting Cox model for {case_type} ({len(g):,} cases)...", flush=True)
        ratios.append(cox(case_type, g, f))
    return pd.concat(levels, ignore_index=True), pd.concat(ratios, ignore_index=True)


def main(slim: Path | None = None, today: date | None = None) -> int:
    slim = slim or ia.SOURCE
    if not slim.exists():
        print(f"{slim} not found: run validation/extract_idb.py first")
        return 1
    levels, ratios = evaluate(ia.load(slim))
    LEVELS.parent.mkdir(parents=True, exist_ok=True)
    levels.to_csv(LEVELS, index=False, lineterminator="\n")
    ratios.to_csv(COX, index=False, lineterminator="\n")
    write_markdown(levels, ratios, DOC, today=today)
    for case_type in ratios["case_type"].unique():
        rt = ratios[ratios["case_type"].eq(case_type)]
        print(f"\n{case_type}: largest effects")
        print(largest_effects(rt)[["factor", "level", "hazard_ratio", "ratio_low", "ratio_high"]].to_string(index=False))
    print(f"\nwrote docs/{DOC.name}, {LEVELS.name}, {COX.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
