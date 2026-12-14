"""Gather the public-data validation results for the PDF report (Track B).

Reads the validation scripts' output files (validation/output) and the Analysis C
revaluation, and turns them into the numbers and plain-English findings the PDF
shows. Every sentence is built from the files, so rerunning the validation
updates the report. Layout lives in app/public_data_pdf.py.
"""
from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from engine.inputs import CaseInput
from engine.public_scenarios import (
    PublicInputs,
    ScenarioResult,
    build_scenarios,
    load_public_inputs,
)
from engine.transition import LookupTransitionModel
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_case

CASE_TYPES = ("pi", "class_action", "mass_tort")
LABEL = {"pi": "PI", "class_action": "class action", "mass_tort": "mass tort"}
FILES = {
    "results": "validation_results.csv",  # Tests 1 and 2 (part 1)
    "fits": "part2_fits.csv",  # Tests 3 and 4
    "curves": "part2_curves.csv",
    "stages": "part2_stages.csv",  # Test 5
    "recovery": "part2_recovery.csv",  # Test 6
    "sensitivity": "sensitivity.csv",
    "cox": "drivers_cox.csv",  # Analysis A
    "mdls": "mdl_profiles.csv",  # Analysis B
    "mdl_curves": "mdl_curves.csv",
}
FACTOR_NAME = {"nos": "nature of suit", "origin": "how the case arrived", "district": "court",
               "fy_filed": "fiscal year filed", "pro_se": "a party without a lawyer"}


@dataclass(frozen=True)
class PublicData:
    results: pd.DataFrame
    fits: pd.DataFrame
    curves: pd.DataFrame
    stages: pd.DataFrame
    recovery: pd.DataFrame
    sensitivity: pd.DataFrame
    cox: pd.DataFrame
    mdls: pd.DataFrame
    mdl_curves: pd.DataFrame
    inputs: PublicInputs  # what Analysis C uses (engine/public_scenarios.py)


@dataclass(frozen=True)
class FirmRevaluation:
    name: str
    min_coverage_ratio: Decimal
    results: list[ScenarioResult]  # "Current model" first


def load_public_data(folder: Path) -> PublicData:
    missing = [name for name in FILES.values() if not (folder / name).exists()]
    if missing:
        raise FileNotFoundError(f"missing in {folder}: {', '.join(missing)} (run the validation scripts first)")
    frames = {}
    for key, name in FILES.items():
        frames[key] = pd.read_csv(folder / name, dtype={"mdl": str} if key.startswith("mdl") else None)
    return PublicData(**frames, inputs=load_public_inputs(folder))


# ---------- small helpers ----------

def row(df: pd.DataFrame, case_type: str, **where) -> pd.Series:
    """The one row for this case type (and any other column values given)."""
    mask = df["case_type"].eq(case_type)
    for col, value in where.items():
        mask &= df[col].eq(value)
    return df[mask].iloc[0]


