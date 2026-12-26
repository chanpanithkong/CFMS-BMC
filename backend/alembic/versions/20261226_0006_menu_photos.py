"""A picture for each menu item

Revision ID: 20261226_0006
Revises: 20261226_0005
Create Date: 2026-12-26 22:00:00+07:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261226_0006"
down_revision: Union[str, None] = "20261226_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A new database already has it from the baseline.
    if "photo" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("menu_items")}:
        op.add_column("menu_items", sa.Column("photo", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("menu_items", "photo")
