"""The public-data validation results for the dashboard (Track B).

    GET /public-data              everything the "Public data" page shows
    GET /public-data/report.pdf   the same results as the PDF report

Reads the validation scripts' output files from the folder in public_data_pdf.OUTPUT
(set PUBLIC_DATA_DIR to move it, as docker-compose.yml does). If they are missing,
both endpoints answer 503 with the names of the missing files.
"""
from datetime import date

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app import public_data_pdf
from app.auth import CurrentUser, visible_firm_names
from app.deps import SessionDep
from app.public_data_content import (
    CASE_TYPES,
    PublicData,
    findings,
    load_public_data,
    map_label,
    missing,
    row,
    summary_cards,
    typical_mdl,
)

router = APIRouter(prefix="/public-data", tags=["public data"])


class CardOut(BaseModel):
    question: str
    answer: str
    confidence: str
    why_confident: str
    meaning: str


class ComparisonOut(BaseModel):
    """One measure for one case type: the model's value and court data's."""

    case_type: str
    measure: str  # "median_months", "open_3y" or "recovery"
    model: float
    public: float | None  # None when the court-data median was not reached


class CurveOut(BaseModel):
    """Share of cases still open by month since filing."""

    case_type: str
    months: list[float]
    public: list[float]
    public_low: list[float]
    public_high: list[float]
    model: list[float]


class MdlOut(BaseModel):
    mdl: str
    litigation: str
    short_name: str
    cases: int
    median_months: float | None
    open_at_36_months: float
    narrow_recovery: float | None
    paper_closures: float | None
    jpml_resolved_share: float | None
    share_open: list[float]  # month 0 to 60


class TypicalOut(BaseModel):
    median_months: float | None
    open_at_36_months: float | None
    narrow_recovery: float | None


class PublicDataOut(BaseModel):
    cards: list[CardOut]
    findings: list[str]
    comparisons: list[ComparisonOut]
    curves: list[CurveOut]
    mdls: list[MdlOut]
    typical_mdl: TypicalOut


def _load() -> PublicData:
    try:
        return load_public_data(public_data_pdf.OUTPUT)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


def _number(x) -> float | None:
    return None if missing(x) else float(x)


def _comparisons(data: PublicData) -> list[ComparisonOut]:
    out = []
    for t in CASE_TYPES:
        res, rec = row(data.results, t), row(data.recovery, t)
        out += [
            ComparisonOut(case_type=t, measure="median_months", model=float(res["model_median_months"]),
                          public=_number(res["public_median_months"])),
            ComparisonOut(case_type=t, measure="open_3y", model=float(res["model_open_3y"]),
                          public=_number(res["public_open_3y"])),
            ComparisonOut(case_type=t, measure="recovery", model=float(rec["model_recovery"]),
                          public=_number(rec["narrow_estimate"])),
        ]
    return out


def _curves(data: PublicData) -> list[CurveOut]:
    out = []
    for t in CASE_TYPES:
        c = data.curves[data.curves["case_type"].eq(t)]
        out.append(CurveOut(case_type=t, months=c["months"].astype(float).tolist(),
                            public=c["public"].astype(float).round(4).tolist(),
                            public_low=c["public_low"].astype(float).round(4).tolist(),
                            public_high=c["public_high"].astype(float).round(4).tolist(),
                            model=c["model"].astype(float).round(4).tolist()))
    return out


def _mdls(data: PublicData) -> list[MdlOut]:
    out = []
    for _, m in data.mdls.iterrows():
        c = data.mdl_curves[data.mdl_curves["mdl"].astype(str).eq(str(m["mdl"]))].sort_values("months")
        out.append(MdlOut(mdl=str(m["mdl"]), litigation=str(m["litigation"]), short_name=map_label(m["litigation"]),
                          cases=int(m["cases"]), median_months=_number(m["median_months"]),
                          open_at_36_months=float(m["open_at_36_months"]),
                          narrow_recovery=_number(m["narrow_recovery"]),
                          paper_closures=_number(m.get("paper_closures")),
                          jpml_resolved_share=_number(m.get("jpml_resolved_share")),
                          share_open=c["share_open"].astype(float).round(4).tolist()))
    return out


@router.get("", response_model=PublicDataOut)
def public_data(session: SessionDep, user: CurrentUser) -> PublicDataOut:
    data = _load()
    firms = public_data_pdf.gather_firms(session, visible_firm_names(session, user))
    typ = typical_mdl(data.mdls)
    return PublicDataOut(
        cards=[CardOut(**vars(c)) for c in summary_cards(data, firms)],
        findings=findings(data, firms),
        comparisons=_comparisons(data),
        curves=_curves(data),
        mdls=_mdls(data),
        typical_mdl=TypicalOut(**typ),
    )


@router.get(
    "/report.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "The public-data validation report."}},
)
def public_data_report(session: SessionDep, user: CurrentUser) -> Response:
    pdf = public_data_pdf.render_public_pdf(_load(), public_data_pdf.gather_firms(session, visible_firm_names(session, user)))
    filename = f"public-data-validation-{date.today().isoformat()}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
