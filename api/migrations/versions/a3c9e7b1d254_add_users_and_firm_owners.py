"""Add users, and an owner for each firm (security step 2, docs/security_plan.md).

Every existing firm keeps owner_id NULL: those are the synthetic demo firms, which every signed-in user can
read and only admins can change. A user who owns firms can't be deleted (RESTRICT), so their firms never
become readable by everyone; disable the account instead (python -m app.users disable).

Revision ID: a3c9e7b1d254
Revises: f7c1d4e8a2b6
Create Date: 2026-12-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a3c9e7b1d254"
down_revision: Union[str, Sequence[str], None] = "f7c1d4e8a2b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(200), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('admin', 'analyst')", name="ck_users_role"),
    )
    op.add_column("firms", sa.Column("owner_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_firms_owner", "firms", "users", ["owner_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_firms_owner_id", "firms", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_firms_owner_id", table_name="firms")
    op.drop_constraint("fk_firms_owner", "firms", type_="foreignkey")
    op.drop_column("firms", "owner_id")
    op.drop_table("users")
