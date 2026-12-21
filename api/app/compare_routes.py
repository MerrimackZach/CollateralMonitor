"""Compare a case with comparable public cases (Track D).

    GET  /public/options   choices for the form: courts, natures of suit and MDLs, with case counts
    POST /public/compare   a case in, its comparables and projection out, next to the model's view

Reads validation/output/public_cases.csv.gz (and validation/district_names.csv for
court names) from the folder in public_data_pdf.OUTPUT. The file is loaded once and
kept in memory. Nothing is saved: comparing a case changes no data.
"""
import csv
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import public_data_pdf
from app.assumptions import current_model
from app.deps import SessionDep
from engine.comparables import (
    HORIZONS,
    MIN_RELIABLE,
    CaseProfile,
    comparable_outlook,
    find_comparables,
    load_public_cases,
    lognormal_open,
    project,
)
from engine.inputs import CaseInput
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_case

router = APIRouter(prefix="/public", tags=["public data"])
MONTH_DAYS = 365.25 / 12
CaseType = Literal["pi", "class_action", "mass_tort"]
Stage = Literal["filed", "discovery", "settlement_talks"]
# Names for the natures of suit these groups use most (civil cover sheet, form JS 44),
# as in validation/drivers.py; other codes show as "NOS <code>".
NOS_LABELS = {
    110: "insurance", 190: "other contract", 195: "contract product liability", 245: "tort product liability",
    310: "airplane", 315: "airplane product liability", 320: "assault, libel and slander",
    330: "federal employers' liability", 340: "marine", 345: "marine product liability", 350: "motor vehicle",
    355: "motor vehicle product liability", 360: "other personal injury", 362: "medical malpractice",
    365: "personal injury product liability", 367: "health care and pharmaceutical product liability",
    368: "asbestos product liability", 370: "other fraud", 371: "truth in lending",
    380: "other personal property damage", 385: "property damage product liability", 410: "antitrust",
    440: "other civil rights", 442: "employment discrimination", 445: "disability rights (employment)",
    446: "disability rights (other)", 480: "consumer credit", 485: "telephone consumer protection",
    710: "Fair Labor Standards Act", 720: "labor relations", 790: "other labor litigation", 791: "ERISA",
    850: "securities", 890: "other statutory actions",
}


# ---------- the data, loaded once ----------

@lru_cache(maxsize=2)
def _load(path: str) -> pd.DataFrame:
    return load_public_cases(Path(path))


def public_cases() -> pd.DataFrame:
    try:
        return _load(str(public_data_pdf.OUTPUT / "public_cases.csv.gz"))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


def court_names() -> dict[str, str]:
    path = public_data_pdf.OUTPUT.parent / "district_names.csv"
    if not path.exists():
        return {}
    with path.open(newline="") as fh:
        return {r["code"]: r["name"] for r in csv.DictReader(fh)}


# ---------- GET /public/options ----------

class Choice(BaseModel):
    value: str
    label: str
    cases: int


class Options(BaseModel):
    nos: dict[str, list[Choice]]  # case type -> natures of suit, most cases first
    courts: dict[str, list[Choice]]  # case type -> courts, most cases first
    mdls: list[Choice]  # MDLs in the mass-tort group, most cases first


@router.get("/options", response_model=Options)
def options() -> Options:
    data = public_cases()
    names = court_names()
    mdl_names = {}
    profiles = public_data_pdf.OUTPUT / "mdl_profiles.csv"
    if profiles.exists():
        with profiles.open(newline="") as fh:
            mdl_names = {r["mdl"]: r["litigation"] for r in csv.DictReader(fh)}
    nos, courts = {}, {}
    for case_type, g in data.groupby("case_type"):
        nos[case_type] = [Choice(value=str(int(code)), label=f"{int(code)} {NOS_LABELS.get(int(code), '')}".strip(),
                                 cases=int(n)) for code, n in g["nos"].value_counts().items()]
        courts[case_type] = [Choice(value=str(code), label=f"{code} {names.get(str(code), '')}".strip(), cases=int(n))
                             for code, n in g["district"].value_counts().items()]
    mass = data[data["case_type"].eq("mass_tort")]
    mdls = [Choice(value=str(d), label=f"MDL {d} {mdl_names.get(str(d), '')}".strip(), cases=int(n))
            for d, n in mass["mdl_docket"].value_counts().items()]
    return Options(nos=nos, courts=courts, mdls=mdls)


