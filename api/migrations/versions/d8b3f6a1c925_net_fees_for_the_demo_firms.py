"""net fees for the demo firms: fee shares and resized loans (step 2b)

docs/borrowing_base_plan.md, rule 1 and addendum 1. Fills in each demo case's fee share
from app.synthetic.fee_shares (the same function the seed uses, seeded by the firm's name, so
every database gets the same shares), and resizes each demo loan, but only if it still holds
its original amount: a loan someone has changed is left alone. Firms that aren't demo firms
keep a share of 1 for every case. A fresh database has no cases yet; the seed fills them in.

Revision ID: d8b3f6a1c925
Revises: c4a7e2f9b813
Create Date: 2026-12-27 20:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.synthetic import fee_shares

# revision identifiers, used by Alembic.
revision: str = 'd8b3f6a1c925'
down_revision: Union[str, Sequence[str], None] = 'c4a7e2f9b813'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# firm: (original loan, resized loan)
LOANS = {
    "Demo Firm Alpha": ("1500000.00", "1074000.00"),
    "Demo Firm Bravo": ("3000000.00", "2090000.00"),
    "Demo Firm Charlie": ("8000000.00", "5529000.00"),
}


def _apply(forward: bool) -> None:
    conn = op.get_bind()
    for name, (original, resized) in LOANS.items():
        firm_id = conn.execute(sa.text("SELECT id FROM firms WHERE name = :n"), {"n": name}).scalar()
        if firm_id is None:
            continue
        rows = conn.execute(sa.text("SELECT id, case_type FROM cases WHERE firm_id = :f ORDER BY id"),
                            {"f": firm_id}).all()
        shares = fee_shares([r.case_type for r in rows], name) if forward else [1] * len(rows)
        for r, share in zip(rows, shares):
            conn.execute(sa.text("UPDATE cases SET fee_share = :s WHERE id = :i"), {"s": share, "i": r.id})
        before, after = (original, resized) if forward else (resized, original)
        conn.execute(sa.text("UPDATE facilities SET outstanding_balance = :new "
                             "WHERE firm_id = :f AND outstanding_balance = :old"),
                     {"new": after, "old": before, "f": firm_id})


def upgrade() -> None:
    _apply(forward=True)


def downgrade() -> None:
    _apply(forward=False)
