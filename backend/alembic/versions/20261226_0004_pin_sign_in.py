"""PIN sign-in on shared tablets (SEC-08, SEC-10)

Revision ID: 20261226_0004
Revises: 20261226_0003
Create Date: 2026-12-26 18:00:00+07:00
"""
from typing import Sequence, Union

from alembic import op

from app.models.iam_mnu_prc import PinDevice, UserPin

revision: str = "20261226_0004"
down_revision: Union[str, None] = "20261226_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A new database already has them from the baseline.
    for model in (UserPin, PinDevice):
        model.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("pin_devices")
    op.drop_table("user_pins")
