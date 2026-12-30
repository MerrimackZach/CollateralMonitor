"""GET /model-study/report.pdf: the model study as a PDF (assumption ranges and the synthetic firm study).

Reads the firm study's saved files from model_study_content.STUDY_DIR (set FIRM_STUDY_DIR to move it, as
docker-compose.yml does) and runs the demo firms' assumption ranges under the version in force.
Answers 503 with the missing file names when the study hasn't been run.
"""
from datetime import date

from fastapi import APIRouter, HTTPException, Response

from app import model_study_content, model_study_pdf
from app.auth import CurrentUser, visible_firm_names
from app.deps import SessionDep

router = APIRouter(prefix="/model-study", tags=["model study"])


@router.get(
    "/report.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "The model study report."}},
)
def model_study_report(session: SessionDep, user: CurrentUser) -> Response:
    gone = model_study_content.missing(model_study_content.STUDY_DIR)
    if gone:
        raise HTTPException(status_code=503, detail=f"Run python -m app.firm_study first; missing: {', '.join(gone)}")
    demo, version = model_study_pdf.gather_demo_ranges(session, visible_firm_names(session, user))
    pdf = model_study_pdf.render_model_study_pdf(model_study_content.load_study(model_study_content.STUDY_DIR),
                                                 demo, version)
    filename = f"model-study-{date.today().isoformat()}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
