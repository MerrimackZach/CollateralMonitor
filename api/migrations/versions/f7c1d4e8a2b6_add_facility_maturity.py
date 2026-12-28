"""add facilities.maturity_date and set the demo firms' maturities (step 4)

docs/borrowing_base_plan.md, rule 2: only case value expected by the loan's maturity counts.
Firms that aren't demo firms get no maturity date, so nothing changes for them; a demo firm
whose maturity someone has already set keeps it.

Revision ID: f7c1d4e8a2b6
Revises: e2f5a9c4d716
Create Date: 2026-12-27 21:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'f7c1d4e8a2b6'
down_revision: Union[str, Sequence[str], None] = 'e2f5a9c4d716'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MATURITIES = {
    "Demo Firm Alpha": "2029-06-30",
    "Demo Firm Bravo": "2028-12-31",
    "Demo Firm Charlie": "2029-12-31",
}


def upgrade() -> None:
    op.add_column("facilities", sa.Column("maturity_date", sa.Date(), nullable=True))
    for name, maturity in MATURITIES.items():
        op.execute(sa.text(
            "UPDATE facilities SET maturity_date = CAST(:m AS DATE) "
            "WHERE maturity_date IS NULL AND firm_id = (SELECT id FROM firms WHERE name = :n)"
        ).bindparams(m=maturity, n=name))


def downgrade() -> None:
    op.drop_column("facilities", "maturity_date")
