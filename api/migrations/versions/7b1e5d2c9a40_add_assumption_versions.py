"""add assumption_versions, with version 1

Revision ID: 7b1e5d2c9a40
Revises: 4c2f8e1a9b3d
Create Date: 2026-12-20 21:00:00

"""
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7b1e5d2c9a40'
down_revision: Union[str, Sequence[str], None] = '4c2f8e1a9b3d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Version 1 is written out here, not imported, so this migration never changes if the
# engine's tables do. These are the values in docs/assumptions.md.
_VERSION_1 = [
    ("mass_tort", "filed", "0.55", "5.0"), ("mass_tort", "discovery", "0.65", "3.5"),
    ("mass_tort", "settlement_talks", "0.80", "1.5"),
    ("class_action", "filed", "0.45", "4.0"), ("class_action", "discovery", "0.60", "2.5"),
    ("class_action", "settlement_talks", "0.75", "1.0"),
    ("pi", "filed", "0.65", "2.0"), ("pi", "discovery", "0.75", "1.2"), ("pi", "settlement_talks", "0.88", "0.5"),
]


def upgrade() -> None:
    """Add dated assumption versions and store today's assumptions as version 1, approved."""
    table = op.create_table(
        'assumption_versions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('based_on', sa.Integer(), nullable=True),
        sa.Column('data_end', sa.Date(), nullable=True),
        sa.Column('source_sha256', sa.String(length=64), nullable=True),
        sa.Column('k_timing', sa.String(length=10), nullable=True),
        sa.Column('k_recovery', sa.String(length=10), nullable=True),
        sa.Column('cells', sa.JSON(), nullable=False),
        sa.Column('decided_by', sa.String(length=100), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['based_on'], ['assumption_versions.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    now = datetime.now(timezone.utc)
    op.bulk_insert(table, [{
        'id': 1, 'status': 'approved', 'created_at': now, 'decided_at': now,
        'description': 'Version 1: the illustrative assumptions in docs/assumptions.md',
        'decided_by': 'Initial setup', 'reason': 'Starting assumptions',
        'cells': [{"case_type": t, "stage": s, "probability": p, "years": y, "curve": None}
                  for t, s, p, y in _VERSION_1],
    }])
    # bulk_insert sets id 1 by hand, so move the counter on: the next version is 2.
    op.execute("SELECT setval(pg_get_serial_sequence('assumption_versions', 'id'), 1)")


def downgrade() -> None:
    op.drop_table('assumption_versions')
