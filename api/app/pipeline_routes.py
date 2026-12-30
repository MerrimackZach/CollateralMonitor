"""Pipeline endpoints (MDL tracker step 5): the sources panel and the real refresh.

GET  /public/pipeline          sources with real counts and freshness, plus the refresh state
POST /public/pipeline/refresh  start a refresh (runs in the background; poll GET for progress)
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select

import app.pipeline as pipeline
from app.auth import CurrentUser, require_admin, visible_firms
from app.compare_routes import public_cases
from app.deps import SessionDep
from app.models import Case, Firm

router = APIRouter(prefix="/public/pipeline", tags=["public data"])
BACKGROUND = True  # tests run the refresh inline


class Source(BaseModel):
    id: str
    name: str
    count: str  # "20 reports", "417,678 cases"
    as_of: str | None
    freshness: float  # ring fill, 0 to 1
    status: str  # fresh, aging, stale, reference, live
    feeds: list[str]  # the dashboard views it feeds
    detail: str | None = None


class Change(BaseModel):
    mdl: str
    name: str
    label_from: str | None  # None: the MDL only now reached the tracker
    label_to: str
    lane_from: str | None
    lane_to: str


class LastRun(BaseModel):
    status: str  # done or error
    finished_at: str
    message: str
    new_reports: list[str]
    changes: list[Change]  # labels or lanes that changed, for the notification


class RefreshState(BaseModel):
    status: str  # idle, running, done, error
    step: int  # 0 to 4
    progress: float  # 0 to 1
    message: str
    new_reports: list[str]
    error: str | None
    changes: list[Change] = []
    checked_at: str | None = None  # last successful check (UTC)
    latest_report: str | None = None
    last_run: LastRun | None = None  # remembered across restarts, so a missed update still shows


class PipelineOut(BaseModel):
    sources: list[Source]
    refresh: RefreshState


def _public_case_count() -> int:
    try:
        return len(public_cases())
    except Exception:  # the file is missing: show 0 rather than fail the whole panel
        return 0


@router.get("", response_model=PipelineOut)
def get_pipeline(session: SessionDep, user: CurrentUser) -> PipelineOut:
    # Counts of the firms and cases this user may see, so other users' portfolios stay invisible
    seen = visible_firms(user).with_only_columns(Firm.id).subquery()
    cases = session.scalar(select(func.count()).select_from(Case).where(Case.firm_id.in_(select(seen.c.id)))) or 0
    firms = session.scalar(select(func.count()).select_from(seen)) or 0
    return PipelineOut(
        sources=[Source(**s) for s in pipeline.sources(cases, firms, _public_case_count())],
        refresh=RefreshState(**pipeline.refresh_state()),
    )


@router.post("/refresh", response_model=RefreshState, status_code=202, dependencies=[Depends(require_admin)])
def post_refresh() -> RefreshState:
    pipeline.start_refresh(background=BACKGROUND)
    return RefreshState(**pipeline.refresh_state())