# ---------- POST /public/compare ----------

class CompareIn(BaseModel):
    case_type: CaseType
    filed_date: date
    stage: Stage = "filed"  # for the model's side of the comparison
    projected_fee: Decimal = Field(default=Decimal("100000"), gt=0)
    nos: int | None = None
    district: str | None = None
    mdl_docket: str | None = None
    include_paper_closures: bool = True
    as_of: date | None = None  # the date the case's age is measured to; today if left out


class Figure(BaseModel):
    value: float | None
    cases: int  # how many comparable cases the figure rests on
    few_cases: bool  # fewer than MIN_RELIABLE: shown, but treat with caution


class Valuation(BaseModel):
    probability: float
    years: float
    present_value: Decimal
    at_least_years: bool = False  # the comparables' timing is a lower bound (half had not ended)


class CompareOut(BaseModel):
    age_months: float
    match_level: str
    match_description: str
    comparable_cases: int
    at_risk: int
    median_months_left: float | None
    follow_up_months: float
    end_within: dict[int, Figure]
    recovery: Figure
    outcomes: dict[str, float]
    age_percentile: float | None
    curve_months: list[float]  # months from today
    comparables_curve: list[float]  # share of comparables still open
    model_curve: list[float]  # the model's share still open, for a case at this stage
    model: Valuation
    comparables: Valuation | None  # None when no comparable ended after this age


def model_curve(outlook, months: list[float]) -> list[float]:
    """The model's share still open at each month: its own curve when the version has one."""
    if outlook.curve is None:
        return [lognormal_open(outlook.years_remaining, m) for m in months]
    share = outlook.curve.share_open
    return [float(np.interp(m, np.arange(len(share)), share)) for m in months]


@router.post("/compare", response_model=CompareOut)
def compare(body: CompareIn, session: SessionDep) -> CompareOut:
    as_of = body.as_of or date.today()
    if body.filed_date > as_of:
        raise HTTPException(status_code=422, detail="filed_date is after the comparison date")
    age = round((as_of - body.filed_date).days / MONTH_DAYS, 2)
    profile = CaseProfile(case_type=body.case_type, age_months=age, nos=body.nos,
                          district=(body.district or None), mdl_docket=(body.mdl_docket or None))
    match = find_comparables(public_cases(), profile)
    p = project(match, profile, include_paper_closures=body.include_paper_closures)

    case = CaseInput(case_type=body.case_type, stage=body.stage, filed_date=body.filed_date,
                     projected_fee=body.projected_fee, jurisdiction="")
    model = current_model(session)  # the assumption version in force
    model_outlook = model.outlook(case)
    model_value = value_case(case, model, DEFAULT_DISCOUNT_RATE)
    comps = comparable_outlook(p)
    comps_valuation = None
    if comps is not None:
        outlook, at_least = comps
        comps_valuation = Valuation(probability=float(outlook.probability), years=float(outlook.years_remaining),
                                    present_value=value_case(case, outlook, DEFAULT_DISCOUNT_RATE).present_value,
                                    at_least_years=at_least)

    months = [m for m, _ in p.curve]
    return CompareOut(
        age_months=age,
        match_level=match.level,
        match_description=match.description,
        comparable_cases=len(match.cases),
        at_risk=p.at_risk,
        median_months_left=p.median_months_left,
        follow_up_months=p.follow_up_months,
        end_within={h: Figure(value=p.end_within[h], cases=p.at_risk, few_cases=p.at_risk < MIN_RELIABLE)
                    for h in HORIZONS},
        recovery=Figure(value=p.recovery, cases=p.recovery_cases, few_cases=p.recovery_cases < MIN_RELIABLE),
        outcomes=p.outcomes,
        age_percentile=p.age_percentile,
        curve_months=months,
        comparables_curve=[s for _, s in p.curve],
        model_curve=model_curve(model_outlook, months),
        model=Valuation(probability=float(model_outlook.probability), years=float(model_outlook.years_remaining),
                        present_value=model_value.present_value),
        comparables=comps_valuation,
    )
