"""crawl_runs.progress: which source a running crawl is on, plus a heartbeat

Revision ID: f6b8d0e2a4c3
Revises: e5a7c9d1f3b2
Create Date: 2026-12-06 15:30:00
"""

import sqlalchemy as sa
from alembic import op

revision = "f6b8d0e2a4c3"
down_revision = "e5a7c9d1f3b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("crawl_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("progress", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("crawl_runs", schema=None) as batch_op:
        batch_op.drop_column("progress")
