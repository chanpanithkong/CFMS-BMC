"""People choose their own password after someone else gave them one

Revision ID: 20261226_0008
Revises: 20261226_0007
Create Date: 2026-12-26 23:30:00+07:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261226_0008"
down_revision: Union[str, None] = "20261226_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A new database already has it from the baseline.
    if "must_change_password" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}:
        op.add_column("users", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
