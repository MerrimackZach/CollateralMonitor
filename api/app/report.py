"""The PDF summary: gather its numbers, and serve it at GET /firms/{id}/report.pdf.

The report calls the API's own endpoint functions instead of recomputing
anything, so the PDF can never show a number the dashboard does not.
"""
import re
from dataclasses import dataclass
from datetime import date

from fastapi import APIRouter, Response
from sqlalchemy.orm import Session

from app import assumptions
from app.analytics import (
    ALERT_CORRELATIONS,
    ALERT_SCENARIOS,
    ALERT_SEED,
    get_borrowing_base,
    get_covenant_status,
    get_valuation,
    run_simulation,
)
from app.concentration import ConcentrationOut, get_concentration
from app.deps import SessionDep, get_firm_or_404
from app.report_pdf import render_pdf
from app.schemas import (
    BorrowingBaseOut,
    CovenantStatusOut,
    SimulationOut,
    ValuationOut,
)

router = APIRouter(prefix="/firms/{firm_id}", tags=["reports"])

# The three correlation settings the dashboard shows, in display order.
# "Moderate" reuses the alert setting so the two can never drift apart.
SIM_SETTINGS: dict[str, dict[str, float]] = {
    "Independent": {"mass_tort": 0.0, "class_action": 0.0, "pi": 0.0},
    "Moderate": ALERT_CORRELATIONS,
    "High": {"mass_tort": 0.6, "class_action": 0.4, "pi": 0.0},
}


@dataclass(frozen=True)
class SimulationRow:
    setting: str  # "Independent", "Moderate" or "High"
    run: SimulationOut


@dataclass(frozen=True)
class ReportData:
    firm_name: str
    firm_state: str
    as_of: date
    assumptions: str  # which assumption version the figures use, printed in the footer
    covenant: CovenantStatusOut
    borrowing: BorrowingBaseOut
    valuation: ValuationOut
    concentration: ConcentrationOut
    simulations: list[SimulationRow]


def gather_report(
    session: Session, firm_id: int, as_of: date | None = None
) -> ReportData:
    """Collect one firm's report. Raises the same 404 and 409 errors as the API."""
    firm = get_firm_or_404(session, firm_id)

    # Covenant status goes first: it needs a facility, so a firm without one
    # fails here with a 409 before any other work is done.
    covenant = get_covenant_status(firm_id, session)

    simulations = [
        SimulationRow(
            setting=name,
            run=run_simulation(
                firm_id,
                session,
                scenarios=ALERT_SCENARIOS,
                seed=ALERT_SEED,
                mass_tort_correlation=correlations["mass_tort"],
                class_action_correlation=correlations["class_action"],
                pi_correlation=correlations["pi"],
                ranges=False,  # called directly, so every argument must be a real value
            ),
        )
        for name, correlations in SIM_SETTINGS.items()
    ]

    return ReportData(
        firm_name=firm.name,
        firm_state=firm.state,
        as_of=as_of or date.today(),
        assumptions=assumptions.version_line(assumptions.in_force(session)),
        covenant=covenant,
        borrowing=get_borrowing_base(firm_id, session),
        valuation=get_valuation(firm_id, session),
        concentration=get_concentration(firm_id, session),
        simulations=simulations,
    )


def file_slug(name: str) -> str:
    """A firm name made safe for a file name: "Smith & Jones" -> "smith-jones"."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "firm"


@router.get(
    "/report.pdf",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "A one-page PDF collateral summary.",
        }
    },
)
def download_report(firm_id: int, session: SessionDep) -> Response:
    report = gather_report(session, firm_id)
    slug = file_slug(report.firm_name)
    filename = f"collateral-summary-{slug}-{report.as_of.isoformat()}.pdf"
    return Response(
        content=render_pdf(report),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
