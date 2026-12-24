"""add cases.fee_share and the mdl_assessments table (net fees, step 2a)

Every existing case gets fee_share 1 (the firm keeps the whole fee) and no MDL has an
assessment row, so no figure changes. docs/borrowing_base_plan.md, rule 1.

Revision ID: c4a7e2f9b813
Revises: 7b1e5d2c9a40
Create Date: 2026-12-23 23:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4a7e2f9b813'
down_revision: Union[str, Sequence[str], None] = '7b1e5d2c9a40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cases", sa.Column("fee_share", sa.Numeric(5, 4), nullable=False, server_default="1"))
    op.create_check_constraint("ck_cases_fee_share", "cases", "fee_share > 0 AND fee_share <= 1")
    op.create_table(
        "mdl_assessments",
        sa.Column("docket", sa.String(10), primary_key=True),
        sa.Column("common_benefit_share", sa.Numeric(5, 4), nullable=False),
        sa.Column("source", sa.String(300), nullable=True),
        sa.CheckConstraint("common_benefit_share >= 0 AND common_benefit_share < 1",
                           name="ck_mdl_assessments_share"),
    )


def downgrade() -> None:
    op.drop_table("mdl_assessments")
    op.drop_constraint("ck_cases_fee_share", "cases", type_="check")
    op.drop_column("cases", "fee_share")
