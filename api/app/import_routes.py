"""Importing a firm's cases from a CSV (docs/case_import.md).

    GET  /import/template.csv     the template, to fill in
    POST /firms/{firm_id}/import  check a file; with "save": true, also save it, every row or none

The file's text goes up as JSON, along with any of the firm's own stage names. Nothing is saved unless "save" is
true and the check found no errors. A firm someone may only read (a demo firm, for an analyst) can't be imported
into (app/auth.py). Saving is recorded in the audit log.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.auth import CurrentUser
from app.case_import import MAX_BYTES, TEMPLATE, check_csv
from app.deps import SessionDep, get_firm_or_404
from app.models import Case

router = APIRouter(tags=["import"])
PREVIEW_ROWS = 20


class ImportIn(BaseModel):
    csv: str = Field(max_length=MAX_BYTES + 1, description="The CSV file's text")
    stage_names: dict[str, str] = Field(default_factory=dict, description="The firm's own stage names, mapped to "
                                                                          "filed, discovery or settlement_talks")
    save: bool = Field(False, description="Save the cases if the check finds no errors")


class IssueOut(BaseModel):
    line: int
    column: str | None
    message: str


class PreviewRow(BaseModel):
    line: int
    case_type: str
    stage: str
    filed_date: date
    projected_fee: Decimal
    jurisdiction: str
    reference: str | None
    mdl_docket: str | None
    fee_share: Decimal
    stage_date: date | None


class ImportOut(BaseModel):
    ok: bool  # no errors
    saved: bool  # the cases were saved
    cases: int  # cases in the file that passed
    imported: int  # cases saved
    columns: dict[str, str]  # the file's header -> the template column it was read as
    errors: list[IssueOut]
    warnings: list[IssueOut]
    preview: list[PreviewRow]  # the first rows, as they would be saved


@router.get("/import/template.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {}}, "description": "The case import template."}})
def import_template() -> Response:
    return Response(content=TEMPLATE, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="case-import-template.csv"'})


@router.post("/firms/{firm_id}/import", response_model=ImportOut)
def import_cases(firm_id: int, body: ImportIn, session: SessionDep, user: CurrentUser) -> ImportOut:
    firm = get_firm_or_404(session, firm_id)
    existing = set(session.scalars(select(Case.reference).where(Case.firm_id == firm.id,
                                                                Case.reference.is_not(None))))
    report = check_csv(body.csv, stage_names=body.stage_names, existing_references=existing)
    imported = 0
    if body.save and report.ok:
        for row in report.rows:
            session.add(Case(firm_id=firm.id, case_type=row.case_type, stage=row.stage, filed_date=row.filed_date,
                             projected_fee=row.projected_fee, jurisdiction=row.jurisdiction,
                             mdl_docket=row.mdl_docket, fee_share=row.fee_share, reference=row.reference,
                             stage_date=row.stage_date))
        try:
            session.commit()  # every row or none
        except IntegrityError:
            session.rollback()  # someone saved the same reference a moment ago
            raise HTTPException(status_code=409, detail="A reference in this file was just used by another import; "
                                                        "check the file again") from None
        imported = len(report.rows)
        audit.record(user.email, "import", "done", user_id=user.id, firm_id=firm.id,
                     detail=f"{imported} cases, {len(report.warnings)} warnings")
    return ImportOut(
        ok=report.ok, saved=imported > 0, cases=len(report.rows), imported=imported, columns=report.columns,
        errors=[IssueOut(**vars(i)) for i in report.errors], warnings=[IssueOut(**vars(i)) for i in report.warnings],
        preview=[PreviewRow(**{k: v for k, v in vars(r).items()}) for r in report.rows[:PREVIEW_ROWS]],
    )
