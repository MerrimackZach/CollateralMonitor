"""Add assumption_versions.proposed_by: who made a proposal (editable assumptions, docs/editable_assumptions.md).

Proposals made from the dashboard record the signed-in account that made them. Versions made before this, by the
recalibration script, have none.

Revision ID: d4a8e1f7c362
Revises: c7f1a2e9d384
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4a8e1f7c362"
down_revision: Union[str, Sequence[str], None] = "c7f1a2e9d384"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("assumption_versions", sa.Column("proposed_by", sa.String(254), nullable=True))


def downgrade() -> None:
    op.drop_column("assumption_versions", "proposed_by")
