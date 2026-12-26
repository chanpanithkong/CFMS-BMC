"""Items marked as sold out by the staff of one outlet (FR-012, FR-017)

Revision ID: 20261226_0005
Revises: 20261226_0004
Create Date: 2026-12-26 20:00:00+07:00
"""
from typing import Sequence, Union

from alembic import op

from app.models.iam_mnu_prc import OutletSoldOut

revision: str = "20261226_0005"
down_revision: Union[str, None] = "20261226_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A new database already has it from the baseline.
    OutletSoldOut.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("outlet_sold_out")
