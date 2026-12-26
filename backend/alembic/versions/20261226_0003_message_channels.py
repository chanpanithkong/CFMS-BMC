"""Telegram, webhook, SMS and email channels with their delivery log (INT-05)

Revision ID: 20261226_0003
Revises: 20261225_0002
Create Date: 2026-12-26 09:00:00+07:00
"""
from typing import Sequence, Union

from alembic import op

from app.models.iam_mnu_prc import MessageChannel, MessageDelivery

revision: str = "20261226_0003"
down_revision: Union[str, None] = "20261225_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A new database already has them from the baseline.
    for model in (MessageChannel, MessageDelivery):
        model.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("message_deliveries")
    op.drop_table("message_channels")
