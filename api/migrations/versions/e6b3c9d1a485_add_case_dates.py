"""Add case_dates: trials, mediations, settlement conferences, hearings and deadlines per case (docs/key_dates.md).

Revision ID: e6b3c9d1a485
Revises: d4a8e1f7c362
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e6b3c9d1a485"
down_revision: Union[str, Sequence[str], None] = "d4a8e1f7c362"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "case_dates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("created_by", sa.String(254), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_case_dates_case_id", "case_dates", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_case_dates_case_id", table_name="case_dates")
    op.drop_table("case_dates")