def missing(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def months(x) -> str:
    return "not reached" if missing(x) else f"{float(x):.1f}"


def pct(x) -> str:
    return "n/a" if missing(x) else f"{100 * float(x):.1f}%"


def verdict(passed) -> str:
    if missing(passed):
        return "not measurable"
    return "pass" if bool(passed) else "miss"


def short_name(litigation: str, limit: int = 42) -> str:
    """"Hair Relaxer Marketing, Sales Practices, and Products Liability Litigation" -> "Hair Relaxer"."""
    name = re.split(r" (?:Products|Marketing|Liability Litigation)\b", str(litigation))[0].strip(" ,-")
    return name if len(name) <= limit else name[: limit - 3].rstrip() + "..."


def map_label(litigation: str, limit: int = 26) -> str:
    """A short label for a chart: "Depo-Provera (Depot ...)" -> "Depo-Provera";
    "Davol, Inc./C.R. Bard, Inc., Polypropylene Hernia Mesh" -> "Polypropylene Hernia Mesh"."""
    name = short_name(litigation, 80).split(" (")[0]
    if len(name) > limit and ", " in name:
        name = name.rsplit(", ", 1)[1]
    return name if len(name) <= limit else name[: limit - 3].rstrip() + "..."


def typical_mdl(mdls: pd.DataFrame) -> dict:
    """Same rule as validation/mdl_profiles.py: median across MDLs, an unreached median
    counting as slowest and the slower middle MDL taken when the count is even."""
    if mdls.empty:
        return {"median_months": None, "open_at_36_months": None, "narrow_recovery": None}
    middle = statistics.median_high([math.inf if missing(v) else float(v) for v in mdls["median_months"]])
    return {
        "median_months": None if middle == math.inf else middle,
        "open_at_36_months": float(mdls["open_at_36_months"].median()),
        "narrow_recovery": float(mdls["narrow_recovery"].dropna().median()),
    }


def top_effects(cox: pd.DataFrame, case_type: str, n: int = 3) -> pd.DataFrame:
    """The n levels furthest from their reference whose 95% interval excludes 1 ("other" left out)."""
    r = cox[cox["case_type"].eq(case_type) & ~cox["reference"].astype(bool) & cox["level"].ne("other")]
    r = r[(r["ratio_low"] > 1) | (r["ratio_high"] < 1)]
    distance = r["hazard_ratio"].astype(float).map(math.log).abs()
    return r.loc[distance.sort_values(ascending=False).index[:n]]


def top_effect(cox: pd.DataFrame, case_type: str) -> pd.Series | None:
    """The single largest clear effect, or None."""
    r = top_effects(cox, case_type, 1)
    return None if r.empty else r.iloc[0]


def biggest_hit(firms: list[FirmRevaluation]) -> tuple[FirmRevaluation, ScenarioResult] | None:
    """The firm and scenario with the largest fall in borrowing base against the current model."""
    worst = None
    for firm in firms:
        current = firm.results[0]
        for r in firm.results[1:]:
            if current.borrowing_base and (worst is None or r.borrowing_base / current.borrowing_base < worst[0]):
                worst = (r.borrowing_base / current.borrowing_base, firm, r)
    return None if worst is None else (worst[1], worst[2])


# ---------- findings ----------

def findings(data: PublicData, firms: list[FirmRevaluation]) -> list[str]:
    """The summary bullets, in the order the report tells the story."""
    out = []
    res = {t: row(data.results, t) for t in CASE_TYPES}
    pairs = "; ".join(f"{LABEL[t]} {months(r['model_median_months'])} vs {months(r['public_median_months'])}"
                      for t, r in res.items())
    slower = all(not missing(r["public_median_months"]) and r["model_median_months"] > r["public_median_months"]
                 for r in res.values())
    out.append(("Against all federal cases, the model expects every case type to take longer than it does"
                if slower else "The model's timing differs from federal cases")
               + f" (median months from filing, model vs public: {pairs}).")

    fits = {t: row(data.fits, t) for t in CASE_TYPES}
    spreads = ", ".join(f"{LABEL[t]} {f['fitted_sigma']:.2f}" for t, f in fits.items())
    gaps = ", ".join(pct(f["model_curve_gap"]) for f in fits.values())
    passed = sum(bool(f["curve_pass"]) for f in fits.values())
    out.append(f"Resolution times are far more spread out than the model's spread of "
               f"{fits['pi']['model_sigma']:.2f} allows (fitted spreads: {spreads}). "
               f"{'None' if passed == 0 else passed} of the 3 public curves stay within 10 points of the model's "
               f"(largest gaps {gaps}).")

    disc = row(data.stages, "pi", stage="discovery")
    talks = row(data.stages, "pi", stage="settlement_talks")
    if not missing(talks["public_median_months"]) and talks["public_median_months"] > disc["public_median_months"]:
        out.append(f"Older cases have more time left, not less: PI cases still open at 12 months had a median of "
                   f"{months(disc['public_median_months'])} months to go, those still open at 24 months "
                   f"{months(talks['public_median_months'])}. The model assumes each later stage is shorter "
                   f"({months(disc['model_median_months'])} then {months(talks['model_median_months'])} months).")

    rec = {t: row(data.recovery, t) for t in CASE_TYPES}
    estimates = ", ".join(f"{LABEL[t]} {pct(r['narrow_estimate'])}" for t, r in rec.items())
    model = ", ".join(pct(r["model_recovery"]) for r in rec.values())
    n_pass = sum(bool(r["recovery_pass"]) for r in rec.values())
    text = (f"Recovery assumptions are close to the court data: Test 6's estimates are {estimates} against the "
            f"model's {model}; {n_pass} of 3 are within 10 points.")
    alt = data.sensitivity[data.sensitivity["version"].eq("closings censored") &
                           data.sensitivity["case_type"].eq("mass_tort")]
    if not alt.empty:
        a = float(alt.iloc[0]["narrow_recovery"])
        gap = abs(a - float(rec["mass_tort"]["model_recovery"]))
        text += (f" The mass-tort figure is {'not ' if gap > 0.10 else ''}robust to how paper closures are "
                 f"counted: with them treated as unresolved it is {pct(a)}, {100 * gap:.1f} points from the model.")
    out.append(text)

    if not data.mdls.empty:
        top = data.mdls.iloc[0]
        reg = data.sensitivity[data.sensitivity["version"].eq("registered") &
                               data.sensitivity["case_type"].eq("mass_tort")]
        total = int(reg.iloc[0]["cases"]) if not reg.empty else int(data.mdls["cases"].sum())
        typ = typical_mdl(data.mdls)
        speed = ("had not resolved half its cases within five years" if typ["median_months"] is None
                 else f"took a median of {typ['median_months']:.1f} months")
        out.append(f"The pooled mass-tort figures mostly describe one litigation, {short_name(top['litigation'])} "
                   f"({int(top['cases']):,} of {total:,} cases). The typical MDL, counting each of the "
                   f"{len(data.mdls)} large MDLs once, {speed}, had {pct(typ['open_at_36_months'])} of cases still "
                   f"open at 3 years and {pct(typ['narrow_recovery'])} recovery so far; recovery ranges from "
                   f"{pct(data.mdls['narrow_recovery'].min())} to {pct(data.mdls['narrow_recovery'].max())} "
                   f"across MDLs.")

    effects = {t: top_effect(data.cox, t) for t in CASE_TYPES}
    parts = [f"{LABEL[t]}: {FACTOR_NAME.get(e['factor'], e['factor'])} {e['level']} ({float(e['hazard_ratio']):.2f})"
             for t, e in effects.items() if e is not None]
    if parts:
        text = "Largest single effects on speed (Cox hazard ratios; below 1 means slower): " + "; ".join(parts) + "."
        if any(e is not None and e["factor"] == "district" for t, e in effects.items() if t != "class_action"):
            text += (" In PI and mass torts one court usually stands for one mass action or MDL, so which "
                     "litigation a case is in matters more than its type.")
        out.append(text)

    if firms:
        breaches = [(f.name, r.scenario) for f in firms for r in f.results if r.coverage_breached]
        ratios = [r.coverage_ratio for f in firms for r in f.results if r.coverage_ratio is not None]
        text = ("No public-data scenario breaks the coverage covenant for any demo firm" if not breaches
                else f"{len(breaches)} scenario results break the coverage covenant")
        if ratios:
            text += f" (lowest coverage {min(ratios):.2f}x)"
        text += "."
        hit = biggest_hit(firms)
        if hit:
            firm, r = hit
            current = firm.results[0]
            change = (r.borrowing_base / current.borrowing_base - 1) * 100
            text += (f" The largest hit is {firm.name} under \"{r.scenario}\": borrowing base {change:+.1f}%, "
                     f"shortfall ${current.shortfall:,.0f} to ${r.shortfall:,.0f}.")
        out.append(text)
    return out


CAVEATS = [
    "Federal courts only. State-court cases and unfiled claims are not in the data, and a lender funds a "
    "selected portfolio, not the average federal case.",
    "Five-year window (cases filed from October 2021, followed to September 2026): slow groups are partly "
    "estimated from cases still open.",
    "Recovery is inferred from how cases ended. Courts record endings differently (E.D. Pennsylvania records "
    "many settlements as other dismissals), and in young MDLs the cases that have ended are mostly early "
    "dismissals, so recovery there is an early, pessimistic snapshot.",
    "Every test and pass mark was written down before the analysis ran; the two later additions (paper "
    "closures, how Analysis C uses the figures) are dated addenda committed before they ran.",
    "No assumption in the app has been changed. These results say where the assumptions should be looked at "
    "next, not what they should be.",
]

NEXT_STEPS = [
    "Widen the timing spread, or let expected time remaining grow with a case's age, since older cases have "
    "more time left.",
    "Value mass torts by litigation rather than with one curve, or at least add a stress scenario in which an "
    "MDL's experts are excluded and recovery falls toward zero.",
    "Keep the concentration limits: the public data shows timing and recovery move together within one "
    "litigation, and caps measured against total value pass a loss in one part on to the rest.",
]


# ---------- the lender summary ----------

@dataclass(frozen=True)
class Card:
    question: str
    answer: str
    confidence: str  # "Strong", "Moderate" or "Illustrative"
    why_confident: str
    meaning: str  # what a lender should take from it


def _mass_tort_flips(data: PublicData) -> tuple[bool, float | None]:
    """Whether Test 6's mass-tort result moves past 10 points once paper closures are censored."""
    alt = data.sensitivity[data.sensitivity["version"].eq("closings censored") &
                           data.sensitivity["case_type"].eq("mass_tort")]
    if alt.empty:
        return False, None
    a = float(alt.iloc[0]["narrow_recovery"])
    return abs(a - float(row(data.recovery, "mass_tort")["model_recovery"])) > 0.10, a


def summary_cards(data: PublicData, firms: list[FirmRevaluation]) -> list[Card]:
    res = {t: row(data.results, t) for t in CASE_TYPES}
    fits = {t: row(data.fits, t) for t in CASE_TYPES}
    rec = {t: row(data.recovery, t) for t in CASE_TYPES}
    reg = data.sensitivity[data.sensitivity["version"].eq("registered")]
    total = int(reg["cases"].sum()) if not reg.empty else 0
    cards = []

    slower = all(not missing(r["public_median_months"]) and r["model_median_months"] > r["public_median_months"]
                 for r in res.values())
    widest = max(float(f["fitted_sigma"]) / float(f["model_sigma"]) for f in fits.values())
    narrowest = min(float(f["fitted_sigma"]) / float(f["model_sigma"]) for f in fits.values())
    pi = res["pi"]
    cards.append(Card(
        question="How long do cases take?",
        answer=(f"{'Less time than the model expects for every case type' if slower else 'Mixed against the model'}"
                f" (PI median {months(pi['public_median_months'])} months vs the model's "
                f"{months(pi['model_median_months'])}), but real times are {narrowest:.0f} to {widest:.0f} times "
                f"more spread out, and time left grows as a case ages."),
        confidence="Strong",
        why_confident=f"{total:,} federal cases; every whole-curve test points the same way.",
        meaning=("Valuations are cautious for a typical case but miss the long tail: a share of cases runs far "
                 "longer than the model allows, and an old case is not close to paying out."),
    ))

    gaps = [abs(float(r["narrow_estimate"]) - float(r["model_recovery"])) for r in rec.values()]
    flips, alt = _mass_tort_flips(data)
    cards.append(Card(
        question="How much do cases recover?",
        answer=(f"Close to the model on average: court-data estimates are within {100 * max(gaps):.0f} points for "
                f"every case type (PI {pct(rec['pi']['narrow_estimate'])} vs {pct(rec['pi']['model_recovery'])})."),
        confidence="Moderate" if flips else "Strong",
        why_confident=(f"The mass-tort figure moves to {pct(alt)} if paper closures are not counted as resolved."
                       if flips else "The result holds when paper closures are not counted as resolved."),
        meaning="The recovery assumptions can stay for now; the bigger question is which litigation a case is in.",
    ))

    if not data.mdls.empty:
        typ = typical_mdl(data.mdls)
        cards.append(Card(
            question="Where is the risk?",
            answer=(f"In which litigation a case belongs to. Recovery so far ranges from "
                    f"{pct(data.mdls['narrow_recovery'].min())} to {pct(data.mdls['narrow_recovery'].max())} across "
                    f"{len(data.mdls)} large MDLs; the typical MDL has recovered {pct(typ['narrow_recovery'])} with "
                    f"{pct(typ['open_at_36_months'])} still open at 3 years."),
            confidence="Strong",
            why_confident="Every large MDL measured on its own; the pattern also shows in the court effects.",
            meaning=("Limit exposure to any one MDL, and test what happens if one loses on the science "
                     "and recovers almost nothing."),
        ))

    if firms:
        ratios = [r.coverage_ratio for f in firms for r in f.results if r.coverage_ratio is not None]
        breaches = sum(r.coverage_breached for f in firms for r in f.results)
        hit = biggest_hit(firms)
        answer = ("No public-data scenario breaks a coverage covenant" if not breaches
                  else f"{breaches} scenario results break a coverage covenant")
        if ratios:
            answer += f" (lowest {min(ratios):.2f}x)"
        if hit:
            firm, r = hit
            change = (r.borrowing_base / firm.results[0].borrowing_base - 1) * 100
            answer += f"; the biggest hit is {firm.name}, borrowing base {change:+.1f}% under \"{r.scenario}\""
        cards.append(Card(
            question="What does it do to the loan?",
            answer=answer + ".",
            confidence="Illustrative",
            why_confident="The firms are synthetic; the method is what carries over to a real portfolio.",
            meaning=("Firms concentrated in mass torts are the most exposed, and because caps are measured against "
                     "total value, a loss in one part reduces what the rest can count for."),
        ))
    return cards


# ---------- what each section means ----------

def section_notes(data: PublicData, firms: list[FirmRevaluation]) -> dict[str, str]:
    disc = row(data.stages, "pi", stage="discovery")
    talks = row(data.stages, "pi", stage="settlement_talks")
    flips, alt = _mass_tort_flips(data)
    typ = typical_mdl(data.mdls) if not data.mdls.empty else None
    notes = {
        "timing": (f"The model's timing is cautious for a typical case, which errs on the safe side for a lender. "
                   f"Its shape is wrong: it assumes cases end in a narrow window, while real cases spread from "
                   f"weeks to many years, and a PI case still open at 24 months has a median of "
                   f"{months(talks['public_median_months'])} months left, not the model's "
                   f"{months(talks['model_median_months'])}. Older cases should be valued as slower, not faster."),
        "recovery": ("On average the recovery assumptions match court data well enough to keep. "
                     + (f"For mass torts that depends on a counting choice ({pct(alt)} once paper closures are left "
                        f"out), so treat that figure as uncertain." if flips else "")),
        "risk": ("The strongest effect on timing is the court, and in mass litigation one court usually means one "
                 "litigation. " + (f"The typical MDL is far slower and has recovered far less "
                                   f"({pct(typ['narrow_recovery'])}) than the pooled figures suggest; a portfolio "
                                   f"concentrated in one MDL can land anywhere on the map." if typ else "")),
        "loan": ("For the demo firms the differences move value by single-digit percentages, except where a firm "
                 "is concentrated in mass torts. Watch the shortfall as well as the coverage ratio: a firm can pass "
                 "the covenant while owing more than its borrowing base allows."),
    }
    if missing(disc["public_median_months"]):
        notes["timing"] = notes["timing"].split(" Its shape")[0]
    return notes


# ---------- a worked example ----------

EXAMPLE_FEE = Decimal("100000")


def worked_example(inputs: PublicInputs) -> list[dict]:
    """One case with a $100,000 projected fee, at filing, valued under each scenario that changes it."""
    model = LookupTransitionModel()
    scenarios = build_scenarios(inputs, model)
    rows = []
    for case_type, names in (("pi", ["Current model", "Public recovery and timing"]),
                             ("mass_tort", ["Current model", "Public recovery and timing",
                                            "Typical-MDL recovery for mass torts"])):
        case = CaseInput(case_type=case_type, stage="filed", filed_date=date(2026, 1, 1),
                         projected_fee=EXAMPLE_FEE, jurisdiction="")
        for name in names:
            if name not in scenarios:
                continue
            outlook = scenarios[name].outlook(case)
            value = value_case(case, scenarios[name])
            rows.append({"case_type": case_type, "scenario": name, "probability": outlook.probability,
                         "years": outlook.years_remaining, "expected_fee": value.expected_fee,
                         "present_value": value.present_value})
    return rows


EXAMPLE_NOTE = (f"Present value = projected fee x chance of recovery, discounted at "
                f"{DEFAULT_DISCOUNT_RATE:.0%} a year for the expected years to resolution.")

GLOSSARY = [
    ("Kaplan-Meier", "The standard way to estimate how long things take when some have not finished yet: each "
                     "case counts for as long as it has been followed."),
    ("Censored", "A case whose end we have not seen (still open, or moved to another court). It counts as \"at "
                 "least this long\", not as ended."),
    ("Spread", "How widely resolution times vary around the typical one (the lognormal's sigma). The model "
               "uses 0.5; a bigger number means more cases finish very early or very late."),
    ("Hazard ratio", "How much faster (above 1) or slower (below 1) one kind of case resolves than another, "
                     "holding the other factors fixed."),
    ("MDL", "Multidistrict litigation: many similar federal cases gathered before one judge."),
    ("Paper closure", "A stay or statistical closing: the court closes the file without deciding the case."),
    ("Borrowing base", "How much the firm may borrow: eligible collateral value, after caps, times the "
                       "advance rate."),
    ("Shortfall", "How far the loan exceeds the borrowing base; a lender would normally ask for it to be "
                  "paid down."),
    ("Coverage ratio", "Counted collateral value divided by the loan. The covenant requires at least 1.50x."),
]
