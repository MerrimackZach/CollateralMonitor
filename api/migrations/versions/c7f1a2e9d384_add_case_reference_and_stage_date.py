"""Add cases.reference and cases.stage_date (CSV import, docs/case_import.md).

reference is the firm's own short code for a case. A partial unique index keeps it unique within a firm, ignoring
case (C-1 and c-1 are the same), and only where one is given: existing cases have none.

Revision ID: c7f1a2e9d384
Revises: b5e8d2f4a917
Create Date: 2026-12-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c7f1a2e9d384"
down_revision: Union[str, Sequence[str], None] = "b5e8d2f4a917"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cases", sa.Column("reference", sa.String(40), nullable=True))
    op.add_column("cases", sa.Column("stage_date", sa.Date(), nullable=True))
    op.create_index("uq_cases_firm_reference", "cases", ["firm_id", sa.text("lower(reference)")], unique=True,
                    postgresql_where=sa.text("reference IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("uq_cases_firm_reference", table_name="cases")
    op.drop_column("cases", "stage_date")
    op.drop_column("cases", "reference")
