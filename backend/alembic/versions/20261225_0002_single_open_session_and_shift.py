"""One open session per table and one live shift per drawer, enforced by the database (FR-029, FR-121)

Revision ID: 20261225_0002
Revises: 20261224_0001
Create Date: 2026-12-25 15:00:00+07:00

If this fails with a duplicate-key error, the table or drawer named in it was opened twice: close one of the two first.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "20261225_0002"
down_revision: Union[str, None] = "20261224_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_open_session_per_table ON table_sessions (table_id) WHERE status = 'open'")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_live_shift_per_drawer ON shifts (terminal_id, currency) WHERE status IN ('open', 'counted')")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_live_shift_per_drawer")
    op.execute("DROP INDEX IF EXISTS uq_open_session_per_table")
