"""Screens that face the guest, and the KHQR picture of an outlet

Revision ID: 20261226_0007
Revises: 20261226_0006
Create Date: 2026-12-26 23:00:00+07:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.models.iam_mnu_prc import CustomerScreen

revision: str = "20261226_0007"
down_revision: Union[str, None] = "20261226_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A new database already has both from the baseline.
    CustomerScreen.__table__.create(bind=op.get_bind(), checkfirst=True)
    if "khqr_picture" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("outlets")}:
        op.add_column("outlets", sa.Column("khqr_picture", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("outlets", "khqr_picture")
    op.drop_table("customer_screens")
