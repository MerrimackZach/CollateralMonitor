"""add a 25% per-MDL concentration limit to every facility (step 3)

docs/borrowing_base_plan.md, rule 3: no single MDL may count for more than 25% of the total
value. Stored with the other limits, so a lender can change it; a facility that already has a
per_mdl limit keeps it.

Revision ID: e2f5a9c4d716
Revises: d8b3f6a1c925
Create Date: 2026-12-27 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e2f5a9c4d716'
down_revision: Union[str, Sequence[str], None] = 'd8b3f6a1c925'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text(
        "INSERT INTO concentration_limits (facility_id, category, max_share) "
        "SELECT f.id, 'per_mdl', 0.25 FROM facilities f "
        "WHERE NOT EXISTS (SELECT 1 FROM concentration_limits c "
        "WHERE c.facility_id = f.id AND c.category = 'per_mdl')"
    ))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM concentration_limits WHERE category = 'per_mdl'"))
