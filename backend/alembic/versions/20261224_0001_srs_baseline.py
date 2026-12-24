"""ICTBMC-FBPOS-SRS-2026-001 72-table baseline schema (64 SRS domain tables + 8 enterprise tables)

Revision ID: 20261224_0001
Revises:
Create Date: 2026-12-24 21:30:00+07:00
"""
from typing import Sequence, Union
from alembic import op
from app.core.database import Base
import app.models  # noqa: F401

revision: str = "20261224_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
