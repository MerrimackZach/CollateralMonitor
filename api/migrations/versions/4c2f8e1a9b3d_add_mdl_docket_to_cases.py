"""add mdl_docket to cases

Revision ID: 4c2f8e1a9b3d
Revises: 9d3c8a8a7c60
Create Date: 2026-12-15 09:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4c2f8e1a9b3d'
down_revision: Union[str, Sequence[str], None] = '9d3c8a8a7c60'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the MDL docket a mass tort belongs to (empty for other cases)."""
    op.add_column('cases', sa.Column('mdl_docket', sa.String(length=10), nullable=True))


def downgrade() -> None:
    op.drop_column('cases', 'mdl_docket')
