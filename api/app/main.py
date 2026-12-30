"""FastAPI application: the web layer over the engine."""
from fastapi import Depends, FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.aging import router as aging_router
from app.analytics import router as analytics_router
from app.assumption_routes import router as assumption_router
from app.audit_routes import router as audit_router
from app.auth import CurrentUser, check_firm_access, current_user, visible_firms
from app.auth import router as auth_router
from app.cases import router as cases_router
from app.compare_routes import router as compare_router
from app.concentration import router as concentration_router
from app.dashboard import mount_dashboard
from app.deps import SessionDep, get_firm_or_404
from app.import_routes import router as import_router
from app.key_dates import router as key_dates_router
from app.lending_range import router as lending_range_router
from app.mdl_tracker_routes import router as mdl_tracker_router
from app.model_study_routes import router as model_study_router
from app.models import Case, Facility, Firm
from app.pipeline_routes import router as pipeline_router
from app.public_data_routes import router as public_data_router
from app.report import router as report_router
from app.schemas import CaseOut, FacilityOut, FirmDetail, FirmOut
from app.screening_routes import router as screening_router
from app.sensitivity_routes import router as sensitivity_router
from app.stress_routes import router as stress_router
from app.writes import router as writes_router

app = FastAPI(
    title="Litigation Portfolio Collateral Monitor",
    description="Valuation, borrowing base, covenant and simulation endpoints "
    "over synthetic data.",
    version="0.1.0",
)

# The React dashboard (Phase 6) will run on a different port than the API.
# 5173 is the default for the Vite dev server; change it if yours differs.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every endpoint needs a signed-in user, and any address with a {firm_id} is checked against what that user may
# see and change (app/auth.py, docs/security_plan.md). Only /health, /auth/login and the API docs are open.
PROTECTED = [Depends(current_user), Depends(check_firm_access)]

app.include_router(auth_router)  # open: this is where a token comes from
app.include_router(analytics_router, dependencies=PROTECTED)
app.include_router(concentration_router, dependencies=PROTECTED)
app.include_router(aging_router, dependencies=PROTECTED)
app.include_router(writes_router, dependencies=PROTECTED)
app.include_router(cases_router, dependencies=PROTECTED)
app.include_router(report_router, dependencies=PROTECTED)
app.include_router(public_data_router, dependencies=PROTECTED)
app.include_router(compare_router, dependencies=PROTECTED)
app.include_router(mdl_tracker_router, dependencies=PROTECTED)
app.include_router(pipeline_router, dependencies=PROTECTED)
app.include_router(assumption_router, dependencies=PROTECTED)
app.include_router(lending_range_router, dependencies=PROTECTED)
app.include_router(stress_router, dependencies=PROTECTED)
app.include_router(sensitivity_router, dependencies=PROTECTED)
app.include_router(screening_router, dependencies=PROTECTED)
app.include_router(model_study_router, dependencies=PROTECTED)
app.include_router(audit_router, dependencies=PROTECTED)
app.include_router(import_router, dependencies=PROTECTED)
app.include_router(key_dates_router, dependencies=PROTECTED)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/firms", response_model=list[FirmOut], dependencies=PROTECTED)
def list_firms(session: SessionDep, user: CurrentUser):
    """The firms this user may see: their own and the demo firms (an admin sees all)."""
    return session.scalars(visible_firms(user).order_by(Firm.name)).all()


@app.get("/firms/{firm_id}", response_model=FirmDetail, dependencies=PROTECTED)
def get_firm(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    case_count = session.scalar(
        select(func.count()).select_from(Case).where(Case.firm_id == firm_id)
    )
    facility = session.scalar(select(Facility).where(Facility.firm_id == firm_id))
    return FirmDetail(
        id=firm.id,
        name=firm.name,
        state=firm.state,
        demo=firm.demo,
        case_count=case_count,
        facility=FacilityOut.model_validate(facility) if facility else None,
    )


@app.get("/firms/{firm_id}/cases", response_model=list[CaseOut], dependencies=PROTECTED)
def list_cases(
    firm_id: int,
    session: SessionDep,
    case_type: str | None = None,
    stage: str | None = None,
    jurisdiction: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    get_firm_or_404(session, firm_id)
    query = select(Case).where(Case.firm_id == firm_id)
    if case_type:
        query = query.where(Case.case_type == case_type)
    if stage:
        query = query.where(Case.stage == stage)
    if jurisdiction:
        query = query.where(Case.jurisdiction == jurisdiction)
    query = query.order_by(Case.id).limit(limit).offset(offset)
    return session.scalars(query).all()


# Last, so every API address above is matched first: the built dashboard, when WEB_DIST_DIR points at it.
mount_dashboard(app)
